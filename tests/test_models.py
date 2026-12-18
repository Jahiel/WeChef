import pytest
from conftest import make_recipe
from pydantic import ValidationError

from wechef.models import Collection, Draft, Ingredient, Sources, collection_name


def test_strings_are_stripped_and_truncated():
    ingredient = Ingredient(name="  " + "x" * 200 + "  ", quantity=" 2 ", unit="q" * 50)
    assert ingredient.name == "x" * 120
    assert ingredient.quantity == "2"
    assert ingredient.unit == "q" * 30


def test_blank_optional_strings_become_none():
    assert Ingredient(name="sel", quantity="  ", unit="").model_dump() == {
        "name": "sel",
        "quantity": None,
        "unit": None,
    }


def test_required_strings_reject_blank():
    with pytest.raises(ValidationError):
        Ingredient(name="   ")
    with pytest.raises(ValidationError):
        make_recipe(title=" ")


def test_notes_keep_inner_lines_and_are_capped():
    assert make_recipe().notes == ""  # recipe files written before notes existed
    recipe = make_recipe(notes="  Meilleur le lendemain.\n\nSe congèle.  \n")
    assert recipe.notes == "Meilleur le lendemain.\n\nSe congèle."
    assert make_recipe(notes="x" * 2500).notes == "x" * 2000


def test_tags_are_normalized():
    recipe = make_recipe(tags=["#Pickles", "pickles", " Vegan ", "", "#", "x" * 60])
    assert recipe.tags == ["pickles", "vegan", "x" * 40]


def test_empty_steps_are_dropped():
    assert make_recipe(steps=["Mélanger.", "  ", ""]).steps == ["Mélanger."]


@pytest.mark.parametrize("recipe_id", ["7599731906015513878", "1", "9" * 25])
def test_valid_ids(recipe_id):
    assert make_recipe(recipe_id).id == recipe_id


@pytest.mark.parametrize(
    "recipe_id", ["", "9" * 26, "../x", "12a", "1/../../x", "١٢٣", "123\n", "C:\\x", "/123"]
)
def test_invalid_ids_rejected(recipe_id):
    with pytest.raises(ValidationError):
        make_recipe(recipe_id)


@pytest.mark.parametrize("photo", ["../photo.jpg", "photo.gif", "a/b.jpg", ".jpg", "photo.jpg\n"])
def test_invalid_photo_names_rejected(photo):
    with pytest.raises(ValidationError):
        make_recipe(photo=photo)


def test_unknown_fields_are_dropped():
    assert not hasattr(make_recipe(injected="x"), "injected")


def test_unknown_category_is_rejected():
    with pytest.raises(ValidationError):
        make_recipe(category="soupe")


def test_a_draft_may_be_empty_but_stays_in_bounds():
    assert Draft().title == "" and Draft().servings is None
    with pytest.raises(ValidationError):
        Draft(servings=0)
    assert Draft(title="t" * 200).title == "t" * 120


def test_sources_are_capped_and_language_checked():
    sources = Sources(caption="x" * 30_000, subtitles="a", language="fr")
    assert len(sources.caption) == 20_000
    assert sources.text == "x" * 20_000 + "\na"
    with pytest.raises(ValidationError):
        Sources(language="fr-FR<script>")


def test_collection_category_is_a_chapter_or_none():
    url = "https://www.tiktok.com/@chef/collection/Apero-1"
    assert Collection.model_validate({"id": "0123abcd", "url": url}).category is None
    with pytest.raises(ValidationError):
        Collection.model_validate({"id": "0123abcd", "url": url, "category": "soupe"})


@pytest.mark.parametrize(
    ("url", "name"),
    [
        ("https://www.tiktok.com/@chef/collection/Apero-7123456789", "Apero"),
        ("https://www.tiktok.com/@chef/collection/Desserts-de-f%C3%AAte-71234", "Desserts de fête"),
        ("https://www.tiktok.com/@chef/collection/7123456790", "Collection"),
        ("https://www.tiktok.com/", "Collection"),
    ],
)
def test_collection_name_comes_from_the_url_slug(url, name):
    assert collection_name(url) == name
    assert Collection.model_validate({"id": "0123abcd", "url": url}).name == name
