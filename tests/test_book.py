import shutil

import pytest
from conftest import FIXTURES

from wechef.book.build import build_book
from wechef.config import Settings
from wechef.store import RecipeStore

# Recipe ...0002 also has notes holding `#panic("boom")`: parsed as markup, the build would fail.
BOOK_TITLES = [  # Category order, then title order; the hors-livre recipe is left out.
    "Rillettes de thon express",
    "Pancakes de courgette façon croque-monsieur",
    "Pâtes #1 *gratinées* _au_ four $5 @chef <b>",
    "Gâteau de fête aux noisettes, crème brûlée et caramel beurre salé",
]


@pytest.fixture
def fixture_data(tmp_path):
    data_dir = tmp_path / "data"
    shutil.copytree(FIXTURES / "data", data_dir)
    return data_dir


def _build(data_dir, tmp_path, **kwargs):
    settings = Settings(data_dir=data_dir, book_title="Livre test", _env_file=None)
    out = tmp_path / "out" / "book.pdf"
    return build_book(RecipeStore(data_dir).list(), settings, out, **kwargs), out


def test_book_pages_and_contents(fixture_data, tmp_path):
    info, out = _build(fixture_data, tmp_path, png_pattern=str(tmp_path / "png" / "p{p}.png"))

    assert out.read_bytes().startswith(b"%PDF")
    # Cover + contents + 3 chapter pages + 4 recipes; the long recipe may overflow.
    assert 9 <= info.pages <= 11
    assert len(list((tmp_path / "png").glob("p*.png"))) == info.pages
    # Titles read back from the rendered headings: special characters stayed literal text.
    assert [title for title, _ in info.recipe_pages] == BOOK_TITLES
    pages = [page for _, page in info.recipe_pages]
    assert pages[0] == 4  # cover, contents, "Apéritifs" divider
    assert pages == sorted(pages) and len(set(pages)) == len(pages)


def test_broken_photo_falls_back_to_placeholder(fixture_data, tmp_path):
    (fixture_data / "recipes" / "7000000000000000001" / "photo.jpg").write_bytes(b"not an image")
    info, out = _build(fixture_data, tmp_path)
    assert out.is_file()
    assert len(info.recipe_pages) == 4


def test_empty_book(tmp_path):
    info, out = _build(tmp_path / "empty", tmp_path)
    assert out.is_file()
    assert info.recipe_pages == []
