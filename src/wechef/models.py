import re
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal
from urllib.parse import unquote, urlsplit

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    Field,
    StringConstraints,
    model_validator,
)

RECIPE_ID_PATTERN = r"^[0-9]{1,25}$"
COLLECTION_ID_PATTERN = r"^[0-9a-f]{8,16}$"
PHOTO_NAME_PATTERN = r"^[A-Za-z0-9_-]{1,64}\.(jpg|png|webp)$"


class Category(StrEnum):
    """Book chapters, in book order."""

    aperitif = "aperitif"
    entree = "entree"
    plat = "plat"
    accompagnement = "accompagnement"
    dessert = "dessert"
    boisson = "boisson"
    base = "base"


CATEGORY_LABELS = {
    Category.aperitif: "Apéritifs",
    Category.entree: "Entrées",
    Category.plat: "Plats",
    Category.accompagnement: "Accompagnements",
    Category.dessert: "Desserts",
    Category.boisson: "Boissons",
    Category.base: "Bases, sauces et condiments",
}


def _capped(max_length: int) -> BeforeValidator:
    """Strip, then truncate instead of rejecting: LLM and TikTok text is often too long."""

    def clean(value: object) -> object:
        if isinstance(value, str):
            return value.strip()[:max_length].rstrip()
        return value

    return BeforeValidator(clean)


def _blank_to_none(value: object) -> object:
    return None if isinstance(value, str) and not value.strip() else value


def _clean_tags(tags: list[str]) -> list[str]:
    cleaned = (tag.lstrip("#").strip().lower()[:40] for tag in tags)
    return list(dict.fromkeys(tag for tag in cleaned if tag))


def _drop_empty(items: list[str]) -> list[str]:
    return [item for item in items if item]


# Type aliases rather than a helper returning Annotated: type checkers need literal annotations.
_Label = Annotated[str, _capped(120), StringConstraints(min_length=1, max_length=120)]
_Title = Annotated[str, _capped(120), StringConstraints(max_length=120)]
_Step = Annotated[str, _capped(2000), StringConstraints(max_length=2000)]
_Notes = Annotated[str, _capped(2000), StringConstraints(max_length=2000)]
_SourceText = Annotated[str, _capped(20000), StringConstraints(max_length=20000)]
_Language = Annotated[str, StringConstraints(pattern=r"^[a-z]{2,3}$")]
_SourceUrl = Annotated[str, _capped(500), StringConstraints(min_length=1, max_length=500)]
_Measure = Annotated[
    Annotated[str, _capped(30), StringConstraints(max_length=30)] | None,
    BeforeValidator(_blank_to_none),
]
_Creator = Annotated[
    Annotated[str, _capped(60), StringConstraints(max_length=60)] | None,
    BeforeValidator(_blank_to_none),
]
_OptionalLabel = Annotated[_Label | None, BeforeValidator(_blank_to_none)]


class Ingredient(BaseModel):
    name: _Label
    quantity: _Measure = None
    unit: _Measure = None


class RecipeFields(BaseModel):
    """Recipe content of a stored recipe and of the editor's form."""

    title: _Label
    category: Category
    servings: int | None = Field(default=None, ge=1, le=100)
    prep_time_min: int | None = Field(default=None, ge=0)
    cook_time_min: int | None = Field(default=None, ge=0)
    ingredients: list[Ingredient] = []
    steps: Annotated[list[_Step], AfterValidator(_drop_empty)] = []
    tags: Annotated[list[str], AfterValidator(_clean_tags)] = []


class TextRecipe(BaseModel):
    """What can be copied from a recipe's text; the Gemini backup's response schema.

    Kept flat: Gemini rejects some JSON-schema features. No servings, times or category:
    a model estimates them, and an estimate shown as a fact is the error this app avoids.
    """

    title: _Title = ""
    ingredients: list[Ingredient] = []
    steps: Annotated[list[_Step], AfterValidator(_drop_empty)] = []
    notes: _Notes = ""


class Draft(TextRecipe):
    """A recipe structured from its text: every field may be empty, nothing is guessed.

    Servings and times are filled only when the text states them.
    """

    servings: int | None = Field(default=None, ge=1, le=100)
    prep_time_min: int | None = Field(default=None, ge=0)
    cook_time_min: int | None = Field(default=None, ge=0)
    tags: Annotated[list[str], AfterValidator(_clean_tags)] = []


class Sources(BaseModel):
    """The texts a TikTok recipe was read from, kept next to it for review and the backup."""

    caption: _SourceText = ""  # the creator's description, line breaks kept
    subtitles: _SourceText = ""  # TikTok's transcript of the speech, original language
    image_text: _SourceText = ""  # text read on slideshow images
    language: _Language | None = None  # of the caption, as TikTok reports it ("fr", "en")

    @property
    def text(self) -> str:
        """Every text in one, to check what the backup answers against."""
        return "\n".join(text for text in (self.caption, self.subtitles, self.image_text) if text)


class RecipeEdit(RecipeFields):
    """What the web editor may change; everything else on a recipe is set at import."""

    reviewed: bool = False
    in_book: bool = True
    notes: _Notes = ""


def collection_name(url: str) -> str:
    """ "Apero" for .../collection/Apero-7123456789: the slug TikTok puts before the numeric id."""
    segment = unquote(urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1])
    slug = re.sub(r"-?[0-9]+$", "", segment).replace("-", " ").replace("_", " ").strip()
    return slug or "Collection"


class CollectionEdit(BaseModel):
    """What the client may set on a collection; a blank name falls back to the URL's slug."""

    name: _OptionalLabel = None
    url: _SourceUrl
    category: Category | None = None


class Collection(BaseModel):
    """A TikTok collection whose new posts every sync imports.

    `category` is the book chapter its posts are filed under; None lets keywords decide.
    """

    id: Annotated[str, StringConstraints(pattern=COLLECTION_ID_PATTERN)]
    name: _Label
    url: _SourceUrl
    category: Category | None = None
    last_synced_at: datetime | None = None

    @model_validator(mode="before")
    @classmethod
    def _name_from_url(cls, data: object) -> object:
        if isinstance(data, dict):
            name = data.get("name")
            if not (isinstance(name, str) and name.strip()):
                return data | {"name": collection_name(str(data.get("url", "")))}
        return data


class Recipe(RecipeFields):
    id: Annotated[str, StringConstraints(pattern=RECIPE_ID_PATTERN)]
    kind: Literal["video", "photo", "manual"]  # manual: typed in the web UI, no TikTok post
    source_url: _SourceUrl | None = None
    creator: _Creator = None
    imported_at: datetime
    reviewed: bool = False
    in_book: bool = True
    notes: _Notes = ""
    photo: Annotated[str, StringConstraints(pattern=PHOTO_NAME_PATTERN)] | None = None
