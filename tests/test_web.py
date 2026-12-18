import shutil
import time
from datetime import UTC, datetime

import pytest
from conftest import FIXTURES, JPEG
from fastapi.testclient import TestClient
from test_sync import CAPTION, FakeReader, FakeSource

from wechef.config import Settings
from wechef.extract import ExtractionError, QuotaExhausted
from wechef.images import ImageError
from wechef.models import Category, Ingredient, Sources, TextRecipe
from wechef.ocr import OcrError
from wechef.sources import PostRef, SourceError
from wechef.store import RecipeStore
from wechef.sync import SyncLock
from wechef.web.app import (
    API_HEADER,
    DIST_DIR,
    MAX_PASTED_TEXT,
    MAX_UPLOAD_BYTES,
    NOTHING_ON_PHOTOS,
    create_app,
)

RECIPE_ID = "7000000000000000001"
APP = dict([API_HEADER])
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
COLLECTION = "https://www.tiktok.com/@chef/collection/Apero-1"


@pytest.fixture
def data_dir(tmp_path):
    data_dir = tmp_path / "data"
    shutil.copytree(FIXTURES / "data", data_dir)
    return data_dir


@pytest.fixture
def store(data_dir):
    return RecipeStore(data_dir)


@pytest.fixture
def client(data_dir):
    return _client(data_dir)


def _client(data_dir, **fakes):
    """The app on `data_dir`; OCR reads nothing unless a fake reader is given."""
    fakes.setdefault("ocr", FakeReader())  # the real one would download its models
    return TestClient(create_app(Settings(data_dir=data_dir, _env_file=None), **fakes))


def _edit(**changes):
    edit = {
        "title": "Rillettes de thon",
        "category": "aperitif",
        "servings": 6,
        "prep_time_min": None,
        "cook_time_min": 5,
        "ingredients": [
            {"name": "fromage frais", "quantity": "150", "unit": "g"},
            {"name": "thon", "quantity": "1", "unit": "boîte"},
        ],
        "steps": ["Écraser.", "  ", "Servir frais."],
        "tags": ["Thon", " apéro", "thon"],
        "reviewed": True,
        "in_book": False,
        "notes": " Meilleur le lendemain.\nServir frais. ",
    }
    return edit | changes


MUTATING_ROUTES = [
    ("POST", "/api/recipes"),
    ("POST", "/api/recipes/scan"),
    ("POST", "/api/recipes/scan/gemini"),
    ("POST", "/api/recipes/parse-text"),
    ("POST", f"/api/recipes/{RECIPE_ID}/draft"),
    ("PUT", f"/api/recipes/{RECIPE_ID}"),
    ("POST", f"/api/recipes/{RECIPE_ID}/in-book"),
    ("POST", f"/api/recipes/{RECIPE_ID}/photo"),
    ("POST", f"/api/recipes/{RECIPE_ID}/photo/upload"),
    ("POST", f"/api/recipes/{RECIPE_ID}/photo/link"),
    ("DELETE", f"/api/recipes/{RECIPE_ID}"),
    ("POST", "/api/sync"),
    ("POST", "/api/collections"),
    ("PUT", "/api/collections/0123abcd"),
    ("DELETE", "/api/collections/0123abcd"),
    ("POST", "/api/collections/0123abcd/sync"),
]


@pytest.mark.parametrize(("method", "path"), MUTATING_ROUTES)
def test_mutating_routes_require_the_app_header(client, store, method, path):
    before, ids = store.get(RECIPE_ID), store.ids()
    response = client.request(method, path, json=_edit())
    assert response.status_code == 403
    assert store.get(RECIPE_ID) == before
    assert store.ids() == ids


def test_list_and_detail(client):
    listing = client.get("/api/recipes")
    assert listing.status_code == 200
    assert listing.headers["X-Content-Type-Options"] == "nosniff"
    titles = [recipe["title"] for recipe in listing.json()]
    assert "Rillettes de thon express" in titles

    recipe = client.get(f"/api/recipes/{RECIPE_ID}").json()
    assert recipe["photo_url"].startswith(f"/api/recipes/{RECIPE_ID}/files/photo.jpg?v=")
    assert recipe["frames"] == []
    assert client.get("/api/recipes/7000000000000000003").json()["photo_url"] is None


def test_edit_round_trip_persists(client, store):
    response = client.put(f"/api/recipes/{RECIPE_ID}", json=_edit(), headers=APP)
    assert response.status_code == 200
    assert response.json()["tags"] == ["thon", "apéro"]

    recipe = store.get(RECIPE_ID)
    assert recipe.title == "Rillettes de thon"
    assert (recipe.servings, recipe.prep_time_min, recipe.cook_time_min) == (6, None, 5)
    assert [i.name for i in recipe.ingredients] == ["fromage frais", "thon"]
    assert recipe.steps == ["Écraser.", "Servir frais."]
    assert recipe.tags == ["thon", "apéro"]
    assert (recipe.reviewed, recipe.in_book) == (True, False)
    assert recipe.notes == "Meilleur le lendemain.\nServir frais."
    assert recipe.photo == "photo.jpg"  # untouched by the edit


def test_edit_cannot_change_identity_fields(client, store):
    edit = _edit(id="1", photo="x.jpg", source_url="https://evil.com", kind="photo")
    assert client.put(f"/api/recipes/{RECIPE_ID}", json=edit, headers=APP).status_code == 200
    recipe = store.get(RECIPE_ID)
    assert (recipe.id, recipe.photo, recipe.kind) == (RECIPE_ID, "photo.jpg", "video")
    assert recipe.source_url.startswith("https://www.tiktok.com/")


def test_invalid_edit_is_rejected_with_the_fields(client, store):
    before = store.get(RECIPE_ID)
    response = client.put(
        f"/api/recipes/{RECIPE_ID}", json=_edit(title=" ", servings="x"), headers=APP
    )
    assert response.status_code == 422
    assert {item["loc"][1] for item in response.json()["detail"]} == {"title", "servings"}
    assert store.get(RECIPE_ID) == before


def test_add_recipe_by_hand(data_dir, store):
    at = datetime(2026, 12, 1, 18, 0, tzinfo=UTC)
    client = _client(data_dir, clock=lambda: at)
    before = store.ids()
    # Identity fields sent by the client are ignored, like on an edit.
    edit = _edit(id=RECIPE_ID, kind="video", source_url="https://evil.com", photo="x.jpg")

    response = client.post("/api/recipes", json=edit, headers=APP)

    assert response.status_code == 201
    created = response.json()
    assert (created["kind"], created["source_url"], created["photo_url"]) == ("manual", None, None)
    assert store.ids() == before | {created["id"]}
    recipe = store.get(created["id"])
    assert len(recipe.id) < 19  # never a TikTok post id
    assert (recipe.title, recipe.tags, recipe.imported_at) == (
        "Rillettes de thon",
        ["thon", "apéro"],
        at,
    )
    assert recipe.steps == ["Écraser.", "Servir frais."]
    assert store.get(RECIPE_ID).kind == "video"
    assert created["id"] in {r["id"] for r in client.get("/api/recipes").json()}


def test_add_recipe_rejects_invalid_fields(client, store):
    before = store.ids()
    response = client.post("/api/recipes", json=_edit(title=" ", category="x"), headers=APP)
    assert response.status_code == 422
    assert {item["loc"][1] for item in response.json()["detail"]} == {"title", "category"}
    assert store.ids() == before


class FakeImages:
    """Downloadable links, or an ImageError for a link that fails."""

    def __init__(self, links=None):
        self.links = links or {}

    def download(self, url, max_bytes):
        data = self.links.get(url)
        if isinstance(data, ImageError):
            raise data
        if data is None:
            raise ImageError("image injoignable")
        return data


def test_photo_from_link_replaces_photo(data_dir, store):
    client = _client(data_dir, images=FakeImages({"https://img.test/a.png": PNG}))
    response = client.post(
        f"/api/recipes/{RECIPE_ID}/photo/link", json={"url": "https://img.test/a.png"}, headers=APP
    )
    assert response.status_code == 200 and response.json()["photo"] == "photo.png"
    assert store.media_path(RECIPE_ID, "photo.png").read_bytes() == PNG


@pytest.mark.parametrize(
    ("link", "status"),
    [
        ("https://img.test/page.html", 415),
        ("https://img.test/missing.jpg", 422),
        ("https://127.0.0.1/x.jpg", 422),
    ],
    ids=["not-an-image", "unreachable", "refused"],
)
def test_photo_from_link_errors_keep_the_photo(data_dir, store, link, status):
    links = {
        "https://img.test/page.html": b"<html>",
        "https://127.0.0.1/x.jpg": ImageError("adresse non publique refusée"),
    }
    client = _client(data_dir, images=FakeImages(links))
    response = client.post(f"/api/recipes/{RECIPE_ID}/photo/link", json={"url": link}, headers=APP)
    assert response.status_code == status
    assert response.json()["detail"]
    assert store.get(RECIPE_ID).photo == "photo.jpg"


OCR_LINES = [
    "Crêpes",
    "Ingrédients",
    "- 250 g de farine",
    "- 3 œufs",
    "Préparation",
    "1. Mélanger la farine et les œufs.",
]
GEMINI_SCAN = "/api/recipes/scan/gemini"


class FakeBackup:
    """Gemini stand-in: returns `result` (or raises it) and records what it was given."""

    def __init__(self, result):
        self.result = result
        self.given = None

    def structure(self, sources):
        return self._answer(sources)

    def read_photos(self, photos):
        return self._answer(photos)

    def _answer(self, given):
        self.given = given
        if isinstance(result := self.result, Exception):
            raise result
        return result


def _scan(client, pages, path="/api/recipes/scan"):
    files = [("files", (f"page{i}.jpg", data, "image/jpeg")) for i, data in enumerate(pages, 1)]
    return client.post(path, files=files, headers=APP)


def test_scan_reads_the_pages_in_order_and_saves_nothing(data_dir, store):
    reader = FakeReader(OCR_LINES)
    before = store.ids()

    response = _scan(_client(data_dir, ocr=reader), [JPEG + b"page1", PNG])

    assert response.status_code == 200
    draft = response.json()
    assert (draft["title"], draft["category"]) == ("Crêpes", "dessert")
    assert [(i["name"], i["quantity"]) for i in draft["ingredients"]] == [
        ("farine", "250"),
        ("œufs", "3"),
    ]
    assert draft["steps"] == ["Mélanger la farine et les œufs."]
    assert reader.images == [JPEG + b"page1", PNG]
    assert store.ids() == before


@pytest.mark.parametrize(
    ("reader", "pages", "status", "detail"),
    [
        (FakeReader(["Une photo de vacances"]), [JPEG], 422, NOTHING_ON_PHOTOS),
        (
            FakeReader(error=OcrError("lecture du texte impossible")),
            [JPEG],
            502,
            "Lecture impossible : lecture du texte impossible.",
        ),
        (
            FakeReader(OCR_LINES),
            [b"<svg onload=alert(1)>"],
            415,
            "Format refusé : JPEG, PNG ou WebP.",
        ),
        (
            FakeReader(OCR_LINES),
            [JPEG + bytes(MAX_UPLOAD_BYTES)],
            413,
            "Photo trop lourde (10 Mo max).",
        ),
        (FakeReader(OCR_LINES), [JPEG] * 7, 422, "6 photos au plus."),
    ],
    ids=["no-recipe", "unreadable", "not-an-image", "too-large", "too-many"],
)
def test_scan_errors_say_what_happened(data_dir, reader, pages, status, detail):
    response = _scan(_client(data_dir, ocr=reader), pages)
    assert (response.status_code, response.json()["detail"]) == (status, detail)


def test_gemini_reads_the_pages_when_asked(data_dir, store):
    backup = FakeBackup(
        TextRecipe(
            title="Crêpes de mamie",
            ingredients=[Ingredient(name="farine", quantity="250", unit="g")],
            steps=["Mélanger."],
            notes="Repos 1 h.",
        )
    )
    before = store.ids()

    response = _scan(_client(data_dir, backup=backup), [JPEG + b"page1", PNG], GEMINI_SCAN)

    assert response.status_code == 200
    draft = response.json()
    assert (draft["title"], draft["notes"], draft["category"]) == (
        "Crêpes de mamie",
        "Repos 1 h.",
        "dessert",
    )
    assert draft["servings"] is None  # the backup never estimates
    assert backup.given == [(JPEG + b"page1", "image/jpeg"), (PNG, "image/png")]
    assert store.ids() == before


@pytest.mark.parametrize(
    ("result", "status", "detail"),
    [
        (TextRecipe(title="Paysage"), 422, NOTHING_ON_PHOTOS),
        (QuotaExhausted("quota Gemini épuisé"), 429, "Quota Gemini épuisé, réessayez demain."),
        (ExtractionError("Gemini injoignable"), 502, "Gemini indisponible : Gemini injoignable."),
    ],
    ids=["no-recipe", "quota", "gemini-down"],
)
def test_gemini_scan_errors_say_what_happened(data_dir, result, status, detail):
    response = _scan(_client(data_dir, backup=FakeBackup(result)), [JPEG], GEMINI_SCAN)
    assert (response.status_code, response.json()["detail"]) == (status, detail)


def test_gemini_without_api_key_is_a_clear_error(data_dir):
    settings = Settings(data_dir=data_dir, gemini_api_key=None, _env_file=None)
    client = TestClient(create_app(settings, ocr=FakeReader()))
    response = _scan(client, [JPEG], GEMINI_SCAN)
    assert response.status_code == 502
    assert response.json()["detail"] == "Gemini indisponible : GEMINI_API_KEY manquante."


def test_pasted_text_is_read_and_saves_nothing(client, store):
    before = store.ids()

    response = client.post(
        "/api/recipes/parse-text", json={"text": "\n".join(CAPTION)}, headers=APP
    )

    assert response.status_code == 200
    draft = response.json()
    assert (draft["title"], draft["servings"], draft["category"]) == (
        "Gâteau au yaourt",
        6,
        "dessert",
    )
    assert (len(draft["ingredients"]), len(draft["steps"])) == (2, 2)
    assert store.ids() == before


def test_pasted_text_without_a_recipe_or_too_long_is_refused(client):
    path = "/api/recipes/parse-text"
    nothing = client.post(path, json={"text": "Bonne journée à tous !"}, headers=APP)
    assert nothing.status_code == 422
    assert nothing.json()["detail"] == "Aucune recette reconnue dans ce texte."
    too_long = client.post(path, json={"text": "x" * (MAX_PASTED_TEXT + 1)}, headers=APP)
    assert too_long.status_code == 422


def test_sources_show_the_texts_a_recipe_came_from(client, store):
    sources = Sources(caption="Rillettes\n- 1 boîte de thon", subtitles="On écrase.", language="fr")
    store.save_sources(RECIPE_ID, sources)

    assert client.get(f"/api/recipes/{RECIPE_ID}/sources").json() == sources.model_dump()
    assert client.get("/api/recipes/7000000000000000003/sources").json() == Sources().model_dump()
    assert client.get("/api/recipes/123/sources").status_code == 404


def test_gemini_draft_keeps_only_what_the_texts_support(data_dir, store):
    sources = Sources(subtitles="Tu écrases 150 g de fromage frais avec le thon.", language="fr")
    store.save_sources(RECIPE_ID, sources)
    before = store.get(RECIPE_ID)
    backup = FakeBackup(
        TextRecipe(
            title="Rillettes de thon",
            ingredients=[
                Ingredient(name="fromage frais", quantity="150", unit="g"),
                Ingredient(name="thon", quantity="2", unit="boîtes"),  # "2": not in the texts
                Ingredient(name="citron"),  # not named in the texts
            ],
            steps=["Écraser le fromage frais avec le thon.", "Laisser 2 h au frais."],
        )
    )
    client = _client(data_dir, backup=backup)

    response = client.post(f"/api/recipes/{RECIPE_ID}/draft", headers=APP)

    assert response.status_code == 200
    body = response.json()
    assert body["changed"] == 3
    draft = body["draft"]
    assert [(i["name"], i["quantity"]) for i in draft["ingredients"]] == [
        ("fromage frais", "150"),
        ("thon", None),
    ]
    assert draft["steps"] == ["Écraser le fromage frais avec le thon."]
    assert draft["category"] == "aperitif"
    assert backup.given == sources
    assert store.get(RECIPE_ID) == before  # a draft for the editor, not saved


def test_gemini_draft_needs_the_recipe_texts(data_dir, store):
    client = _client(data_dir, backup=FakeBackup(QuotaExhausted("quota Gemini épuisé")))
    path = f"/api/recipes/{RECIPE_ID}/draft"

    empty = client.post(path, headers=APP)
    assert empty.status_code == 422
    assert empty.json()["detail"] == "Aucun texte à compléter pour cette recette."
    store.save_sources(RECIPE_ID, Sources(caption="Rillettes de thon"))
    assert client.post(path, headers=APP).status_code == 429
    assert client.post("/api/recipes/123/draft", headers=APP).status_code == 404


def test_set_in_book(client, store):
    response = client.post(
        f"/api/recipes/{RECIPE_ID}/in-book", json={"in_book": False}, headers=APP
    )
    assert response.status_code == 200 and response.json()["in_book"] is False
    assert store.get(RECIPE_ID).in_book is False


def test_upload_accepts_image_and_replaces_photo(client, store):
    files = {"file": ("x.png", PNG, "image/png")}
    response = client.post(f"/api/recipes/{RECIPE_ID}/photo/upload", files=files, headers=APP)
    assert response.status_code == 200
    assert response.json()["photo"] == "photo.png"
    assert store.get(RECIPE_ID).photo == "photo.png"
    assert not (store.recipe_dir(RECIPE_ID) / "photo.jpg").exists()


@pytest.mark.parametrize(
    ("data", "status"),
    [
        (b"<svg onload=alert(1)>", 415),
        (b"GIF89a" + b"\x00" * 10, 415),
        (JPEG + b"\x00" * MAX_UPLOAD_BYTES, 413),
    ],
    ids=["svg", "gif", "too-large"],
)
def test_upload_rejects_non_images_and_large_files(client, store, data, status):
    files = {"file": ("x.jpg", data, "image/jpeg")}
    response = client.post(f"/api/recipes/{RECIPE_ID}/photo/upload", files=files, headers=APP)
    assert response.status_code == status
    assert response.json()["detail"]
    assert store.get(RECIPE_ID).photo == "photo.jpg"


def test_pick_frame_sets_photo(client, store):
    store.save_frames(RECIPE_ID, [(JPEG + b"frame0", "jpeg"), (PNG, "png")])
    response = client.post(
        f"/api/recipes/{RECIPE_ID}/photo", json={"frame": "frame1.png"}, headers=APP
    )
    assert response.status_code == 200
    assert store.get(RECIPE_ID).photo == "photo.png"
    assert client.get(f"/api/recipes/{RECIPE_ID}/files/frame0.jpg").content == JPEG + b"frame0"


def test_photo_url_changes_when_the_photo_changes(client, store):
    """Browsers reuse an image loaded in the same document for an identical URL."""
    store.save_frames(RECIPE_ID, [(JPEG + b"frame0", "jpeg")])
    before = client.get(f"/api/recipes/{RECIPE_ID}").json()["photo_url"]

    picked = client.post(
        f"/api/recipes/{RECIPE_ID}/photo", json={"frame": "frame0.jpg"}, headers=APP
    )

    after = picked.json()["photo_url"]
    version = store.media_path(RECIPE_ID, "photo.jpg").stat().st_mtime_ns
    assert after == f"/api/recipes/{RECIPE_ID}/files/photo.jpg?v={version}"
    assert after != before
    listed = {r["id"]: r for r in client.get("/api/recipes").json()}
    assert listed[RECIPE_ID]["photo_url"] == after


@pytest.mark.parametrize("frame", ["../recipe.json", "photo.jpg", "frame9.jpg", "recipe.json"])
def test_pick_frame_rejects_other_files(client, frame):
    response = client.post(f"/api/recipes/{RECIPE_ID}/photo", json={"frame": frame}, headers=APP)
    assert response.status_code == 404


def test_photo_route_serves_photo(client):
    response = client.get(f"/api/recipes/{RECIPE_ID}/files/photo.jpg")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/jpeg"


@pytest.mark.parametrize(
    "path",
    [
        f"/api/recipes/{RECIPE_ID}/files/recipe.json",
        f"/api/recipes/{RECIPE_ID}/files/..%2Frecipe.json",
        "/api/recipes/..%2F..%2Fsecret/files/photo.jpg",
        "/api/recipes/1%2F..%2F..%2Fx/files/photo.jpg",
        "/api/recipes/..%5C..%5Cx/files/photo.jpg",
        "/api/recipes/7000000000000000003/files/photo.jpg",  # recipe without photo
        "/api/recipes/abc/files/photo.jpg",
    ],
)
def test_photo_route_rejects_traversal_and_missing_files(client, path):
    assert client.get(path).status_code == 404


def test_delete_removes_recipe_and_blocks_reimport(client, store):
    response = client.delete(f"/api/recipes/{RECIPE_ID}", headers=APP)
    assert response.status_code == 204
    assert RECIPE_ID not in store.ids()
    assert store.skipped()[RECIPE_ID] == "deleted"


def test_sync_while_locked_returns_clear_message(client, data_dir):
    _add_collection(client)
    with SyncLock(data_dir):
        response = client.post("/api/sync", headers=APP)
    assert response.status_code == 409
    assert response.json()["detail"] == "Une synchronisation est déjà en cours."


@pytest.mark.parametrize("url", ["https://evil.com/?tiktok.com", "http://www.tiktok.com/x"])
def test_collections_reject_foreign_urls(client, store, url):
    response = client.post("/api/collections", json={"url": url}, headers=APP)
    assert response.status_code == 422
    assert "URL" in response.json()["detail"]
    assert store.collections() == []


def test_collections_crud(client, store):
    assert client.get("/api/collections").json() == []
    created = client.post("/api/collections", json={"url": COLLECTION}, headers=APP)
    assert created.status_code == 201
    collection = created.json()
    assert collection["name"] == "Apero" and collection["last_synced_at"] is None
    assert collection["category"] is None  # each recipe's chapter comes from its keywords
    again = client.post("/api/collections", json={"url": COLLECTION, "name": "x"}, headers=APP)
    assert again.status_code == 409

    path = f"/api/collections/{collection['id']}"
    edit = {"url": COLLECTION, "name": " Apéro ", "category": "aperitif"}
    saved = client.put(path, json=edit, headers=APP)
    assert saved.status_code == 200
    assert (saved.json()["name"], saved.json()["category"]) == ("Apéro", "aperitif")
    assert client.get("/api/collections").json() == [saved.json()]
    unknown = client.put(path, json=edit | {"category": "soupe"}, headers=APP)
    assert unknown.status_code == 422
    missing = client.put("/api/collections/0123abcd", json={"url": COLLECTION}, headers=APP)
    assert missing.status_code == 404

    assert client.delete(path, headers=APP).status_code == 204
    assert client.delete(path, headers=APP).status_code == 404
    assert store.collections() == []


def test_sync_needs_a_collection(client, data_dir):
    response = client.post("/api/sync", headers=APP)
    assert response.status_code == 422
    assert response.json()["detail"] == "aucune collection enregistrée, ajoutez-en une."
    assert client.post("/api/collections/0123abcd/sync", headers=APP).status_code == 404
    assert not (data_dir / ".sync.lock").exists()


class FakeCollection(FakeSource):
    def __init__(self, kinds, error=None, **options):
        super().__init__(kinds, **options)
        self.error = error

    def list_collection(self, url):
        if self.error is not None:
            raise self.error
        return [PostRef(f"https://www.tiktok.com/@chef/photo/{i}", i) for i in self.kinds]


def _add_collection(client, url=COLLECTION, **fields):
    response = client.post("/api/collections", json={"url": url} | fields, headers=APP)
    assert response.status_code == 201
    return response.json()["id"]


def _start_sync(client, url=COLLECTION):
    """Add the collection, then sync everything: what the header's button does."""
    _add_collection(client, url)
    return client.post("/api/sync", headers=APP)


def _finished_status(client):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        status = client.get("/api/sync/status").json()
        if not status["running"]:
            return status
        time.sleep(0.05)
    raise AssertionError("sync did not finish")


def test_sync_runs_in_background_and_reports(data_dir, store):
    # Photo posts: no ffmpeg involved.
    client = _client(data_dir, source=FakeCollection({"1": "photo", "2": "photo"}, fail={"2"}))

    response = _start_sync(client)
    assert response.status_code == 200 and response.json()["running"] is True

    status = _finished_status(client)
    assert status["snapshot"] == {"total": 2, "done": 2, "counts": {"imported": 1, "failed": 1}}
    assert status["failures"] == [
        {
            "post_id": "2",
            "url": "https://www.tiktok.com/@chef/photo/2",
            "message": "téléchargement échoué",
        }
    ]
    assert store.get("1").reviewed is False  # every post is a draft to review
    assert "2" not in store.ids() | set(store.skipped())  # retried next time
    assert not (data_dir / ".sync.lock").exists()


def test_sync_files_posts_under_their_collection_chapter(data_dir, store):
    client = _client(data_dir, source=FakeCollection({"1": "photo"}))  # a "gateau" post
    _add_collection(client, category="aperitif")

    assert client.post("/api/sync", headers=APP).status_code == 200
    _finished_status(client)
    assert store.get("1").category == Category.aperitif


def test_sync_goes_through_every_collection_once(data_dir, store):
    # The fake lists the same post for both collections: it must be processed once.
    at = datetime(2026, 11, 1, 9, 30, tzinfo=UTC)
    client = _client(data_dir, source=FakeCollection({"1": "photo"}), clock=lambda: at)
    _add_collection(client)
    _add_collection(client, "https://www.tiktok.com/@chef/collection/Desserts-2")

    assert client.post("/api/sync", headers=APP).status_code == 200
    assert _finished_status(client)["snapshot"]["total"] == 1
    assert [c.last_synced_at for c in store.collections()] == [at, at]


def test_sync_one_collection_by_id(data_dir, store):
    client = _client(data_dir, source=FakeCollection({"1": "photo"}))
    first = _add_collection(client)
    second = _add_collection(client, "https://www.tiktok.com/@chef/collection/Desserts-2")

    assert client.post(f"/api/collections/{second}/sync", headers=APP).status_code == 200
    assert _finished_status(client)["snapshot"]["total"] == 1
    synced = {c.id: c.last_synced_at is not None for c in store.collections()}
    assert synced == {first: False, second: True}


def test_sync_listing_error_is_shown_and_releases_lock(data_dir, store):
    source = FakeCollection({}, error=SourceError("impossible de lister la collection"))
    client = _client(data_dir, source=source)

    assert _start_sync(client).status_code == 200
    assert _finished_status(client)["error"] == "Apero : impossible de lister la collection"
    assert store.collections()[0].last_synced_at is None  # a listing that fails does not count
    assert client.post("/api/sync", headers=APP).status_code == 200


def test_book_download(client):
    response = client.get("/api/book.pdf")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.content.startswith(b"%PDF")


def test_unknown_recipe_is_404(client):
    assert client.get("/api/recipes/123").status_code == 404
    assert client.put("/api/recipes/123", json=_edit(), headers=APP).status_code == 404
    assert client.get("/api/nothing").status_code == 404


def test_fonts_are_served_for_the_ui(client):
    response = client.get("/fonts/PT_Serif-Web-Regular.ttf")
    assert response.status_code == 200


@pytest.mark.frontend
@pytest.mark.skipif(not (DIST_DIR / "index.html").is_file(), reason="frontend not built")
def test_pages_serve_the_react_app(client):
    for path in ("/", f"/recipes/{RECIPE_ID}", "/?category=plat"):
        response = client.get(path)
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/html")
        assert response.headers["cache-control"] == "no-cache"
        assert '<div id="root">' in response.text
