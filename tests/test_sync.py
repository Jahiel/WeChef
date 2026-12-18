import dataclasses
import json
import subprocess
import sys
import threading
from pathlib import Path

import pytest
from conftest import JPEG, MP4

from wechef.models import Category, Collection
from wechef.ocr import OcrError
from wechef.sources import DownloadedPost, PostRef, SourceError, read_download
from wechef.sync import (
    UNTITLED,
    SyncLock,
    SyncLocked,
    SyncReport,
    collection_chapters,
    frame_times,
    sync_videos,
    unique_refs,
)

CAPTION = [
    "Gâteau au yaourt 🍰",
    "Pour 6 personnes",
    "Ingrédients :",
    "- 1 pot de yaourt",
    "- 3 œufs",
    "Préparation :",
    "1. Mélanger le yaourt et les œufs.",
    "2. Cuire 30 min.",
]


class FakeSource:
    """Writes gallery-dl-shaped output, then parses it with the real reader."""

    def __init__(
        self,
        kinds: dict[str, str],
        fail: set[str] = frozenset(),
        caption: list[str] | None = None,
        subtitles: str = "",
        hashtags: tuple[str, ...] = ("gateau",),
    ) -> None:
        self.kinds = kinds
        self.fail = fail
        self.caption = CAPTION if caption is None else caption
        self.subtitles = subtitles
        self.hashtags = hashtags
        self.workdirs: list[Path] = []

    def download(self, ref: PostRef, workdir: Path) -> DownloadedPost:
        self.workdirs.append(workdir)
        if ref.id in self.fail:
            raise SourceError("téléchargement échoué")
        workdir.mkdir(parents=True)
        kind = self.kinds[ref.id]
        info = {
            "id": ref.id,
            "desc": " ".join(self.caption),
            "contents": [{"desc": line, "textExtra": []} for line in self.caption],
            "textExtra": [{"hashtagName": tag} for tag in self.hashtags],
            "textLanguage": "fr",
            "author": {"uniqueId": "chef"},
            "video": {"duration": 20},
        }
        (workdir / "info.json").write_text(json.dumps(info), encoding="utf-8")
        if kind == "video":
            (workdir / "video00.mp4").write_bytes(MP4)
            (workdir / "cover00.jpg").write_bytes(JPEG + b"cover")
        else:
            for n in range(1, 10):
                (workdir / f"image{n:02}.jpg").write_bytes(JPEG + f"image{n}".encode())
        post = read_download(workdir, ref)
        return dataclasses.replace(post, subtitles=self.subtitles)


class FakeReader:
    """OCR stand-in: the same lines for any image, or an error."""

    def __init__(self, lines: list[str] | None = None, error: Exception | None = None) -> None:
        self.lines = lines or []
        self.error = error
        self.images: list[bytes] = []

    def read(self, images: list[bytes]) -> list[str]:
        self.images += images
        if self.error is not None:
            raise self.error
        return self.lines


def fake_frames(video: Path, timestamps: list[float], out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True)
    paths = []
    for index, timestamp in enumerate(timestamps):
        path = out_dir / f"frame{index}.jpg"
        path.write_bytes(JPEG + f"t={timestamp}".encode())
        paths.append(path)
    return paths


def no_frames(*_args: object) -> list[Path]:
    raise AssertionError("ffmpeg must not run for slideshows")


def _refs(*ids: str) -> list[PostRef]:
    return [PostRef(f"https://www.tiktok.com/@chef/video/{i}", i) for i in ids]


def _statuses(report: SyncReport) -> dict[str | None, str]:
    return {result.post_id: result.status for result in report.snapshot().results}


def test_video_import_saves_a_draft_its_sources_and_photo_candidates(store):
    source = FakeSource({"1": "video"}, subtitles="On mélange le yaourt.")
    report = sync_videos(_refs("1"), store, source, FakeReader(), fake_frames)

    assert _statuses(report) == {"1": "imported"}
    recipe = store.get("1")
    assert (recipe.kind, recipe.creator, recipe.reviewed) == ("video", "@chef", False)
    assert (recipe.title, recipe.category, recipe.servings) == ("Gâteau au yaourt", "dessert", 6)
    assert [(i.name, i.quantity, i.unit) for i in recipe.ingredients] == [
        ("yaourt", "1", "pot"),
        ("œufs", "3", None),
    ]
    assert recipe.steps == ["Mélanger le yaourt et les œufs.", "Cuire 30 min."]
    assert recipe.tags == ["gateau"]
    sources = store.sources("1")
    assert sources.caption == "\n".join(CAPTION)
    assert (sources.subtitles, sources.image_text, sources.language) == (
        "On mélange le yaourt.",
        "",
        "fr",
    )
    frames = store.recipe_dir("1") / "frames"
    assert len(list(frames.iterdir())) == 6  # the cover, then 5 frames
    assert (frames / "frame0.jpg").read_bytes() == JPEG + b"cover"
    assert (frames / "frame1.jpg").read_bytes() == JPEG + b"t=1.0"  # 5% of 20 s
    assert (store.recipe_dir("1") / "photo.jpg").read_bytes() == JPEG + b"cover"


def test_slideshow_text_completes_the_caption_without_ffmpeg(store):
    reader = FakeReader(["Ingrédients", "- 200 g de radis", "- 10 cl de vinaigre"])
    source = FakeSource({"5": "photo"}, caption=["Pickles express", "Le goût du printemps"])
    report = sync_videos(_refs("5"), store, source, reader, no_frames)

    assert _statuses(report) == {"5": "imported"}
    recipe = store.get("5")
    assert recipe.title == "Pickles express"  # from the caption
    assert [i.name for i in recipe.ingredients] == ["radis", "vinaigre"]  # from the images
    assert recipe.category == "base"  # "pickles"
    assert store.sources("5").image_text == "Ingrédients\n- 200 g de radis\n- 10 cl de vinaigre"
    assert len(reader.images) == 9
    frames = sorted((store.recipe_dir("5") / "frames").iterdir())
    assert [path.read_bytes() for path in frames] == [
        JPEG + f"image{n}".encode()
        for n in (1, 3, 4, 6, 7, 9)  # evenly spread
    ]
    assert (store.recipe_dir("5") / "photo.jpg").read_bytes() == JPEG + b"image1"


def test_unreadable_slideshow_still_imports_the_caption(store):
    reader = FakeReader(error=OcrError("lecture du texte impossible"))
    report = sync_videos(_refs("5"), store, FakeSource({"5": "photo"}), reader, no_frames)
    assert _statuses(report) == {"5": "imported"}
    assert store.sources("5").image_text == ""
    assert len(store.get("5").ingredients) == 2


def test_the_collection_chapter_wins_and_plat_is_the_default(store):
    source = FakeSource({"1": "video", "2": "video"}, caption=["Recette de mamie"], hashtags=())
    sync_videos(_refs("1", "2"), store, source, FakeReader(), fake_frames, chapters={"1": "base"})
    assert store.get("1").category == Category.base
    assert store.get("2").category == Category.plat


def test_a_post_without_text_is_an_untitled_draft(store):
    source = FakeSource({"1": "video"}, caption=[])
    sync_videos(_refs("1"), store, source, FakeReader(), fake_frames)
    recipe = store.get("1")
    assert (recipe.title, recipe.ingredients, recipe.steps) == (UNTITLED, [], [])


def test_second_run_processes_nothing(store):
    source = FakeSource({"1": "video", "2": "video"})
    sync_videos(_refs("1", "2"), store, source, FakeReader(), fake_frames)
    store.delete("2")
    store.mark_skipped("2", "deleted")

    again = FakeSource({})
    report = sync_videos(_refs("1", "2"), store, again, FakeReader(), fake_frames)
    assert _statuses(report) == {"1": "known", "2": "known"}
    assert again.workdirs == []


def test_one_failure_does_not_stop_the_others_and_is_retried(store):
    source = FakeSource({"1": "video", "2": "video"}, fail={"2"})
    report = sync_videos(_refs("1", "2"), store, source, FakeReader(), fake_frames)

    assert _statuses(report) == {"1": "imported", "2": "failed"}
    assert report.snapshot().results[1].message == "téléchargement échoué"
    assert store.ids() == {"1"}

    retry = sync_videos(_refs("2"), store, FakeSource({"2": "video"}), FakeReader(), fake_frames)
    assert _statuses(retry) == {"2": "imported"}


def test_unexpected_error_is_recorded_without_details(store):
    def broken_frames(*_args: object) -> list[Path]:
        raise RuntimeError("internal detail")

    report = sync_videos(_refs("1"), store, FakeSource({"1": "video"}), FakeReader(), broken_frames)
    assert report.snapshot().results[0].message == "erreur inattendue"
    assert store.ids() == set()


def test_media_deleted_on_success_and_failure(store):
    source = FakeSource({"1": "video", "2": "video"}, fail={"2"})
    sync_videos(_refs("1", "2"), store, source, FakeReader(), fake_frames)
    assert len(source.workdirs) == 2
    assert not any(workdir.parent.exists() for workdir in source.workdirs)


def test_short_link_dedups_after_download(store):
    sync_videos(_refs("1"), store, FakeSource({"1": "video"}), FakeReader(), fake_frames)

    class ShortLinkSource(FakeSource):
        def download(self, ref: PostRef, workdir: Path) -> DownloadedPost:
            return super().download(PostRef(ref.url, "1"), workdir)

    short = PostRef("https://vm.tiktok.com/ZMabc/", None)
    source = ShortLinkSource({"1": "video"})
    report = sync_videos([short], store, source, FakeReader(), fake_frames)
    assert _statuses(report) == {"1": "known"}


def test_frame_times_cover_the_start_and_the_end():
    assert frame_times(60) == [3.0, 6.0, 49.2, 54.0, 58.2]
    assert frame_times(None) == [1.0, 3.0]


def test_collection_chapters_only_when_the_owner_chose_one():
    refs = [*_refs("1", "2"), PostRef("https://vm.tiktok.com/ZMabc/", None)]
    url = "https://www.tiktok.com/@chef/collection/Apero-1"
    apero = Collection.model_validate({"id": "0123abcd", "url": url, "category": "aperitif"})
    assert collection_chapters(apero, refs) == {"1": "aperitif", "2": "aperitif"}
    assert collection_chapters(apero.model_copy(update={"category": None}), refs) == {}


def test_lock_prevents_concurrent_runs(data_dir):
    with SyncLock(data_dir), pytest.raises(SyncLocked), SyncLock(data_dir):
        pass
    with SyncLock(data_dir):  # released after use
        pass


def test_lock_held_by_another_thread_blocks(data_dir):
    entered, release = threading.Event(), threading.Event()

    def hold() -> None:
        with SyncLock(data_dir):
            entered.set()
            release.wait(5)

    thread = threading.Thread(target=hold)
    thread.start()
    entered.wait(5)
    try:
        with pytest.raises(SyncLocked), SyncLock(data_dir):
            pass
    finally:
        release.set()
        thread.join()


def test_stale_lock_of_dead_process_is_taken_over(data_dir):
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait(30)
    data_dir.mkdir(parents=True)
    (data_dir / ".sync.lock").write_text(str(dead.pid))
    with SyncLock(data_dir):
        assert (data_dir / ".sync.lock").read_text() != str(dead.pid)
    assert not (data_dir / ".sync.lock").exists()


def test_unique_refs_keeps_the_first_of_each_post():
    first, again, other = _refs("1", "1", "2")
    unknown = PostRef("https://www.tiktok.com/t/short", None)
    assert unique_refs([first, unknown, again, other, unknown]) == [first, unknown, other, unknown]
