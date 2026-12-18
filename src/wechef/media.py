import logging
import subprocess
from pathlib import Path

logger = logging.getLogger(__name__)

FFMPEG_TIMEOUT_S = 60


def sniff_mime(head: bytes) -> str | None:
    """MIME type of the media formats WeChef handles, from the first 16 bytes."""
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    if head[4:8] == b"ftyp":
        # TikTok slideshow audio is M4A even when named .mp3.
        return "audio/mp4" if head[8:11] == b"M4A" else "video/mp4"
    if head.startswith(b"ID3") or head[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"):
        return "audio/mpeg"
    return None


def check_image_bytes(data: bytes) -> str:
    """Return `jpeg`, `png` or `webp` from the magic bytes; raise ValueError otherwise."""
    mime = sniff_mime(data[:16])
    if mime is None or not mime.startswith("image/"):
        raise ValueError("unsupported image type")
    return mime.removeprefix("image/")


def extract_frames(video: Path, timestamps: list[float], out_dir: Path) -> list[Path]:
    """One JPEG per timestamp; timestamps past the end or failing are skipped."""
    out_dir.mkdir(parents=True, exist_ok=True)
    frames = []
    for index, timestamp in enumerate(timestamps):
        out = out_dir / f"frame{index}.jpg"
        command = [
            "ffmpeg", "-nostdin", "-v", "error", "-y",
            "-ss", f"{timestamp:.3f}", "-i", str(video),
            "-frames:v", "1", "-q:v", "2", str(out),
        ]  # fmt: skip
        try:
            result = subprocess.run(command, capture_output=True, timeout=FFMPEG_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            logger.warning("ffmpeg timed out at %.1fs", timestamp)
            continue
        if result.returncode == 0 and out.is_file() and out.stat().st_size > 0:
            frames.append(out)
        else:
            logger.warning("no frame at %.1fs (ffmpeg exit %d)", timestamp, result.returncode)
    return frames
