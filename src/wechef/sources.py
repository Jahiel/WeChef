import dataclasses
import json
import logging
import re
import subprocess
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

import yt_dlp
from yt_dlp.networking.impersonate import ImpersonateTarget

from wechef.models import RECIPE_ID_PATTERN

logger = logging.getLogger(__name__)

DOWNLOAD_TIMEOUT_S = 300
MAX_CAPTION_LENGTH = 5000
MAX_SUBTITLE_BYTES = 512 * 1024
SUBTITLE_TIMEOUT_S = 15
SUBTITLE_HOSTS = ("tiktokcdn.com", "tiktokcdn-eu.com", "tiktokcdn-us.com")
# Subtitle sources: LC = the creator's own captions, ASR = TikTok's transcript of the speech.
# MT (machine translation) is left out: it is a translation, not what was said.
SUBTITLE_SOURCES = ("LC", "ASR")
_POST_ID_IN_PATH = re.compile(r"/(?:video|photo)/([0-9]{1,25})(?:/|$)")
_HANDLE = re.compile(r"^[A-Za-z0-9_.]{1,60}$")
_LANGUAGE = re.compile(r"^[a-z]{2,3}$")
_HASHTAG = re.compile(r"^[^\s#]{1,40}$")


class SourceError(Exception):
    pass


@dataclass(frozen=True)
class PostRef:
    url: str
    id: str | None  # None for short links (vm.tiktok.com): known after download


@dataclass(frozen=True)
class DownloadedPost:
    id: str
    kind: Literal["video", "photo"]
    files: list[Path]  # video: [mp4]; photo: slideshow images in order
    cover: Path | None
    caption: str  # the creator's description, line breaks kept
    creator: str | None  # "@handle"
    duration_s: float | None = None  # video length, None for photos or when unknown
    hashtags: tuple[str, ...] = ()
    language: str | None = None  # of the caption, as TikTok reports it ("fr", "en")
    subtitles: str = ""  # what is said, transcribed by TikTok; "" when there is none


def validate_tiktok_url(url: str) -> str:
    """Return the URL if it is https on tiktok.com or a subdomain; raise SourceError otherwise."""
    url = url.strip()
    # Parsers disagree on "\" and userinfo (evil.com\@tiktok.com): refuse them outright.
    if not url.isprintable() or any(char in url for char in "\\ "):
        raise SourceError("URL invalide")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        raise SourceError("URL invalide") from None
    host = (parts.hostname or "").lower()
    if "@" in parts.netloc or port is not None:
        raise SourceError("URL invalide")
    if parts.scheme != "https" or not (host == "tiktok.com" or host.endswith(".tiktok.com")):
        raise SourceError("URL TikTok attendue (https://…tiktok.com/…)")
    return parts.geturl()


def post_ref(url: str) -> PostRef:
    url = validate_tiktok_url(url)
    match = _POST_ID_IN_PATH.search(urlsplit(url).path)
    return PostRef(url=url, id=match.group(1) if match else None)


class TikTokSource:
    """Lists a public collection with yt-dlp and downloads posts with gallery-dl."""

    def list_collection(self, url: str) -> list[PostRef]:
        options = {
            "extract_flat": True,
            "skip_download": True,
            "quiet": True,
            "no_warnings": True,
            "impersonate": ImpersonateTarget.from_str("chrome"),
        }
        try:
            with yt_dlp.YoutubeDL(options) as ydl:
                info = ydl.extract_info(validate_tiktok_url(url), download=False)
        except yt_dlp.utils.YoutubeDLError:
            raise SourceError("impossible de lister la collection (publique ?)") from None
        return refs_from_listing(info)

    def download(self, ref: PostRef, workdir: Path) -> DownloadedPost:
        command = [
            sys.executable, "-m", "gallery_dl", "--config-ignore", "-q",
            "-D", str(workdir), "-f", "{type}{num:>02}.{extension}",
            "-o", "covers=true", "--write-info-json", "--sleep-request", "1", "--no-mtime",
            "--", validate_tiktok_url(ref.url),
        ]  # fmt: skip
        try:
            result = subprocess.run(command, capture_output=True, timeout=DOWNLOAD_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            raise SourceError("téléchargement trop long") from None
        if result.returncode != 0:
            logger.debug("gallery-dl stderr tail: %s", result.stderr[-500:])
            raise SourceError(f"téléchargement échoué (gallery-dl {result.returncode})")
        post = read_download(workdir, ref)
        url = subtitle_url(_read_info(workdir))
        return dataclasses.replace(post, subtitles=_fetch_subtitles(url) if url else "")


def refs_from_listing(info: dict | None) -> list[PostRef]:
    """Post refs from a yt-dlp flat listing; entries with an unexpected id or URL are dropped."""
    refs = []
    for entry in (info or {}).get("entries") or []:
        post_id, url = str(entry.get("id", "")), str(entry.get("url", ""))
        try:
            ref = post_ref(url)
        except SourceError:
            ref = None
        if ref is None or ref.id != post_id:
            logger.warning("ignoring unexpected listing entry")
            continue
        refs.append(ref)
    return refs


def _read_info(workdir: Path) -> dict:
    try:
        info = json.loads((workdir / "info.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise SourceError("métadonnées absentes") from None
    if not isinstance(info, dict):
        raise SourceError("métadonnées absentes")
    return info


def _dicts(value: object) -> list[dict]:
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _caption(info: dict) -> str:
    """The description with its line breaks: TikTok's `desc` flattens them, `contents` keeps
    one entry per line."""
    lines = [item.get("desc") for item in _dicts(info.get("contents"))]
    caption = "\n".join(line for line in lines if isinstance(line, str))
    if not caption.strip():
        desc = info.get("desc")
        caption = desc if isinstance(desc, str) else ""
    return caption[:MAX_CAPTION_LENGTH]


def _hashtags(info: dict) -> tuple[str, ...]:
    extras = [*_dicts(info.get("textExtra"))]
    for item in _dicts(info.get("contents")):
        extras += _dicts(item.get("textExtra"))
    names = (extra.get("hashtagName") for extra in extras)
    valid = (name for name in names if isinstance(name, str) and _HASHTAG.fullmatch(name))
    return tuple(dict.fromkeys(valid))


def subtitle_url(info: dict) -> str | None:
    """The URL of the post's subtitles in the spoken language, if TikTok has any."""
    video = info.get("video")
    tracks = _dicts(video.get("subtitleInfos")) if isinstance(video, dict) else []
    for source in SUBTITLE_SOURCES:
        for track in tracks:
            url = track.get("Url")
            if track.get("Source") == source and isinstance(url, str) and _subtitle_host(url):
                return url
    return None


def _subtitle_host(url: str) -> bool:
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    return (
        parts.scheme == "https"
        and "@" not in parts.netloc
        and any(host.endswith(f".{domain}") for domain in SUBTITLE_HOSTS)
    )


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args: object, **_kwargs: object) -> None:
        return None  # the CDN serves the file itself: a redirect is an error


def _fetch_subtitles(url: str) -> str:
    """The subtitle text, or "" when it cannot be fetched: subtitles never fail an import."""
    opener = urllib.request.build_opener(_NoRedirect)
    request = urllib.request.Request(url, headers={"User-Agent": "WeChef/1.0"})  # noqa: S310
    try:
        with opener.open(request, timeout=SUBTITLE_TIMEOUT_S) as response:
            raw = response.read(MAX_SUBTITLE_BYTES + 1)
    except (urllib.error.URLError, OSError, ValueError) as error:
        logger.warning("subtitles not fetched: %s", type(error).__name__)
        return ""
    if len(raw) > MAX_SUBTITLE_BYTES:
        logger.warning("subtitles too large, ignored")
        return ""
    return subtitle_text(raw)


def subtitle_text(raw: bytes) -> str:
    """One line per caption from WebVTT (TikTok's transcript) or JSON utterances (the
    creator's own captions); consecutive repeats dropped."""
    text = raw.decode("utf-8", errors="replace")
    if text.lstrip().startswith("{"):
        try:
            utterances = json.loads(text).get("utterances")
        except ValueError:
            return ""
        texts = [utterance.get("text") for utterance in _dicts(utterances)]
        candidates = [line for line in texts if isinstance(line, str)]
    else:
        candidates = [
            re.sub(r"<[^>]+>", "", line)
            for line in text.splitlines()
            if line.strip()
            and "-->" not in line
            and not line.strip().isdigit()
            and not line.startswith(("WEBVTT", "NOTE"))
        ]
    lines: list[str] = []
    for line in (candidate.strip() for candidate in candidates):
        if line and (not lines or lines[-1] != line):
            lines.append(line)
    return "\n".join(lines)


def read_download(workdir: Path, ref: PostRef) -> DownloadedPost:
    """Build a DownloadedPost from gallery-dl's output dir (files named `{type}{num}`)."""
    info = _read_info(workdir)
    post_id = str(info.get("id", ""))
    if not re.fullmatch(RECIPE_ID_PATTERN, post_id) or ref.id not in (None, post_id):
        raise SourceError("identifiant de publication inattendu")

    def named(prefix: str) -> list[Path]:
        return sorted(path for path in workdir.glob(f"{prefix}*") if path.is_file())

    videos, images, covers = named("video"), named("image"), named("cover")
    kind: Literal["video", "photo"]
    if videos:
        kind, files = "video", videos[:1]
    elif images:
        kind, files = "photo", images
    else:
        raise SourceError("aucun média téléchargé")

    author = info.get("author")
    handle = author.get("uniqueId") if isinstance(author, dict) else None
    video = info.get("video")
    duration = video.get("duration") if isinstance(video, dict) else None
    if isinstance(duration, bool) or not isinstance(duration, int | float) or duration <= 0:
        duration = None
    language = info.get("textLanguage")
    return DownloadedPost(
        id=post_id,
        kind=kind,
        files=files,
        # A slideshow's cover is its first image.
        cover=covers[0] if covers else (images[0] if kind == "photo" else None),
        caption=_caption(info),
        creator=f"@{handle}" if isinstance(handle, str) and _HANDLE.fullmatch(handle) else None,
        duration_s=float(duration) if kind == "video" and duration is not None else None,
        hashtags=_hashtags(info),
        language=language if isinstance(language, str) and _LANGUAGE.fullmatch(language) else None,
    )
