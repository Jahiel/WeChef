import logging
import os
import sys
import tempfile
import threading
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, Protocol

from wechef.media import check_image_bytes
from wechef.models import Category, Collection, Draft, Recipe, Sources
from wechef.ocr import OcrError
from wechef.recipe_text import chapter_of, parse_recipe
from wechef.sources import DownloadedPost, PostRef, SourceError
from wechef.store import RecipeStore

logger = logging.getLogger(__name__)

Status = Literal["imported", "known", "failed"]

UNTITLED = "Recette sans titre"
# Where owners picked the dish photo besides the cover: the first 10% and the last 20%.
FRAME_FRACTIONS = (0.05, 0.1, 0.82, 0.9, 0.97)
MAX_SLIDESHOW_CANDIDATES = 6
MAX_SLIDESHOW_READ = 20  # images read per slideshow: bounds the time one post takes


class PostSource(Protocol):
    def download(self, ref: PostRef, workdir: Path) -> DownloadedPost: ...


class ImageReader(Protocol):
    def read(self, images: list[bytes]) -> list[str]: ...


FrameExtractor = Callable[[Path, list[float], Path], list[Path]]


class SyncLocked(Exception):
    pass


@dataclass(frozen=True)
class PostResult:
    url: str
    post_id: str | None
    status: Status
    message: str = ""


@dataclass(frozen=True)
class SyncSnapshot:
    total: int
    results: tuple[PostResult, ...]
    done: bool

    @property
    def counts(self) -> Counter[Status]:
        return Counter(result.status for result in self.results)


class SyncReport:
    """Progress of one sync; written by the sync thread, read via `snapshot()` by the web UI."""

    def __init__(self, total: int) -> None:
        self._lock = threading.Lock()
        self._total = total
        self._results: list[PostResult] = []
        self._done = False

    def record(self, result: PostResult) -> None:
        with self._lock:
            self._results.append(result)

    def finish(self) -> None:
        with self._lock:
            self._done = True

    def snapshot(self) -> SyncSnapshot:
        with self._lock:
            return SyncSnapshot(self._total, tuple(self._results), self._done)


def sync_videos(
    refs: list[PostRef],
    store: RecipeStore,
    source: PostSource,
    reader: ImageReader,
    frames: FrameExtractor,
    report: SyncReport | None = None,
    chapters: Mapping[str, Category] | None = None,
) -> SyncReport:
    """Import posts one by one as drafts to review; failures are recorded and retried next run.

    `chapters` files a post id under its collection's chapter; others go by keywords.
    """
    report = report or SyncReport(len(refs))
    try:
        for ref in refs:
            result = _sync_one(ref, store, source, reader, frames, chapters or {})
            logger.info("%s: %s", result.post_id or result.url, result.status)
            report.record(result)
    finally:
        report.finish()
    return report


def unique_refs(refs: Iterable[PostRef]) -> list[PostRef]:
    """Drop posts listed by several collections, keeping the first occurrence of each id."""
    seen: set[str] = set()
    unique = []
    for ref in refs:
        if ref.id is not None:
            if ref.id in seen:
                continue
            seen.add(ref.id)
        unique.append(ref)
    return unique


def collection_chapters(collection: Collection, refs: list[PostRef]) -> dict[str, Category]:
    """The chapter of each listed post, when the owner gave the collection one."""
    if collection.category is None:
        return {}
    return {ref.id: collection.category for ref in refs if ref.id is not None}


def frame_times(duration_s: float | None) -> list[float]:
    """Instants of the photo candidates taken from a video."""
    if duration_s is None:
        return [1.0, 3.0]
    return sorted({round(duration_s * fraction, 1) for fraction in FRAME_FRACTIONS})


def _is_known(post_id: str | None, store: RecipeStore) -> bool:
    return post_id is not None and (post_id in store.ids() or post_id in store.skipped())


def _sync_one(
    ref: PostRef,
    store: RecipeStore,
    source: PostSource,
    reader: ImageReader,
    frames: FrameExtractor,
    chapters: Mapping[str, Category],
) -> PostResult:
    if _is_known(ref.id, store):
        return PostResult(ref.url, ref.id, "known")
    post_id = ref.id
    try:
        # The temp dir holds the downloaded media and is always deleted.
        with tempfile.TemporaryDirectory(prefix="wechef-") as tmp:
            workdir = Path(tmp)
            post = source.download(ref, workdir / "post")
            post_id = post.id
            if ref.id is None and _is_known(post.id, store):
                return PostResult(ref.url, post.id, "known")
            sources = _sources(post, reader)
            draft = _draft(sources, post.hashtags)
            category = chapters.get(post.id) or chapter_of(draft.title, post.hashtags)
            candidates = _candidates(post, frames, workdir / "frames")
            _save(ref, post, sources, draft, category or Category.plat, candidates, store)
            return PostResult(ref.url, post.id, "imported")
    except SourceError as error:
        logger.warning("post %s failed: %s", post_id or ref.url, error)
        return PostResult(ref.url, post_id, "failed", str(error))
    except Exception:
        logger.exception("post %s failed unexpectedly", post_id or ref.url)
        return PostResult(ref.url, post_id, "failed", "erreur inattendue")


def _sources(post: DownloadedPost, reader: ImageReader) -> Sources:
    image_text = ""
    if post.kind == "photo":  # slideshows often write the recipe on the images
        images = [path.read_bytes() for path in post.files[:MAX_SLIDESHOW_READ]]
        try:
            image_text = "\n".join(reader.read(images))
        except OcrError as error:  # the caption still makes a draft
            logger.warning("post %s: images not read: %s", post.id, error)
    return Sources(
        caption=post.caption,
        subtitles=post.subtitles,
        image_text=image_text,
        language=post.language,
    )


def _draft(sources: Sources, hashtags: Iterable[str]) -> Draft:
    """The recipe written in the caption; what it lacks is taken from the slideshow's text.

    The spoken transcript is not parsed: speech is not structured enough to read without a
    model. It stays in the sources for the owner and the Gemini backup.
    """
    draft = parse_recipe(sources.caption.splitlines(), hashtags)
    if not sources.image_text:
        return draft
    written = parse_recipe(sources.image_text.splitlines())
    missing = [
        field for field in Draft.model_fields if field != "tags" and not getattr(draft, field)
    ]
    return draft.model_copy(update={field: getattr(written, field) for field in missing})


def _spread(paths: list[Path], count: int) -> list[Path]:
    """`count` paths evenly spaced from the first to the last."""
    if len(paths) <= count:
        return paths
    return [paths[round(index * (len(paths) - 1) / (count - 1))] for index in range(count)]


def _candidates(
    post: DownloadedPost, frames: FrameExtractor, frames_dir: Path
) -> list[tuple[bytes, str]]:
    """Photo candidates as (data, image_type): the cover first, then frames or images."""
    if post.kind == "video":
        paths = frames(post.files[0], frame_times(post.duration_s), frames_dir)
    else:
        paths = _spread(post.files, MAX_SLIDESHOW_CANDIDATES)
    if post.cover is not None and post.cover not in paths:
        paths = [post.cover, *paths]
    candidates = []
    for path in paths:
        data = path.read_bytes()
        try:
            candidates.append((data, check_image_bytes(data)))
        except ValueError:
            logger.warning("ignoring candidate %s: not an image", path.name)
    return candidates


def _save(
    ref: PostRef,
    post: DownloadedPost,
    sources: Sources,
    draft: Draft,
    category: Category,
    candidates: list[tuple[bytes, str]],
    store: RecipeStore,
) -> None:
    store.save_frames(post.id, candidates)
    photo = store.save_photo(post.id, *candidates[0]) if candidates else None
    store.save_sources(post.id, sources)
    # recipe.json is written last: its presence marks the post as imported.
    store.save(
        Recipe(
            **draft.model_dump(exclude={"title"}),
            title=draft.title or UNTITLED,
            category=category,
            id=post.id,
            kind=post.kind,
            source_url=ref.url,
            creator=post.creator,
            imported_at=datetime.now(UTC),
            photo=photo,
        )
    )


class SyncLock:
    """Exclusive `DATA_DIR/.sync.lock` holding the owner PID; a dead owner's lock is taken over."""

    def __init__(self, data_dir: Path) -> None:
        self._path = data_dir / ".sync.lock"

    def __enter__(self) -> "SyncLock":
        self._path.parent.mkdir(parents=True, exist_ok=True)
        if not self._try_create():
            if _pid_alive(self._owner_pid()):
                raise SyncLocked("une synchronisation est déjà en cours")
            logger.warning("taking over stale sync lock")
            # shortcut: two processes taking over the same stale lock at once can both win;
            # fine for one user, revisit if sync gets scheduled concurrently.
            self._path.unlink(missing_ok=True)
            if not self._try_create():
                raise SyncLocked("une synchronisation est déjà en cours")
        return self

    def __exit__(self, *_exc: object) -> None:
        self._path.unlink(missing_ok=True)

    def _try_create(self) -> bool:
        try:
            fd = os.open(self._path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            return False
        with os.fdopen(fd, "w") as file:
            file.write(str(os.getpid()))
        return True

    def _owner_pid(self) -> int:
        try:
            return int(self._path.read_text().strip())
        except (OSError, ValueError):
            return 0


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if sys.platform == "win32":
        # os.kill(pid, 0) would terminate the process on Windows.
        import ctypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return ctypes.get_last_error() == 5  # ERROR_ACCESS_DENIED: exists, not ours
        try:
            exit_code = ctypes.c_ulong()
            kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code))
            return exit_code.value == 259  # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True
