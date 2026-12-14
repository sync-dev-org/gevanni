"""Video previews read actual frames through the public saved-file helper."""

import pytest
from video_fixtures import DIRECTORY, assert_video_jpeg

from gevanni.core import InputFile
from gevanni.helper import write_thumbnail


@pytest.mark.req("SP-GEVANNI-141")
@pytest.mark.req("SP-GEVANNI-111")
@pytest.mark.parametrize("stored", [False, True], ids=["local", "stored-input"])
def test_video_thumbnail_preserves_its_read_only_source(tmp_path, stored):
    """Local paths and stored inputs yield the quarter-duration frame without changing bytes."""
    pytest.importorskip("cv2")
    original = (DIRECTORY / "2s-h264.mp4").read_bytes()
    path = tmp_path / "video.mp4"
    path.write_bytes(original)
    path.chmod(0o444)
    source = InputFile(path, "video.mp4", "video/mp4") if stored else path
    target = tmp_path / "preview.jpg"
    report = write_thumbnail(source, path=target)
    assert report.paths == (target,) and not report.warnings
    assert_video_jpeg(target.read_bytes(), (0, 255, 0))
    assert path.read_bytes() == original


@pytest.mark.req("SP-GEVANNI-141")
def test_large_video_thumbnail_fits_the_same_image_limit(tmp_path):
    """A landscape video is reduced to a 1024px JPEG while keeping the selected green frame."""
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    source = tmp_path / "large.avi"
    writer = cv2.VideoWriter(str(source), cv2.VideoWriter_fourcc(*"MJPG"), 4, (1280, 720))
    assert writer.isOpened()
    try:
        for index in range(8):
            frame = np.zeros((720, 1280, 3), dtype=np.uint8)
            frame[:, :, 1 if index == 2 else 2] = 255
            writer.write(frame)
    finally:
        writer.release()
    target = tmp_path / "preview.jpg"
    report = write_thumbnail(source, path=target, mime_type="video/x-msvideo")
    assert report.paths == (target,) and not report.warnings
    assert_video_jpeg(target.read_bytes(), (0, 255, 0), size=(1024, 576))
