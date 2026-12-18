from datetime import UTC, datetime
from pathlib import Path

import pytest

from wechef.models import Category, Recipe
from wechef.store import RecipeStore

FIXTURES = Path(__file__).parent / "fixtures"
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 32
MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 32
M4A = b"\x00\x00\x00\x1cftypM4A " + b"\x00" * 32


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--extraction-out",
        type=Path,
        default=None,
        help="live import check: copy each imported recipe folder (draft, texts, photos) here",
    )


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    return tmp_path / "data"


@pytest.fixture
def store(data_dir: Path) -> RecipeStore:
    return RecipeStore(data_dir)


def make_recipe(recipe_id: str = "7599731906015513878", **fields: object) -> Recipe:
    values: dict[str, object] = {
        "id": recipe_id,
        "kind": "video",
        "title": "Pickles de radis",
        "category": Category.base,
        "ingredients": [{"name": "radis", "quantity": "200", "unit": "g"}],
        "steps": ["Trancher les radis.", "Verser le vinaigre chaud."],
        "tags": ["pickles"],
        "source_url": f"https://www.tiktok.com/@chef/video/{recipe_id}",
        "creator": "@chef",
        "imported_at": datetime(2026, 10, 16, 12, 0, tzinfo=UTC),
    }
    return Recipe.model_validate(values | fields)
