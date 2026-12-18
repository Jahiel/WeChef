import json
import os
from datetime import UTC, datetime

import pytest
from conftest import make_recipe

from wechef import store as store_module
from wechef.models import Category, RecipeEdit, Sources
from wechef.store import CollectionNotFound, DuplicateCollection, InvalidRecipeId, RecipeNotFound


def test_save_get_round_trip(store):
    recipe = make_recipe()
    store.save(recipe)
    assert store.get(recipe.id) == recipe
    assert store.ids() == {recipe.id}


def test_list_is_newest_first_and_skips_unreadable(store, caplog):
    old = make_recipe("1", imported_at="2026-01-01T00:00:00Z")
    new = make_recipe("2", imported_at="2026-06-01T00:00:00Z")
    store.save(old)
    store.save(new)
    broken = store.recipe_dir("3")
    broken.mkdir()
    (broken / "recipe.json").write_text("{not json", encoding="utf-8")

    assert [recipe.id for recipe in store.list()] == ["2", "1"]
    assert "skipping unreadable recipe 3" in caplog.text


def test_empty_store(store):
    assert store.ids() == set()
    assert store.list() == []


def test_get_missing_raises(store):
    with pytest.raises(RecipeNotFound):
        store.get("42")


def test_delete_removes_directory(store):
    recipe = make_recipe()
    store.save(recipe)
    store.save_photo(recipe.id, b"\xff\xd8\xff", "jpeg")
    store.delete(recipe.id)
    assert not store.recipe_dir(recipe.id).exists()
    with pytest.raises(RecipeNotFound):
        store.delete(recipe.id)


def test_add_stores_a_manual_recipe_under_a_free_id(store, monkeypatch):
    store.save(make_recipe("5"))
    draws = iter([5, 6])  # the first id is taken: add must draw again
    monkeypatch.setattr(store_module.secrets, "randbelow", lambda limit: next(draws))
    at = datetime(2026, 12, 1, tzinfo=UTC)

    recipe = store.add(RecipeEdit(title="Crêpes", category=Category.dessert), at)

    assert (recipe.id, recipe.kind, recipe.source_url, recipe.imported_at) == (
        "6",
        "manual",
        None,
        at,
    )
    assert store.get("6") == recipe
    assert store.get("5").title == "Pickles de radis"


def test_save_photo_replaces_other_formats(store):
    recipe_id = "7"
    assert store.save_photo(recipe_id, b"png", "png") == "photo.png"
    assert store.save_photo(recipe_id, b"jpg", "jpeg") == "photo.jpg"
    assert sorted(path.name for path in store.recipe_dir(recipe_id).iterdir()) == ["photo.jpg"]
    with pytest.raises(ValueError):
        store.save_photo(recipe_id, b"gif", "gif")


def test_failed_write_keeps_previous_file_and_no_temp(store, monkeypatch):
    recipe = make_recipe()
    store.save(recipe)
    path = store.recipe_dir(recipe.id) / "recipe.json"
    before = path.read_bytes()

    def fail(*_args):
        raise OSError("disk full")

    monkeypatch.setattr(store_module.os, "replace", fail)
    with pytest.raises(OSError):
        store.save(make_recipe(title="Autre titre"))

    assert path.read_bytes() == before
    assert os.listdir(path.parent) == ["recipe.json"]


@pytest.mark.parametrize(
    "recipe_id", ["../x", "1/../../x", "..", "", "/etc", "C:\\Windows", "123\n", 123, None]
)
def test_traversal_ids_rejected(store, recipe_id):
    with pytest.raises(InvalidRecipeId):
        store.recipe_dir(recipe_id)


def test_absolute_path_id_rejected(store, tmp_path):
    with pytest.raises(InvalidRecipeId):
        store.recipe_dir(str(tmp_path))


def test_symlink_escaping_recipes_dir_rejected(store, tmp_path):
    store.recipes_dir.mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    try:
        (store.recipes_dir / "5").symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("symlinks not permitted on this system")
    with pytest.raises(InvalidRecipeId):
        store.recipe_dir("5")


APERO = "https://www.tiktok.com/@chef/collection/Apero-7123456789"
DESSERTS = "https://www.tiktok.com/@chef/collection/Desserts-de-fete-7123456790"


def test_collections_crud_round_trip(store):
    assert store.collections() == []
    apero = store.add_collection(APERO)
    desserts = store.add_collection(DESSERTS, name="  Fêtes ")
    assert [c.name for c in store.collections()] == ["Apero", "Fêtes"]
    assert apero.id != desserts.id and apero.last_synced_at is None

    at = datetime(2026, 11, 1, 9, 30, tzinfo=UTC)
    store.mark_collection_synced(apero.id, at)
    renamed = store.update_collection(desserts.id, DESSERTS, name="")
    assert renamed.name == "Desserts de fete"  # blank name: back to the URL's slug
    assert store.collections()[0].last_synced_at == at

    store.delete_collection(apero.id)
    assert [c.id for c in store.collections()] == [desserts.id]


def test_collection_chapter_is_kept_until_changed(store):
    apero = store.add_collection(APERO, category=Category.aperitif)
    assert store.collections()[0].category == Category.aperitif
    store.mark_collection_synced(apero.id, datetime(2026, 11, 1, tzinfo=UTC))
    assert store.collections()[0].category == Category.aperitif
    store.update_collection(apero.id, APERO, name="Apéro")
    assert store.collections()[0].category is None  # the editor sends the chapter each time


def test_sources_round_trip_and_default_to_empty(store):
    store.save(make_recipe("1"))
    assert store.sources("1") == Sources()  # typed by hand, or imported before sources existed
    sources = Sources(caption="Tarte\n- 3 pommes", subtitles="On coupe.", language="fr")
    store.save_sources("1", sources)
    assert store.sources("1") == sources
    assert not list(store.recipe_dir("1").glob("*.tmp"))
    with pytest.raises(InvalidRecipeId):
        store.sources("../1")


def test_collections_reject_a_url_already_stored(store):
    kept = store.add_collection(APERO)
    store.add_collection(DESSERTS)

    with pytest.raises(DuplicateCollection):
        store.add_collection(APERO)
    with pytest.raises(DuplicateCollection):
        store.update_collection(kept.id, DESSERTS)
    assert len(store.collections()) == 2


@pytest.mark.parametrize(
    "action",
    [
        lambda store: store.update_collection("deadbeef", APERO),
        lambda store: store.mark_collection_synced("deadbeef", datetime.now(UTC)),
        lambda store: store.delete_collection("deadbeef"),
    ],
)
def test_collections_raise_on_an_unknown_id(store, action):
    store.add_collection(DESSERTS)

    with pytest.raises(CollectionNotFound):
        action(store)
    assert len(store.collections()) == 1


def test_legacy_single_url_becomes_the_first_collection(store, data_dir):
    data_dir.mkdir()
    (data_dir / "collection.json").write_text(json.dumps({"url": APERO}), encoding="utf-8")
    [legacy] = store.collections()
    assert (legacy.name, legacy.url) == ("Apero", APERO)
    assert store.collections()[0].id == legacy.id  # stable until the first save

    store.add_collection(DESSERTS)
    assert [c.url for c in store.collections()] == [APERO, DESSERTS]
    assert not (data_dir / "collection.json").exists()
