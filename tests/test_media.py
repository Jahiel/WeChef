import shutil
import subprocess

import pytest
from conftest import JPEG, M4A, MP4

from wechef.media import check_image_bytes, extract_frames, sniff_mime


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        (JPEG, "jpeg"),
        (b"\x89PNG\r\n\x1a\n" + b"\x00" * 8, "png"),
        (b"RIFF\x00\x00\x00\x00WEBPVP8 ", "webp"),
    ],
)
def test_image_types_from_magic_bytes(data, expected):
    assert check_image_bytes(data) == expected


@pytest.mark.parametrize("data", [b"", b"GIF89a", b"<svg>", MP4, b"%PDF-1.7", b"<script>"])
def test_non_images_rejected(data):
    with pytest.raises(ValueError):
        check_image_bytes(data)


def test_audio_and_video_mime():
    assert sniff_mime(MP4) == "video/mp4"
    assert sniff_mime(M4A) == "audio/mp4"
    assert sniff_mime(b"ID3\x04") == "audio/mpeg"


@pytest.mark.ffmpeg
@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not on PATH")
def test_extract_frames_skips_timestamps_past_the_end(tmp_path):
    video = tmp_path / "clip.mp4"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=duration=2:size=160x120:rate=10",
         "-pix_fmt", "yuv420p", str(video)],
        check=True, timeout=60,
    )  # fmt: skip
    frames = extract_frames(video, [0.5, 1.5, 50.0], tmp_path / "frames")
    assert [frame.name for frame in frames] == ["frame0.jpg", "frame1.jpg"]
    assert all(check_image_bytes(frame.read_bytes()) == "jpeg" for frame in frames)
