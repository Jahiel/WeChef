import contextlib
import logging
import tempfile
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Protocol

from fastapi import Depends, FastAPI, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, StringConstraints

from wechef.book.build import BookError, build_book
from wechef.config import Settings
from wechef.extract import ExtractionError, GeminiBackup, QuotaExhausted
from wechef.images import ImageError, WebImages
from wechef.media import check_image_bytes, extract_frames
from wechef.models import (
    Category,
    Collection,
    CollectionEdit,
    Draft,
    Recipe,
    RecipeEdit,
    Sources,
    TextRecipe,
)
from wechef.ocr import OcrError, RapidOcr
from wechef.recipe_text import chapter_of, ground, parse_recipe
from wechef.sources import PostRef, SourceError, TikTokSource, validate_tiktok_url
from wechef.store import (
    CollectionNotFound,
    DuplicateCollection,
    InvalidRecipeId,
    RecipeNotFound,
    RecipeStore,
)
from wechef.sync import (
    ImageReader,
    PostSource,
    SyncLock,
    SyncLocked,
    SyncReport,
    collection_chapters,
    sync_videos,
    unique_refs,
)

logger = logging.getLogger(__name__)

WEB_DIR = Path(__file__).parent
DIST_DIR = WEB_DIR / "dist"  # the built React app (frontend/, `npm run build`)
FONTS_DIR = WEB_DIR.parent / "book" / "fonts"  # the UI uses the book's typeface
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
UPLOAD_CHUNK_BYTES = 64 * 1024
MAX_SCAN_PHOTOS = 6  # pages of one recipe; the client shrinks each to stay under the proxy cap
MAX_PASTED_TEXT = 20_000
NOTHING_ON_PHOTOS = "Aucune recette lisible sur ces photos."
API_HEADER = ("X-Requested-With", "fetch")


class CollectionSource(PostSource, Protocol):
    def list_collection(self, url: str) -> list[PostRef]: ...


class ImageSource(Protocol):
    def download(self, url: str, max_bytes: int) -> bytes: ...


class Backup(Protocol):
    """The Gemini backup, used only when the owner asks for it."""

    def structure(self, sources: Sources) -> TextRecipe: ...

    def read_photos(self, photos: list[tuple[bytes, str]]) -> TextRecipe: ...


def csrf_guard(request: Request) -> None:
    """A cross-site form cannot set a custom header, and no CORS is allowed."""
    if request.headers.get(API_HEADER[0]) != API_HEADER[1]:
        raise HTTPException(403, "requête refusée")


AppClient = Annotated[None, Depends(csrf_guard)]


class WebSync:
    """One background sync at a time for the web UI; the file lock also excludes the CLI."""

    def __init__(
        self,
        settings: Settings,
        store: RecipeStore,
        reader: ImageReader,
        source: CollectionSource | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._settings = settings
        self._store = store
        self._reader = reader
        self._source = source
        self._clock = clock
        self.running = False
        self.report: SyncReport | None = None
        self.error: str | None = None

    def start(self, collections: list[Collection]) -> None:
        """Start syncing `collections` in one run. Raises SourceError (none given) or SyncLocked."""
        if self.running:
            return
        if not collections:
            raise SourceError("aucune collection enregistrée, ajoutez-en une")
        lock = SyncLock(self._settings.data_dir)
        lock.__enter__()
        self.running, self.report, self.error = True, None, None
        threading.Thread(target=self._run, args=(lock, collections), daemon=True).start()

    def _run(self, lock: SyncLock, collections: list[Collection]) -> None:
        try:
            source = self._source or TikTokSource()
            refs, chapters, errors = self._list(source, collections)
            if refs or not errors:
                self.report = SyncReport(len(refs))
                sync_videos(
                    refs, self._store, source, self._reader, extract_frames, self.report, chapters
                )
            self.error = ". ".join(errors) or None
        except SourceError as error:
            self.error = str(error)
        except Exception:
            logger.exception("web sync failed")
            self.error = "erreur inattendue"
        finally:
            lock.__exit__(None, None, None)
            self.running = False

    def _list(
        self, source: CollectionSource, collections: list[Collection]
    ) -> tuple[list[PostRef], dict[str, Category], list[str]]:
        """List every collection; one that fails is reported and does not stop the others."""
        refs: list[PostRef] = []
        chapters: dict[str, Category] = {}
        errors = []
        for collection in collections:
            try:
                listed = source.list_collection(collection.url)
            except SourceError as error:
                errors.append(f"{collection.name} : {error}")
                continue
            refs.extend(listed)
            # A post in several collections takes the chapter of the first, like unique_refs.
            chapters = collection_chapters(collection, listed) | chapters
            with contextlib.suppress(CollectionNotFound):  # deleted from the page meanwhile
                self._store.mark_collection_synced(collection.id, self._clock())
        return unique_refs(refs), chapters, errors

    def status(self) -> dict:
        """JSON-ready progress for the UI."""
        snapshot = self.report.snapshot() if self.report else None
        counts = snapshot.counts if snapshot else {}
        return {
            "running": self.running,
            "error": self.error,
            "snapshot": {
                "total": snapshot.total,
                "done": len(snapshot.results),
                "counts": {k: counts[k] for k in ("imported", "failed")},
            }
            if snapshot
            else None,
            "failures": [
                {"post_id": r.post_id, "url": r.url, "message": r.message}
                for r in (snapshot.results if snapshot else ())
                if r.status == "failed"
            ],
        }


class InBook(BaseModel):
    in_book: bool


class FramePick(BaseModel):
    frame: str


class PhotoLink(BaseModel):
    url: str


class PastedText(BaseModel):
    text: Annotated[str, StringConstraints(max_length=MAX_PASTED_TEXT)]


def create_app(
    settings: Settings,
    *,
    source: CollectionSource | None = None,
    ocr: ImageReader | None = None,
    backup: Backup | None = None,
    images: ImageSource | None = None,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> FastAPI:
    """JSON API under /api plus the built React app; `source`, `ocr`, `backup` and `images`
    default to TikTok, RapidOCR, Gemini and image download by link (tests pass fakes)."""
    store = RecipeStore(settings.data_dir)
    reader = ocr or RapidOcr(settings.ocr_model_dir)
    web_sync = WebSync(settings, store, reader, source, clock)
    image_source = images or WebImages()

    def gemini(call: Callable[[Backup], TextRecipe]) -> TextRecipe:
        try:
            # Built on use, not at startup: the app runs without an API key.
            return call(backup or GeminiBackup(settings))
        except QuotaExhausted:
            raise HTTPException(429, "Quota Gemini épuisé, réessayez demain.") from None
        except ExtractionError as error:
            raise HTTPException(502, f"Gemini indisponible : {error}.") from None

    def draft_json(draft: Draft) -> dict:
        """A draft for the client's form, with the chapter its keywords name (or null)."""
        return draft.model_dump(mode="json") | {"category": chapter_of(draft.title, draft.tags)}

    def found(draft: Draft, detail: str) -> Draft:
        """`draft` when it holds a recipe; a 422 saying `detail` otherwise."""
        if not (draft.ingredients or draft.steps):
            raise HTTPException(422, detail)
        return draft

    def uploaded_photos(files: list[UploadFile]) -> list[tuple[bytes, str]]:
        """The photos of a recipe's pages as (data, MIME type), checked."""
        if len(files) > MAX_SCAN_PHOTOS:
            raise HTTPException(422, f"{MAX_SCAN_PHOTOS} photos au plus.")
        photos = []
        for file in files:
            # Sync routes: FastAPI runs them in a worker thread, so reading the spooled file
            # blocks nothing; one byte over the cap is enough to refuse it.
            data = file.file.read(MAX_UPLOAD_BYTES + 1)
            if len(data) > MAX_UPLOAD_BYTES:
                raise HTTPException(413, "Photo trop lourde (10 Mo max).")
            try:
                photos.append((data, f"image/{check_image_bytes(data)}"))
            except ValueError:
                raise HTTPException(415, "Format refusé : JPEG, PNG ou WebP.") from None
        return photos

    def recipe_json(recipe: Recipe) -> dict:
        photo_url = None
        if recipe.photo:
            photo_url = f"/api/recipes/{recipe.id}/files/{recipe.photo}"
            try:  # Versioned: browsers reuse an image already shown for an identical URL.
                version = store.media_path(recipe.id, recipe.photo).stat().st_mtime_ns
                photo_url = f"{photo_url}?v={version}"
            except RecipeNotFound:  # file missing on disk: a broken image, not a broken page
                pass
        frames = store.frames(recipe.id)  # candidate names, served by the files route
        return recipe.model_dump(mode="json") | {"photo_url": photo_url, "frames": frames}

    def load(recipe_id: str) -> Recipe:
        try:
            return store.get(recipe_id)
        except (InvalidRecipeId, RecipeNotFound):
            raise HTTPException(404, "recette introuvable") from None

    def set_photo(recipe: Recipe, data: bytes) -> dict:
        photo = store.save_photo(recipe.id, data, check_image_bytes(data))
        recipe = recipe.model_copy(update={"photo": photo})
        store.save(recipe)
        return recipe_json(recipe)

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.mount("/fonts", StaticFiles(directory=FONTS_DIR), name="fonts")

    @app.middleware("http")
    async def security_headers(request: Request, call_next: Callable) -> Response:
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    @app.get("/api/recipes")
    def recipe_list() -> list[dict]:
        return [recipe_json(recipe) for recipe in store.list()]

    @app.post("/api/recipes", status_code=201)
    def recipe_add(edit: RecipeEdit, _: AppClient) -> dict:
        return recipe_json(store.add(edit, clock()))

    @app.post("/api/recipes/scan")
    def recipe_scan(files: list[UploadFile], _: AppClient) -> dict:
        """The recipe read from photos of its pages, in order, by OCR; nothing is saved."""
        photos = uploaded_photos(files)
        try:
            lines = reader.read([data for data, _type in photos])
        except OcrError as error:
            raise HTTPException(502, f"Lecture impossible : {error}.") from None
        return draft_json(found(parse_recipe(lines), NOTHING_ON_PHOTOS))

    @app.post("/api/recipes/scan/gemini")
    def recipe_scan_gemini(files: list[UploadFile], _: AppClient) -> dict:
        """The same pages read by Gemini, for handwriting OCR cannot read; nothing is saved."""
        photos = uploaded_photos(files)
        text = gemini(lambda model: model.read_photos(photos))
        return draft_json(found(Draft.model_validate(text.model_dump()), NOTHING_ON_PHOTOS))

    @app.post("/api/recipes/parse-text")
    def recipe_parse_text(body: PastedText, _: AppClient) -> dict:
        """The recipe in a pasted text; nothing is saved."""
        draft = parse_recipe(body.text.splitlines())
        return draft_json(found(draft, "Aucune recette reconnue dans ce texte."))

    @app.get("/api/recipes/{recipe_id}")
    def recipe_detail(recipe_id: str) -> dict:
        return recipe_json(load(recipe_id))

    @app.get("/api/recipes/{recipe_id}/sources")
    def recipe_sources(recipe_id: str) -> dict:
        """The texts the recipe was imported from; empty for a recipe typed by hand."""
        load(recipe_id)
        return store.sources(recipe_id).model_dump(mode="json")

    @app.post("/api/recipes/{recipe_id}/draft")
    def recipe_draft(recipe_id: str, _: AppClient) -> dict:
        """Gemini's reading of the source texts, kept only where they support it; not saved."""
        load(recipe_id)
        sources = store.sources(recipe_id)
        if not sources.text:
            raise HTTPException(422, "Aucun texte à compléter pour cette recette.")
        text = gemini(lambda model: model.structure(sources))
        draft, changed = ground(text, sources.text, check_names=sources.language == "fr")
        return {"draft": draft_json(draft), "changed": changed}

    @app.put("/api/recipes/{recipe_id}")
    def recipe_save(recipe_id: str, edit: RecipeEdit, _: AppClient) -> dict:
        recipe = Recipe.model_validate(load(recipe_id).model_dump() | edit.model_dump())
        store.save(recipe)
        return recipe_json(recipe)

    @app.post("/api/recipes/{recipe_id}/in-book")
    def recipe_in_book(recipe_id: str, body: InBook, _: AppClient) -> dict:
        recipe = load(recipe_id).model_copy(update={"in_book": body.in_book})
        store.save(recipe)
        return recipe_json(recipe)

    @app.post("/api/recipes/{recipe_id}/photo")
    def recipe_pick_photo(recipe_id: str, body: FramePick, _: AppClient) -> dict:
        recipe = load(recipe_id)
        try:
            if not body.frame.startswith("frame"):
                raise RecipeNotFound(body.frame)
            data = store.media_path(recipe.id, body.frame).read_bytes()
        except RecipeNotFound:
            raise HTTPException(404, "Image introuvable.") from None
        return set_photo(recipe, data)

    @app.post("/api/recipes/{recipe_id}/photo/upload")
    async def recipe_upload_photo(recipe_id: str, file: UploadFile, _: AppClient) -> dict:
        # shortcut: the multipart parser spools the whole body before this runs; the cap below
        # bounds what is stored, the reverse proxy's body limit bounds what is received.
        recipe = load(recipe_id)
        data = bytearray()
        while chunk := await file.read(UPLOAD_CHUNK_BYTES):
            data += chunk
            if len(data) > MAX_UPLOAD_BYTES:
                raise HTTPException(413, "Image trop lourde (10 Mo max).")
        try:
            check_image_bytes(bytes(data))
        except ValueError:
            raise HTTPException(415, "Format refusé : JPEG, PNG ou WebP.") from None
        return set_photo(recipe, bytes(data))

    @app.post("/api/recipes/{recipe_id}/photo/link")
    def recipe_link_photo(recipe_id: str, body: PhotoLink, _: AppClient) -> dict:
        recipe = load(recipe_id)
        try:
            data = image_source.download(body.url, MAX_UPLOAD_BYTES)
            check_image_bytes(data)
        except ImageError as error:
            raise HTTPException(422, f"{error}.") from None
        except ValueError:
            raise HTTPException(415, "Ce lien ne mène pas à une image JPEG, PNG ou WebP.") from None
        return set_photo(recipe, data)

    @app.delete("/api/recipes/{recipe_id}", status_code=204)
    def recipe_delete(recipe_id: str, _: AppClient) -> None:
        load(recipe_id)
        store.delete(recipe_id)
        store.mark_skipped(recipe_id, "deleted")  # so sync does not import it again

    @app.get("/api/recipes/{recipe_id}/files/{name}")
    def recipe_file(recipe_id: str, name: str) -> Response:
        try:
            path = store.media_path(recipe_id, name)
        except (InvalidRecipeId, RecipeNotFound):
            raise HTTPException(404, "fichier introuvable") from None
        media_type = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp"}
        return Response(
            path.read_bytes(),
            media_type=media_type[path.suffix.removeprefix(".")],
            headers={"Cache-Control": "no-cache"},
        )

    def collection_json(collection: Collection) -> dict:
        return collection.model_dump(mode="json")

    def tiktok_url(url: str) -> str:
        try:
            return validate_tiktok_url(url)
        except SourceError as error:
            raise HTTPException(422, f"{error}.") from None

    def start_sync(collections: list[Collection]) -> dict:
        try:
            web_sync.start(collections)
        except SourceError as error:
            raise HTTPException(422, f"{error}.") from None
        except SyncLocked:
            raise HTTPException(409, "Une synchronisation est déjà en cours.") from None
        return web_sync.status()

    def load_collection(collection_id: str) -> Collection:
        for collection in store.collections():
            if collection.id == collection_id:
                return collection
        raise HTTPException(404, "collection introuvable")

    @app.get("/api/collections")
    def collection_list() -> list[dict]:
        return [collection_json(collection) for collection in store.collections()]

    @app.post("/api/collections", status_code=201)
    def collection_add(edit: CollectionEdit, _: AppClient) -> dict:
        try:
            collection = store.add_collection(tiktok_url(edit.url), edit.name, edit.category)
        except DuplicateCollection:
            raise HTTPException(409, "Cette collection est déjà enregistrée.") from None
        return collection_json(collection)

    @app.put("/api/collections/{collection_id}")
    def collection_save(collection_id: str, edit: CollectionEdit, _: AppClient) -> dict:
        url = tiktok_url(edit.url)
        try:
            collection = store.update_collection(collection_id, url, edit.name, edit.category)
        except CollectionNotFound:
            raise HTTPException(404, "collection introuvable") from None
        except DuplicateCollection:
            raise HTTPException(409, "Cette collection est déjà enregistrée.") from None
        return collection_json(collection)

    @app.delete("/api/collections/{collection_id}", status_code=204)
    def collection_delete(collection_id: str, _: AppClient) -> None:
        try:
            store.delete_collection(collection_id)
        except CollectionNotFound:
            raise HTTPException(404, "collection introuvable") from None

    @app.post("/api/collections/{collection_id}/sync")
    def collection_sync(collection_id: str, _: AppClient) -> dict:
        return start_sync([load_collection(collection_id)])

    @app.post("/api/sync")
    def sync_start(_: AppClient) -> dict:
        """Refresh every collection in one run."""
        return start_sync(store.collections())

    @app.get("/api/sync/status")
    def sync_status() -> dict:
        return web_sync.status()

    @app.get("/api/book.pdf")
    def book_pdf() -> Response:
        # Sync endpoint: FastAPI runs it in a worker thread, the event loop stays free.
        with tempfile.TemporaryDirectory(prefix="wechef-web-book-") as tmp:
            out = Path(tmp) / "livre.pdf"
            try:
                build_book(store.list(), settings, out)
            except BookError as error:
                raise HTTPException(500, str(error)) from None
            pdf = out.read_bytes()
        return Response(
            pdf,
            media_type="application/pdf",
            headers={"Content-Disposition": 'attachment; filename="livre.pdf"'},
        )

    if (DIST_DIR / "assets").is_dir():  # hashed file names: safe to cache for a long time
        app.mount("/assets", StaticFiles(directory=DIST_DIR / "assets"), name="assets")

    @app.get("/{path:path}")
    def spa(path: str) -> Response:
        """Every other page is the React app, which routes on the client side."""
        if path.startswith("api/"):
            raise HTTPException(404, "introuvable")
        index = DIST_DIR / "index.html"
        if not index.is_file():
            raise HTTPException(503, "interface non construite : npm run build dans frontend/")
        return FileResponse(index, headers={"Cache-Control": "no-cache"})

    return app
