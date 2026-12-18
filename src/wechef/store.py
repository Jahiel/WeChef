import hashlib
import json
import logging
import os
import re
import secrets
import shutil
import tempfile
from datetime import datetime
from pathlib import Path

from pydantic import ValidationError

from wechef.models import RECIPE_ID_PATTERN, Category, Collection, Recipe, RecipeEdit, Sources

logger = logging.getLogger(__name__)

RECIPE_FILE = "recipe.json"
SOURCES_FILE = "sources.json"  # the texts an import was read from
MANUAL_ID_LIMIT = 10**15  # TikTok post ids have 19 digits: a shorter id never meets one
PHOTO_EXTENSIONS = {"jpeg": "jpg", "png": "png", "webp": "webp"}
MEDIA_NAME = re.compile(r"(photo|frame[0-9]{1,2})\.(jpg|png|webp)")


class RecipeNotFound(LookupError):
    pass


class InvalidRecipeId(ValueError):
    pass


class CollectionNotFound(LookupError):
    pass


class DuplicateCollection(ValueError):
    pass


def atomic_write(path: Path, data: bytes) -> None:
    """Write via a temp file in the same dir so readers never see a partial file."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


class RecipeStore:
    """Recipes as files: `<data_dir>/recipes/<id>/recipe.json` plus photos."""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir.resolve()
        self.recipes_dir = self.data_dir / "recipes"
        self._skipped_file = self.data_dir / "skipped.json"
        self._collections_file = self.data_dir / "collections.json"
        self._legacy_collection_file = self.data_dir / "collection.json"  # one URL, pre-1.1

    def recipe_dir(self, recipe_id: str) -> Path:
        if not isinstance(recipe_id, str) or not re.fullmatch(RECIPE_ID_PATTERN, recipe_id):
            raise InvalidRecipeId("invalid recipe id")
        path = (self.recipes_dir / recipe_id).resolve()
        if not path.is_relative_to(self.recipes_dir):
            raise InvalidRecipeId("invalid recipe id")
        return path

    def ids(self) -> set[str]:
        if not self.recipes_dir.is_dir():
            return set()
        return {
            entry.name
            for entry in self.recipes_dir.iterdir()
            if re.fullmatch(RECIPE_ID_PATTERN, entry.name) and (entry / RECIPE_FILE).is_file()
        }

    def get(self, recipe_id: str) -> Recipe:
        path = self.recipe_dir(recipe_id) / RECIPE_FILE
        try:
            return Recipe.model_validate_json(path.read_bytes())
        except FileNotFoundError:
            raise RecipeNotFound(recipe_id) from None

    def save(self, recipe: Recipe) -> None:
        directory = self.recipe_dir(recipe.id)
        directory.mkdir(parents=True, exist_ok=True)
        atomic_write(directory / RECIPE_FILE, recipe.model_dump_json(indent=2).encode("utf-8"))

    def add(self, edit: RecipeEdit, at: datetime) -> Recipe:
        """Store a recipe typed by hand under a new id and return it."""
        while self.recipe_dir(recipe_id := str(secrets.randbelow(MANUAL_ID_LIMIT))).exists():
            pass
        recipe = Recipe.model_validate(
            edit.model_dump() | {"id": recipe_id, "kind": "manual", "imported_at": at}
        )
        self.save(recipe)
        return recipe

    def save_sources(self, recipe_id: str, sources: Sources) -> None:
        directory = self.recipe_dir(recipe_id)
        directory.mkdir(parents=True, exist_ok=True)
        atomic_write(directory / SOURCES_FILE, sources.model_dump_json(indent=2).encode("utf-8"))

    def sources(self, recipe_id: str) -> Sources:
        """The texts the recipe was read from; empty for a recipe typed by hand."""
        try:
            return Sources.model_validate_json(
                (self.recipe_dir(recipe_id) / SOURCES_FILE).read_bytes()
            )
        except FileNotFoundError:
            return Sources()

    def save_photo(self, recipe_id: str, data: bytes, image_type: str) -> str:
        """Write `photo.<ext>` and return its file name; `image_type` comes from the magic bytes."""
        extension = PHOTO_EXTENSIONS.get(image_type)
        if extension is None:
            raise ValueError("unsupported image type")
        directory = self.recipe_dir(recipe_id)
        directory.mkdir(parents=True, exist_ok=True)
        name = f"photo.{extension}"
        atomic_write(directory / name, data)
        for other in set(PHOTO_EXTENSIONS.values()) - {extension}:
            (directory / f"photo.{other}").unlink(missing_ok=True)
        return name

    def save_frames(self, recipe_id: str, images: list[tuple[bytes, str]]) -> list[str]:
        """Replace the photo candidates in `frames/` with `images` as (data, image_type) pairs."""
        directory = self.recipe_dir(recipe_id) / "frames"
        if directory.is_dir():
            shutil.rmtree(directory)
        directory.mkdir(parents=True)
        names = []
        for index, (data, image_type) in enumerate(images):
            extension = PHOTO_EXTENSIONS.get(image_type)
            if extension is None:
                raise ValueError("unsupported image type")
            name = f"frame{index}.{extension}"
            atomic_write(directory / name, data)
            names.append(name)
        return names

    def frames(self, recipe_id: str) -> list[str]:
        directory = self.recipe_dir(recipe_id) / "frames"
        if not directory.is_dir():
            return []
        names = (path.name for path in directory.iterdir())
        return sorted(name for name in names if MEDIA_NAME.fullmatch(name))

    def media_path(self, recipe_id: str, name: str) -> Path:
        """Path of `photo.<ext>` or a `frameN.<ext>` candidate; raise RecipeNotFound otherwise."""
        if not MEDIA_NAME.fullmatch(name):
            raise RecipeNotFound(name)
        directory = self.recipe_dir(recipe_id)
        path = directory / name if name.startswith("photo.") else directory / "frames" / name
        if not path.is_file():
            raise RecipeNotFound(name)
        return path

    def skipped(self) -> dict[str, str]:
        """Post ids sync must not import again, with the reason."""
        try:
            entries = json.loads(self._skipped_file.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        return {
            str(key): str(value)
            for key, value in entries.items()
            if re.fullmatch(RECIPE_ID_PATTERN, str(key))
        }

    def mark_skipped(self, recipe_id: str, reason: str) -> None:
        self.recipe_dir(recipe_id)  # validates the id
        # shortcut: read-modify-write without a cross-process lock; web delete during a sync
        # can drop one entry. Upgrade to a lock file if that ever shows up.
        entries = self.skipped() | {recipe_id: reason}
        self.data_dir.mkdir(parents=True, exist_ok=True)
        atomic_write(self._skipped_file, json.dumps(entries, indent=2).encode("utf-8"))

    def collections(self) -> list[Collection]:
        """The TikTok collections a sync without URL goes through, in the order they were added."""
        try:
            entries = json.loads(self._collections_file.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return self._legacy_collections()
        return [Collection.model_validate(entry) for entry in entries]

    def _legacy_collections(self) -> list[Collection]:
        """Before collections.json one URL was remembered; read it as the first collection."""
        try:
            url = json.loads(self._legacy_collection_file.read_text(encoding="utf-8")).get("url")
        except FileNotFoundError:
            return []
        if not isinstance(url, str) or not url:
            return []
        # Hashed, not random: the id must not change between reads until the first save.
        legacy_id = hashlib.sha256(url.encode()).hexdigest()[:8]
        return [Collection.model_validate({"id": legacy_id, "url": url})]

    def _save_collections(self, collections: list[Collection]) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        data = json.dumps([c.model_dump(mode="json") for c in collections], indent=2)
        atomic_write(self._collections_file, data.encode("utf-8"))
        self._legacy_collection_file.unlink(missing_ok=True)

    def add_collection(
        self, url: str, name: str | None = None, category: Category | None = None
    ) -> Collection:
        """Remember a collection; raise DuplicateCollection when its URL is already there."""
        # shortcut: read-modify-write without a cross-process lock, like mark_skipped.
        collections = self.collections()
        if any(c.url == url for c in collections):
            raise DuplicateCollection(url)
        taken = {c.id for c in collections}
        while (collection_id := secrets.token_hex(4)) in taken:
            pass
        collection = Collection.model_validate(
            {"id": collection_id, "name": name, "url": url, "category": category}
        )
        self._save_collections([*collections, collection])
        return collection

    def update_collection(
        self,
        collection_id: str,
        url: str,
        name: str | None = None,
        category: Category | None = None,
    ) -> Collection:
        collections = self.collections()
        current = self._find_collection(collections, collection_id)
        if any(c.url == url and c.id != collection_id for c in collections):
            raise DuplicateCollection(url)
        updated = Collection.model_validate(
            {
                "id": current.id,
                "name": name,
                "url": url,
                "category": category,
                "last_synced_at": current.last_synced_at,
            }
        )
        self._save_collections([updated if c.id == collection_id else c for c in collections])
        return updated

    def mark_collection_synced(self, collection_id: str, at: datetime) -> None:
        collections = self.collections()
        current = self._find_collection(collections, collection_id)
        updated = current.model_copy(update={"last_synced_at": at})
        self._save_collections([updated if c.id == collection_id else c for c in collections])

    def delete_collection(self, collection_id: str) -> None:
        """Forget a collection; the recipes imported from it stay."""
        collections = self.collections()
        self._find_collection(collections, collection_id)
        self._save_collections([c for c in collections if c.id != collection_id])

    @staticmethod
    def _find_collection(collections: list[Collection], collection_id: str) -> Collection:
        for collection in collections:
            if collection.id == collection_id:
                return collection
        raise CollectionNotFound(collection_id)

    def delete(self, recipe_id: str) -> None:
        directory = self.recipe_dir(recipe_id)
        if not directory.is_dir():
            raise RecipeNotFound(recipe_id)
        shutil.rmtree(directory)

    # Last in the class: the name shadows the builtin `list` in annotations defined below it.
    def list(self) -> list[Recipe]:
        """All readable recipes, newest import first. Unreadable ones are logged and skipped."""
        recipes = []
        for recipe_id in self.ids():
            try:
                recipes.append(self.get(recipe_id))
            except (ValidationError, RecipeNotFound) as error:
                logger.warning("skipping unreadable recipe %s: %s", recipe_id, type(error).__name__)
        return sorted(recipes, key=lambda recipe: recipe.imported_at, reverse=True)
