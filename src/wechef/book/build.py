import json
import logging
import shutil
import tempfile
import unicodedata
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import typst

from wechef.config import Settings
from wechef.media import check_image_bytes
from wechef.models import CATEGORY_LABELS, Category, Recipe
from wechef.store import PHOTO_EXTENSIONS, RecipeStore, atomic_write

logger = logging.getLogger(__name__)

BOOK_DIR = Path(__file__).parent
FONTS_DIR = BOOK_DIR / "fonts"
PNG_PPI = 60
BOOK_FIELDS = {
    "title", "servings", "prep_time_min", "cook_time_min", "ingredients", "steps", "creator",
    "notes",
}  # fmt: skip
MONTHS = (
    "janvier", "février", "mars", "avril", "mai", "juin",
    "juillet", "août", "septembre", "octobre", "novembre", "décembre",
)  # fmt: skip


class BookError(Exception):
    pass


@dataclass(frozen=True)
class BookInfo:
    pages: int
    recipe_pages: list[tuple[str, int]]  # rendered recipe title, page number


def _sort_key(title: str) -> str:
    decomposed = unicodedata.normalize("NFKD", title.casefold())
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def _french_date(day: date) -> str:
    return f"{day.day} {MONTHS[day.month - 1]} {day.year}"


def _copy_photo(recipe: Recipe, store: RecipeStore, photos_dir: Path) -> str | None:
    """Copy a valid photo into the build dir; a missing or broken one shows the placeholder."""
    if recipe.photo is None:
        return None
    try:
        data = (store.recipe_dir(recipe.id) / recipe.photo).read_bytes()
        extension = PHOTO_EXTENSIONS[check_image_bytes(data)]
    except (OSError, ValueError):
        logger.warning("recipe %s: photo unreadable, using placeholder", recipe.id)
        return None
    (photos_dir / f"{recipe.id}.{extension}").write_bytes(data)
    return f"{photos_dir.name}/{recipe.id}.{extension}"


def _book_data(recipes: list[Recipe], store: RecipeStore, title: str, build_dir: Path) -> dict:
    photos_dir = build_dir / "photos"
    photos_dir.mkdir()
    in_book = [recipe for recipe in recipes if recipe.in_book]
    chapters = []
    for category in Category:
        members = sorted(
            (recipe for recipe in in_book if recipe.category == category),
            key=lambda recipe: _sort_key(recipe.title),
        )
        if members:
            chapters.append(
                {
                    "label": CATEGORY_LABELS[category],
                    "recipes": [
                        recipe.model_dump(mode="json", include=BOOK_FIELDS)
                        | {"photo": _copy_photo(recipe, store, photos_dir)}
                        for recipe in members
                    ],
                }
            )
    return {
        "title": title,
        "date": _french_date(date.today()),
        "count": len(in_book),
        "chapters": chapters,
    }


def build_book(
    recipes: list[Recipe],
    settings: Settings,
    out_pdf: Path,
    png_pattern: str | None = None,
) -> BookInfo:
    """Compile the cookbook to `out_pdf`; `png_pattern` (`{p}` = page) also writes PNG pages."""
    store = RecipeStore(settings.data_dir)
    with tempfile.TemporaryDirectory(prefix="wechef-book-") as tmp:
        build_dir = Path(tmp)
        shutil.copy(BOOK_DIR / "book.typ", build_dir / "book.typ")
        data = _book_data(recipes, store, settings.book_title, build_dir)
        (build_dir / "book.json").write_text(json.dumps(data, ensure_ascii=False), "utf-8")
        options: dict[str, Any] = {
            "root": build_dir,
            "font_paths": [FONTS_DIR],
            "ignore_system_fonts": True,
        }
        main = build_dir / "book.typ"
        try:
            pdf = typst.compile(main, **options)
            info = json.loads(typst.query(main, "<book-info>", field="value", one=True, **options))
            pngs = typst.compile(main, format="png", ppi=PNG_PPI, **options) if png_pattern else []
        except RuntimeError as error:  # typst.TypstError, and plain RuntimeError from query
            logger.error("typst compile failed: %s", error)
            raise BookError("compilation du livre échouée") from None

    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    atomic_write(out_pdf, pdf)
    if png_pattern:
        for number, png in enumerate(pngs if isinstance(pngs, list) else [pngs], start=1):
            path = Path(png_pattern.replace("{p}", str(number)))
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(png)
    return BookInfo(
        pages=info["pages"],
        recipe_pages=[(title, page) for title, page in info["recipes"]],
    )
