import json
import shutil

import pytest
from conftest import FIXTURES, JPEG, M4A, MP4

from wechef.sources import (
    PostRef,
    SourceError,
    post_ref,
    read_download,
    refs_from_listing,
    subtitle_text,
    subtitle_url,
    validate_tiktok_url,
)


@pytest.mark.parametrize(
    "url",
    [
        "https://www.tiktok.com/@chef/video/7599731906015513878",
        "https://tiktok.com/@chef/photo/7635940551019269398",
        "https://vm.tiktok.com/ZMabc123/",
        "  https://www.tiktok.com/@chef/collection/Apero-7689927480333060867  ",
        "HTTPS://WWW.TIKTOK.COM/@chef/video/1",
    ],
)
def test_tiktok_urls_accepted(url):
    assert validate_tiktok_url(url).lower().startswith("https://")


@pytest.mark.parametrize(
    "url",
    [
        "https://evil.com/?tiktok.com",
        "https://evil.com/tiktok.com",
        "https://tiktok.com.evil.com/@chef/video/1",
        "https://eviltiktok.com/@chef/video/1",
        "http://www.tiktok.com/@chef/video/1",
        "ftp://tiktok.com/x",
        "https://evil.com@tiktok.com/x",
        "https://tiktok.com@evil.com/x",
        "https://evil.com\\@tiktok.com/x",
        "https://www.tiktok.com:8443/x",
        "https://www.tiktok.com/x\nhttps://evil.com",
        "https://www.tiktok.com/a b",
        "//www.tiktok.com/x",
        "www.tiktok.com/x",
        "",
        "https://[::1/x",
    ],
)
def test_other_urls_rejected(url):
    with pytest.raises(SourceError):
        validate_tiktok_url(url)


def test_post_ref_reads_id_from_video_and_photo_urls():
    assert post_ref("https://www.tiktok.com/@c/video/123").id == "123"
    assert post_ref("https://www.tiktok.com/@c/photo/456?lang=fr").id == "456"
    assert post_ref("https://vm.tiktok.com/ZMabc123/").id is None


def test_listing_keeps_only_consistent_tiktok_entries():
    listing = json.loads((FIXTURES / "ytdlp_listing.json").read_text(encoding="utf-8"))
    refs = refs_from_listing(listing)
    assert [ref.id for ref in refs] == ["7693869477749869846", "7635940551019269398"]
    assert refs_from_listing(None) == []
    assert refs_from_listing({"entries": None}) == []


def _gallery_dl_output(tmp_path, info_fixture, files):
    workdir = tmp_path / "post"
    workdir.mkdir()
    shutil.copy(FIXTURES / "gallery_dl" / info_fixture, workdir / "info.json")
    for name, data in files.items():
        (workdir / name).write_bytes(data)
    return workdir


def test_read_video_download(tmp_path):
    workdir = _gallery_dl_output(
        tmp_path, "video_info.json", {"video00.mp4": MP4, "cover00.png": b"\x89PNG\r\n\x1a\n"}
    )
    post = read_download(workdir, PostRef("https://www.tiktok.com/x", "7693869477749869846"))
    assert post.kind == "video"
    assert post.files == [workdir / "video00.mp4"]
    assert post.cover == workdir / "cover00.png"
    assert post.creator == "@chef_test"
    assert post.caption == "Pancake de courgette façon croque-monsieur 🥒\nPour 2 personnes"
    assert post.hashtags == ("recette", "healthy")
    assert post.language == "fr"
    assert post.duration_s == 34.0
    assert post.subtitles == ""  # fetched by TikTokSource.download, not read from disk


def test_read_photo_download_orders_images_and_uses_first_as_cover(tmp_path):
    files = {f"image{n:02}.jpg": JPEG for n in (10, 2, 1)} | {"audio00.mp3": M4A}
    workdir = _gallery_dl_output(tmp_path, "photo_info.json", files)
    post = read_download(workdir, PostRef("https://www.tiktok.com/x", None))
    assert post.id == "7635940551019269398"
    assert post.kind == "photo"
    assert [path.name for path in post.files] == ["image01.jpg", "image02.jpg", "image10.jpg"]
    assert post.cover == workdir / "image01.jpg"
    assert post.duration_s is None
    assert post.caption.startswith("L’astuce du chef")  # no `contents`: the flat description
    assert (post.hashtags, post.language) == ((), None)


def test_read_download_rejects_mismatched_id(tmp_path):
    workdir = _gallery_dl_output(tmp_path, "video_info.json", {"video00.mp4": MP4})
    with pytest.raises(SourceError):
        read_download(workdir, PostRef("https://www.tiktok.com/x", "1"))


def test_read_download_rejects_missing_media_or_metadata(tmp_path):
    workdir = _gallery_dl_output(tmp_path, "video_info.json", {})
    with pytest.raises(SourceError):
        read_download(workdir, PostRef("https://www.tiktok.com/x", None))
    (workdir / "info.json").unlink()
    with pytest.raises(SourceError):
        read_download(workdir, PostRef("https://www.tiktok.com/x", None))


def test_read_download_drops_unsafe_creator_and_traversal_id(tmp_path):
    workdir = _gallery_dl_output(tmp_path, "video_info.json", {"video00.mp4": MP4})
    info = json.loads((workdir / "info.json").read_text(encoding="utf-8"))
    info["author"]["uniqueId"] = "<script>"
    info["video"]["duration"] = "34; rm -rf /"
    info["textLanguage"] = "fr; drop"
    info["contents"] = [{"desc": "x" * 6000, "textExtra": [{"hashtagName": "a b"}, {}, "?"]}]
    (workdir / "info.json").write_text(json.dumps(info), encoding="utf-8")
    post = read_download(workdir, PostRef("https://www.tiktok.com/x", None))
    assert post.creator is None
    assert post.duration_s is None
    assert post.language is None
    assert len(post.caption) == 5000
    assert post.hashtags == ("recette", "healthy")  # the top-level ones; invalid names dropped

    info["id"] = "../../etc"
    (workdir / "info.json").write_text(json.dumps(info), encoding="utf-8")
    with pytest.raises(SourceError):
        read_download(workdir, PostRef("https://www.tiktok.com/x", None))


def _track(source, url="https://v16-webapp.tiktokcdn-eu.com/abc/?a=1", fmt="webvtt"):
    return {"Source": source, "Url": url, "Format": fmt, "LanguageCodeName": "fra-FR"}


def test_subtitles_prefer_the_creators_then_tiktoks_transcript_never_a_translation():
    lc = _track("LC", "https://v16-webapp.tiktokcdn-eu.com/lc/", "creator_caption")
    asr, mt = _track("ASR"), _track("MT", "https://v16-webapp.tiktokcdn-eu.com/mt/")
    assert subtitle_url({"video": {"subtitleInfos": [mt, asr, lc]}}) == lc["Url"]
    assert subtitle_url({"video": {"subtitleInfos": [mt, asr]}}) == asr["Url"]
    assert subtitle_url({"video": {"subtitleInfos": [mt]}}) is None
    assert subtitle_url({"video": {"subtitleInfos": "x"}}) is None
    assert subtitle_url({}) is None


@pytest.mark.parametrize(
    "url",
    [
        "http://v16-webapp.tiktokcdn-eu.com/a",
        "https://tiktokcdn-eu.com.evil.com/a",
        "https://eviltiktokcdn.com/a",
        "https://user@v16.tiktokcdn.com/a",
        "https://169.254.169.254/latest",
        "https://[::1/a",
    ],
)
def test_subtitles_only_from_tiktok_cdn(url):
    assert subtitle_url({"video": {"subtitleInfos": [_track("ASR", url)]}}) is None


def test_subtitle_text_reads_webvtt_and_creator_captions():
    vtt = (
        "WEBVTT\n\n1\n00:00:00.120 --> 00:00:02.000\nTu veux faire des <b>chips</b> ?\n\n"
        "2\n00:00:02.000 --> 00:00:03.000\nTu veux faire des chips ?\n"
        "00:00:03.000 --> 00:00:05.000\nPlace les crevettes.\n"
    )
    assert subtitle_text(vtt.encode()) == "Tu veux faire des chips ?\nPlace les crevettes."
    captions = {"utterances": [{"text": "Bonjour"}, {"text": 3}, "x", {"text": " Mélange "}]}
    assert subtitle_text(json.dumps(captions).encode()) == "Bonjour\nMélange"
    assert subtitle_text(b"{not json") == ""
