"""Small synthetic videos with distinct colors at each candidate thumbnail position."""

import io
from pathlib import Path

import pytest

DIRECTORY = Path(__file__).parent / "fixtures" / "thumbnails"
VIDEO_CASES = [
    (f"{seconds}s-{codec}.{extension}", mime, color)
    for seconds, color in [(2, (0, 255, 0)), (6, (0, 0, 255))]
    for codec, extension, mime in [
        ("h264", "mp4", "video/mp4"),
        ("hevc", "mp4", "video/mp4"),
        ("vp9", "webm", "video/webm"),
        ("prores", "mov", "video/quicktime"),
    ]
] + [("first-frame-only.mp4", "video/mp4", (255, 0, 0))]


def assert_video_jpeg(data, color, size=(160, 90)):
    image = pytest.importorskip("PIL.Image")
    with image.open(io.BytesIO(data)) as preview:
        assert preview.format == "JPEG"
        assert preview.size == size
        actual = preview.getpixel((preview.width // 2, preview.height // 2))
        assert all(abs(a - b) < 20 for a, b in zip(actual, color, strict=True)), actual
