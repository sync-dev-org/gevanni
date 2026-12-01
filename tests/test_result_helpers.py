import asyncio
import base64
import hashlib
import json
import subprocess
import sys
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner

from gevanni.server import Artifact, Job, Output, Result


def decoded_image(data):
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    return cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)


def image(path, width=100, height=80, color=(0, 0, 255)):
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    path.parent.mkdir(parents=True, exist_ok=True)
    pixels = np.full((height, width, 3), color, dtype=np.uint8)
    assert cv2.imwrite(str(path), pixels)
    return Artifact("image/png", file_path=path)


def saved_images(tmp_path, count=2):
    output = Output(output_dir=tmp_path / "G-0001_demo/output", slug="demo", version=2)
    folder = output.output_dir / "v2-3"
    artifacts = tuple(
        image(folder / f"G-0001_demo_v2-3-{number}.png", color=(number * 50, 0, 0))
        for number in range(1, count + 1)
    )
    return output, folder, Result("accepted-1", "completed", artifacts, take=3)


@pytest.mark.req("SP-GEVANNI-54")
def test_contact_sheet_uses_half_size_grid_and_batch_order(tmp_path):
    """Three still outputs form a half-size two-column JPEG with an empty last cell."""
    from gevanni.helper import write_contact_sheet

    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")

    _, folder, result = saved_images(tmp_path, count=3)
    report = write_contact_sheet(result, folder=folder)
    target = folder / "G-0001_demo_v2-3_contact.jpg"
    assert report.paths == (target,)
    assert report.warnings == ()
    pixels = cv2.imread(str(target))
    assert pixels.shape == (80, 100, 3)
    for y, x, blue in [(10, 10, 50), (10, 60, 100), (50, 10, 150), (50, 60, 0)]:
        assert np.allclose(pixels[y, x], (blue, 0, 0), atol=3)


@pytest.mark.req("SP-GEVANNI-54")
@pytest.mark.parametrize("other_mime", [None, "video/mp4", "audio/wav", "text/plain"])
def test_contact_sheet_requires_multiple_still_outputs(tmp_path, other_mime):
    """A single image or a take containing non-image output has no contact sheet."""
    from gevanni.helper import write_contact_sheet

    _, folder, result = saved_images(tmp_path)
    artifacts = result.artifacts[:1]
    if other_mime is not None:
        artifacts += (replace(result.artifacts[1], mime_type=other_mime),)
    report = write_contact_sheet(replace(result, artifacts=artifacts), folder=folder)
    assert report.paths == report.warnings == ()
    assert not list(folder.glob("*.jpg"))


@pytest.mark.req("SP-GEVANNI-55")
def test_thumbnails_and_center_crop_comparison_stay_beside_each_output(tmp_path):
    """Output and source previews fit 1024 pixels and the comparison places source first."""
    from gevanni.helper import write_thumbnails

    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")

    source = tmp_path / "inputs/source.png"
    image(source, 2000, 1200, (0, 255, 0))
    source_pixels = cv2.imread(str(source))
    source_pixels[:, :400] = (255, 0, 0)
    source_pixels[:, 1600:] = (255, 0, 0)
    assert cv2.imwrite(str(source), source_pixels)
    original = source.read_bytes()
    folder = tmp_path / "c4-v2-3"
    artifacts = tuple(image(folder / f"demo_c4_v2-3-{i}.png", 1200, 2000) for i in (1, 2))
    result = Result("accepted-1", "completed", artifacts, take=3)
    report = write_thumbnails(result, source_image=source, folder=folder)
    assert report.warnings == ()
    assert set(report.paths) == {
        folder / f"{item.file_path.stem}_{suffix}.jpg"
        for item in artifacts
        for suffix in ("thumb", "diff", "source_thumb")
    }
    for item in artifacts:
        stem = item.file_path.stem
        assert cv2.imread(str(folder / f"{stem}_thumb.jpg")).shape == (1024, 614, 3)
        assert cv2.imread(str(folder / f"{stem}_source_thumb.jpg")).shape == (614, 1024, 3)
        comparison = cv2.imread(str(folder / f"{stem}_diff.jpg"))
        assert comparison.shape == (1024, 2048, 3)
        assert np.allclose(comparison[20, 20], (0, 255, 0), atol=3)
        assert np.allclose(comparison[500, 1500], (0, 0, 255), atol=3)
    assert source.read_bytes() == original
    assert list(source.parent.iterdir()) == [source]


@pytest.mark.req("SP-GEVANNI-55")
def test_thumbnails_preserve_small_image_size_and_skip_video(tmp_path):
    """Small previews are not enlarged and a video source produces no previews."""
    from gevanni.helper import write_thumbnails

    cv2 = pytest.importorskip("cv2")

    _, folder, result = saved_images(tmp_path, count=1)
    source = tmp_path / "source.png"
    image(source, 60, 40)
    report = write_thumbnails(result, source_image=source, folder=folder)
    assert len(report.paths) == 3
    assert cv2.imread(str(folder / "G-0001_demo_v2-3-1_thumb.jpg")).shape == (80, 100, 3)
    skipped = write_thumbnails(result, source_image=tmp_path / "source.mp4", folder=folder)
    assert skipped.paths == skipped.warnings == ()


@pytest.mark.req("SP-GEVANNI-54")
@pytest.mark.parametrize("suffix", [".tif", ".tiff", ".dat"])
def test_tiff_outputs_create_contact_sheet_from_extension_or_declared_mime(tmp_path, suffix):
    """Two TIFF outputs form a contact sheet, including TIFF identified only by its MIME."""
    from gevanni.helper import write_contact_sheet

    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    folder = tmp_path / "v1-1"
    artifacts = []
    for number, color in enumerate(((0, 255, 0), (0, 0, 255)), start=1):
        artifact = image(folder / f"demo_v1-1-{number}.tiff", color=color)
        target = artifact.file_path.with_suffix(suffix)
        artifact.file_path.rename(target)
        artifacts.append(Artifact("image/tiff", file_path=target))
    result = Result("accepted", "completed", tuple(artifacts), take=1)
    report = write_contact_sheet(result, folder=folder)
    target = folder / "demo_v1-1_contact.jpg"
    assert report.paths == (target,)
    assert report.warnings == ()
    pixels = cv2.imread(str(target))
    assert pixels.shape == (40, 100, 3)
    assert np.allclose(pixels[20, 20], (0, 255, 0), atol=3)
    assert np.allclose(pixels[20, 70], (0, 0, 255), atol=3)


@pytest.mark.req("SP-GEVANNI-55")
@pytest.mark.parametrize("suffix", [".tif", ".tiff"])
def test_explicit_tiff_source_gets_thumbnails_and_comparison(tmp_path, suffix):
    """An explicitly supplied TIFF source produces all three previews beside a PNG output."""
    from gevanni.helper import write_thumbnails

    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    source = tmp_path / f"inputs/source{suffix}"
    image(source, 200, 120, color=(0, 255, 0))
    before = source.read_bytes()
    _, folder, result = saved_images(tmp_path, count=1)
    report = write_thumbnails(result, source_image=source, folder=folder)
    assert set(report.paths) == {
        folder / f"G-0001_demo_v2-3-1_{kind}.jpg" for kind in ("thumb", "diff", "source_thumb")
    }
    assert report.warnings == ()
    source_thumb = cv2.imread(str(folder / "G-0001_demo_v2-3-1_source_thumb.jpg"))
    assert source_thumb.shape == (120, 200, 3)
    comparison = cv2.imread(str(folder / "G-0001_demo_v2-3-1_diff.jpg"))
    assert comparison.shape == (1024, 2048, 3)
    assert np.allclose(comparison[500, 500], (0, 255, 0), atol=3)
    assert source.read_bytes() == before
    assert list(source.parent.iterdir()) == [source]


@pytest.mark.req("SP-GEVANNI-55")
@pytest.mark.req("SP-GEVANNI-97")
@pytest.mark.parametrize(
    "source_suffix,output_format",
    [(".png", "tif"), (".png", "tiff"), (".tif", "png"), (".tiff", "png")],
)
def test_cli_topaz_fetch_previews_png_to_tiff_and_tiff_to_png(
    tmp_path,
    write_job,
    monkeypatch,
    source_suffix,
    output_format,
    create_cli,
):
    """Topaz fetch creates previews for real TIFF inputs and outputs without an API call."""

    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    source = tmp_path / "inputs" / f"source{source_suffix}"
    image(source, 200, 120, color=(0, 255, 0))
    before = source.read_bytes()
    download = tmp_path / f"download.{output_format}"
    image(download, color=(0, 0, 255))
    encoded = download.read_bytes()
    monkeypatch.setenv("TOPAZ_API_KEY", "synthetic-key")
    monkeypatch.setenv("TOPAZ_BASE_URL", "https://topaz.test/")
    path = write_job(
        "topaz/bloom-2",
        {"source_path": f"inputs/source{source_suffix}", "output_format": output_format},
        slug="demo",
    )

    def respond(request):
        if request.url.path == "/image/v1/status/accepted":
            return httpx.Response(200, json={"status": "Completed", "output_format": output_format})
        if request.url.path == "/image/v1/download/accepted":
            return httpx.Response(200, json={"download_url": "https://storage.test/opaque"})
        assert str(request.url) == "https://storage.test/opaque"
        return httpx.Response(200, content=encoded)

    outcome = CliRunner().invoke(
        create_cli(transport=httpx.MockTransport(respond)),
        ["topaz", "fetch", "--job-id", create_cli.recover("topaz", path, "accepted")],
    )
    assert outcome.exit_code == 0, outcome.output
    assert outcome.stderr == ""
    folder = tmp_path / "output/v1-1"
    assert {item.name for item in folder.glob("*.jpg")} == {
        f"demo_v1-1-1_{kind}.jpg" for kind in ("thumb", "diff", "source_thumb")
    }
    payload = json.loads(outcome.stdout)
    generated = Path(payload["takes"][0]["batches"][0]["file_path"]).resolve()
    assert np.array_equal(decoded_image(generated.read_bytes()), decoded_image(encoded))
    assert generated.suffix == (".png" if output_format == "png" else ".tiff")
    comparison = cv2.imread(str(folder / "demo_v1-1-1_diff.jpg"))
    assert comparison.shape == (1024, 2048, 3)
    assert np.allclose(comparison[500, 500], (0, 255, 0), atol=3)
    assert np.allclose(comparison[500, 1500], (0, 0, 255), atol=3)
    assert source.read_bytes() == before
    assert list(source.parent.iterdir()) == [source]


@pytest.mark.req("SP-GEVANNI-55")
@pytest.mark.req("SP-GEVANNI-57")
@pytest.mark.req("SP-GEVANNI-97")
def test_undecodable_static_source_returns_warnings_without_silent_omission(tmp_path):
    """An SVG input that OpenCV cannot decode reports both missing source-dependent previews."""
    from gevanni.helper import write_result_helpers

    source = tmp_path / "source.svg"
    source.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>')
    output, folder, result = saved_images(tmp_path, count=1)
    job = Job.from_mapping(
        {"app_id": "image", "parameters": {"source_path": "source.svg"}}, base_dir=tmp_path
    )
    report = write_result_helpers(job, result, provider="example", output=output, folder=folder)
    assert set(report.paths) == {
        folder / "G-0001_demo_v2-3-1_thumb.jpg",
        folder / "G-0001_demo.json",
        result.artifacts[0].file_path,
    }
    assert {warning.file_path for warning in report.warnings} == {
        folder / "G-0001_demo_v2-3-1_diff.jpg",
        folder / "G-0001_demo_v2-3-1_source_thumb.jpg",
    }
    assert result.status == "completed"
    assert result.metadata == {}


@pytest.mark.req("SP-GEVANNI-54")
@pytest.mark.req("SP-GEVANNI-57")
def test_undecodable_static_outputs_warn_instead_of_skipping_contact_sheet(tmp_path):
    """Static image MIME outputs with no OpenCV decoder report a missing contact sheet."""
    from gevanni.helper import write_contact_sheet

    folder = tmp_path / "v1-1"
    folder.mkdir()
    artifacts = []
    for number in (1, 2):
        path = folder / f"demo_v1-1-{number}.svg"
        path.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>')
        artifacts.append(Artifact("image/svg+xml", file_path=path))
    result = Result("accepted", "completed", tuple(artifacts), take=1)
    before = {item.file_path: item.file_path.read_bytes() for item in artifacts}
    report = write_contact_sheet(result, folder=folder)
    target = folder / "demo_v1-1_contact.jpg"
    assert report.paths == ()
    assert [warning.file_path for warning in report.warnings] == [target]
    assert not target.exists()
    assert {item.file_path: item.file_path.read_bytes() for item in artifacts} == before
    assert result.status == "completed"


@pytest.mark.req("SP-GEVANNI-56")
@pytest.mark.req("SP-GEVANNI-49")
@pytest.mark.parametrize("parent,identity", [("G-0001_demo", "G-0001_demo"), ("other", "demo")])
def test_result_json_retains_written_inputs_seed_and_metadata(tmp_path, parent, identity):
    """The result JSON retains one generation's job, times and redacted metadata."""
    from gevanni.helper import write_result_json
    from gevanni.server.schema import load_job

    source = tmp_path / "inputs/source.png"
    image(source)
    output = Output(output_dir=tmp_path / parent / "output", slug="demo", version=2)
    folder = output.output_dir / "c4-v2-3"
    folder.mkdir(parents=True)
    job = Job.from_mapping(
        {
            "app_id": "alibaba/qwen-image-3/edit",
            "parameters": {"prompt": "secret-token", "image_urls": ["inputs/source.png"]},
            "iterations": 3,
        },
        base_dir=tmp_path,
    )
    metadata = {
        "seed": 37,
        "submitted_at": "2026-11-29T01:00:00+00:00",
        "completed_at": "2026-11-29T01:01:00+00:00",
        "usage": {"images": 1},
        "credential": "secret-token",
    }
    result = Result("accepted-secret-token", "completed", metadata=metadata, take=3)
    report = write_result_json(job, result, output=output, folder=folder, secrets={"secret-token"})
    assert report.paths == (folder / f"{identity}.json",)
    assert report.warnings == ()
    text = report.paths[0].read_text()
    assert "secret-token" not in text
    payload = json.loads(text)
    assert payload["iterations"] == 1
    assert "matrix_axes" not in payload
    assert payload["parameters"]["seed"] == 37
    assert payload["parameters"]["image_urls"] == ["inputs/source.png"]
    assert payload["input_files"] == [
        {"path": "inputs/source.png", "sha256": hashlib.sha256(source.read_bytes()).hexdigest()}
    ]
    assert payload["output_dir"] == str(output.output_dir)
    assert payload["slug"] == "demo"
    entry = payload["results"][0]
    assert entry["request_id"] == "accepted-[REDACTED]"
    assert entry["seed"] == 37
    assert entry["submitted_at"] == metadata["submitted_at"]
    assert entry["completed_at"] == metadata["completed_at"]
    assert entry["metadata"]["usage"] == {"images": 1}
    replay = load_job(report.paths[0])
    assert replay.iterations == 1
    assert replay.parameters == payload["parameters"]
    assert replay.output_dir == output.output_dir
    again = write_result_json(job, result, output=output, folder=folder)
    assert again.warnings == ()
    assert len(json.loads(again.paths[0].read_text())["results"]) == 2


@pytest.mark.req("SP-GEVANNI-57")
@pytest.mark.req("SP-GEVANNI-56")
@pytest.mark.parametrize("loading", ["mapping", "json", "constructor"])
def test_result_json_preserves_paths_and_hashes_local_file_contents(tmp_path, monkeypatch, loading):
    """Result records retain written paths and hash local inputs while excluding remote URLs."""
    from gevanni.helper import write_result_json
    from gevanni.server.schema import StoredJob, load_job

    (tmp_path / "inputs").mkdir()
    source = tmp_path / "inputs/source.bin"
    source.write_bytes(b"original input\x00\xff")
    (tmp_path / "alias.bin").symlink_to(source)
    document = tmp_path / "inputs/document.pdf"
    document.write_bytes(b"%PDF-1.7\nreference document")
    reference = tmp_path / "inputs/reference.bin"
    reference.write_bytes(b"nested URL input")
    payload = {
        "app_id": "example-image",
        "parameters": {
            "images": [
                "./alias.bin",
                "https://example.test/input.png",
                "data:image/png;base64,AA==",
            ],
            "documents": ["inputs/document.pdf"],
            "nested": {
                "file_path": Path("inputs/source.bin"),
                "references": [{"url": "inputs/reference.bin"}],
            },
            "prompt": "not/a/file.txt",
        },
        "output_dir": "./output/",
        "slug": "demo",
    }
    if loading == "json":
        path = tmp_path / "job.json"
        path.write_text(json.dumps(payload, default=str))
        job = load_job(path)
    elif loading == "mapping":
        job = StoredJob.from_mapping(payload, base_dir=tmp_path)
    else:
        monkeypatch.chdir(tmp_path)
        job = StoredJob(**payload)
    folder = tmp_path / "output/v1-1"
    folder.mkdir(parents=True)
    result = Result("accepted", "completed")
    report = write_result_json(job, result, output=job, folder=folder)
    assert not report.warnings
    record = json.loads(report.paths[0].read_text())
    assert record["parameters"] == json.loads(json.dumps(payload["parameters"], default=str))
    assert record["output_dir"] == payload["output_dir"]
    assert record["input_files"] == [
        {"path": "./alias.bin", "sha256": hashlib.sha256(source.read_bytes()).hexdigest()},
        {
            "path": "inputs/document.pdf",
            "sha256": hashlib.sha256(document.read_bytes()).hexdigest(),
        },
        {"path": "inputs/source.bin", "sha256": hashlib.sha256(source.read_bytes()).hexdigest()},
        {
            "path": "inputs/reference.bin",
            "sha256": hashlib.sha256(reference.read_bytes()).hexdigest(),
        },
    ]
    # Re-submission uses the original root, as the REST service does.
    replay = StoredJob.from_mapping(record, base_dir=tmp_path)
    assert replay.output_dir == folder.parent
    assert replay.parameters == record["parameters"]


@pytest.mark.req("SP-GEVANNI-57")
@pytest.mark.req("SP-GEVANNI-56")
def test_unreadable_input_skips_result_json_without_changing_existing_record(tmp_path):
    """A missing input leaves any existing result record intact and reports a warning."""
    from gevanni.helper import write_result_json

    source = tmp_path / "source.bin"
    source.write_bytes(b"input")
    job = Job.from_mapping(
        {"app_id": "example-image", "parameters": {"file": "source.bin"}}, base_dir=tmp_path
    )
    output = Output(output_dir=tmp_path, slug="demo")
    result = Result("accepted", "completed")
    first = write_result_json(job, result, output=output, folder=tmp_path)
    assert not first.warnings
    before = first.paths[0].read_bytes()
    source.unlink()
    report = write_result_json(job, result, output=output, folder=tmp_path)
    assert not report.paths and len(report.warnings) == 1
    assert report.warnings[0].file_path == first.paths[0]
    assert first.paths[0].read_bytes() == before and result.status == "completed"


@pytest.mark.req("SP-GEVANNI-57")
@pytest.mark.req("SP-GEVANNI-56")
def test_non_json_metadata_warns_without_writing_or_changing_result(tmp_path):
    """A non-finite seed skips the JSON file and warns while keeping the completed generation."""
    from gevanni.helper import write_result_json

    output = Output(output_dir=tmp_path, slug="image")
    job = Job(app_id="example-image", parameters={"prompt": "A"})
    result = Result("accepted", "completed", metadata={"seed": float("inf")})
    report = write_result_json(job, result, output=output, folder=tmp_path)
    assert report.paths == ()
    assert len(report.warnings) == 1
    assert report.warnings[0].file_path == tmp_path / "image.json"
    assert "Could not write result JSON" in report.warnings[0].message
    assert not (tmp_path / "image.json").exists()
    assert result.status == "completed" and result.metadata["seed"] == float("inf")


@pytest.mark.req("SP-GEVANNI-57")
@pytest.mark.req("SP-GEVANNI-97")
def test_unreadable_image_and_json_write_failure_leave_generation_unchanged(tmp_path):
    """Invalid outputs warn while a valid image receives metadata despite a blocked JSON file."""
    from gevanni.helper import write_result_helpers

    output, folder, result = saved_images(tmp_path)
    result.artifacts[1].file_path.write_bytes(b"invalid image")
    (folder / "G-0001_demo.json").mkdir()
    before = {p: p.read_bytes() for p in folder.iterdir() if p.is_file()}
    report = write_result_helpers(
        Job(app_id="test", parameters={}), result, provider="example", output=output, folder=folder
    )
    valid = result.artifacts[0].file_path
    invalid = result.artifacts[1].file_path
    assert report.paths == (valid,)
    assert {warning.file_path.name for warning in report.warnings} == {
        "G-0001_demo_v2-3_contact.jpg",
        "G-0001_demo.json",
        invalid.name,
    }
    assert result.status == "completed"
    assert result.metadata == {}
    assert invalid.read_bytes() == before[invalid]
    assert (decoded_image(valid.read_bytes()) == decoded_image(before[valid])).all()
    assert set(folder.iterdir()) == {*before, folder / "G-0001_demo.json"}


@pytest.mark.req("SP-GEVANNI-57")
@pytest.mark.req("SP-GEVANNI-97")
def test_missing_media_extra_warns_for_images_and_still_writes_json(tmp_path, monkeypatch):
    """Without media every image helper warns while the independent JSON is written."""
    from gevanni.helper import write_result_helpers

    output, folder, result = saved_images(tmp_path)
    source = tmp_path / "source.png"
    image(source)
    monkeypatch.setitem(sys.modules, "cv2", None)
    monkeypatch.setitem(sys.modules, "PIL", None)
    report = write_result_helpers(
        Job(app_id="test", parameters={}),
        result,
        provider="example",
        output=output,
        folder=folder,
        source_image=source,
    )
    assert report.paths == (folder / "G-0001_demo.json",)
    assert len(report.warnings) == 9
    assert all("media" in warning.message.lower() for warning in report.warnings)
    assert not list(folder.glob("*.jpg"))


@pytest.mark.req("SP-GEVANNI-58")
def test_import_and_saved_library_run_and_fetch_do_not_need_opencv_or_write_helpers(tmp_path):
    """Library import, run and fetch work without media and save only generated output."""
    script = """
import asyncio
import sys
sys.modules["cv2"] = None
import base64
import httpx
from pathlib import Path
from gevanni.core import GeminiConfig
from gevanni.server import Job, Output, Session

def respond(request):
    return httpx.Response(200, json={"id": "accepted", "status": "completed", "steps": [
        {"type": "model_output", "content": [{"type": "image", "mime_type": "image/png",
         "data": base64.b64encode(b"image").decode()}]}
    ]})

async def exercise():
    async with Session("gemini", config=GeminiConfig(api_key="synthetic"),
                       transport=httpx.MockTransport(respond)) as session:
        job = Job(app_id="gemini-nano-banana-2.1", parameters={"prompt": "image"})
        output = Output(output_dir=Path(sys.argv[1]), slug="demo")
        await session.run(job, output=output)
        await session.run_all(job, output=output)
        await session.fetch("accepted", output=output)

asyncio.run(exercise())
"""
    outcome = subprocess.run(
        [sys.executable, "-c", script, str(tmp_path / "out")],
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert outcome.returncode == 0, outcome.stderr
    files = list((tmp_path / "out").rglob("*.*"))
    assert len(files) == 3
    assert {path.suffix for path in files} == {".png"}
    assert all(path.read_bytes() == b"image" for path in files)


def response_images(data, count=1, **metadata):
    return {
        "id": "accepted",
        "status": "completed",
        **metadata,
        "steps": [
            {
                "type": "model_output",
                "content": [
                    {"type": "image", "mime_type": "image/png", "data": data} for _ in range(count)
                ],
            }
        ],
    }


@pytest.mark.req("SP-GEVANNI-56")
@pytest.mark.req("SP-GEVANNI-58")
@pytest.mark.parametrize("operation", ["run", "fetch"])
def test_cli_writes_previews_and_original_job_paths_after_saving(
    tmp_path,
    write_job,
    monkeypatch,
    operation,
    create_cli,
):
    """CLI run and fetch retain the written paths and input hashes beside saved previews."""

    source = tmp_path / "source.png"
    image(source)
    data = base64.b64encode(source.read_bytes()).decode()
    requests = []
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-key")

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json=response_images(data, count=2, seed=37))

    app = create_cli(transport=httpx.MockTransport(respond))
    path = write_job(parameters={"prompt": "image", "images": ["source.png"]})
    args = ["gemini", operation, "-c", str(path)]
    if operation == "fetch":
        args = ["gemini", "fetch", "--job-id", create_cli.recover("gemini", path, "accepted")]
    outcome = CliRunner().invoke(app, args)
    assert outcome.exit_code == 0, outcome.output
    assert (
        outcome.stderr == ""
        if operation == "fetch"
        else outcome.stderr.startswith("Job accepted: ")
    )
    folder = tmp_path / "output/v1-1"
    assert len(list(folder.glob("*.jpg"))) == 7
    sidecar = folder / "robot.json"
    payload = json.loads(sidecar.read_text())
    assert payload["parameters"]["images"] == ["source.png"]
    assert payload["output_dir"] == "output"
    assert payload["input_files"] == [
        {"path": "source.png", "sha256": hashlib.sha256(source.read_bytes()).hexdigest()}
    ]
    assert payload["parameters"]["seed"] == 37
    assert payload["results"][0]["request_id"] == "accepted"
    submitted = payload["results"][0]["submitted_at"]
    assert (submitted is not None) == (operation == "run")
    assert payload["results"][0]["completed_at"] is not None
    assert len(requests) == 1
    assert list(tmp_path.glob("*_thumb.jpg")) == []


@pytest.mark.req("SP-GEVANNI-54")
@pytest.mark.req("SP-GEVANNI-55")
@pytest.mark.req("SP-GEVANNI-56")
@pytest.mark.req("SP-GEVANNI-58")
@pytest.mark.req("SP-GEVANNI-45")
@pytest.mark.req("SP-GEVANNI-97")
@pytest.mark.parametrize(
    "parent,identity", [("generic", "different"), ("G-0042_demo", "G-0042_demo")]
)
def test_cli_matrix_writes_cell_previews_and_retains_each_cells_input_paths(
    tmp_path,
    write_job,
    monkeypatch,
    parent,
    identity,
    create_cli,
):
    """Each cell retains its written inputs, input hashes, seed and single-generation settings."""

    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    sources = [tmp_path / "inputs" / name for name in ("one.png", "two.png")]
    colors = [(0, 255, 0), (255, 0, 0)]
    for source, color in zip(sources, colors, strict=True):
        image(source, color=color)
    originals = [source.read_bytes() for source in sources]
    data = base64.b64encode(originals[0]).decode()
    requests = []
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-key")

    def respond(request):
        requests.append(json.loads(request.content))
        return httpx.Response(200, json=response_images(data, count=2))

    root = tmp_path / parent / "output"
    path = write_job(
        parameters={"prompt": "base", "images": ["inputs/one.png"], "seed": 5},
        output_dir=str(root),
        slug="different",
        iterations=7,
        matrix_axes={
            "mode": "cartesian",
            "axes": [
                {
                    "fields": ["prompt", "images", "seed"],
                    "value_set": [
                        ["first", ["inputs/one.png"], 11],
                        [None, ["inputs/two.png"], 22],
                    ],
                }
            ],
        },
    )
    app = create_cli(transport=httpx.MockTransport(respond))
    outcome = CliRunner().invoke(app, ["gemini", "run", "-c", str(path)])
    assert outcome.exit_code == 0, outcome.output
    assert outcome.stderr.startswith("Job accepted: ")
    payload = json.loads(outcome.stdout)
    assert payload["matrix"] is True and payload["status"] == "completed"
    assert len(requests) == 2
    for number, (source, color, seed, prompt) in enumerate(
        zip(sources, colors, [11, 22], ["first", "base"], strict=True), start=1
    ):
        folder = root / f"c{number}-v1-1"
        sidecar = folder / f"{identity}.json"
        assert sidecar.is_file()
        if identity != "different":
            assert not (folder / "different.json").exists()
        generated = [
            Path(item["file_path"]).resolve()
            for item in payload["cells"][number - 1]["takes"][0]["batches"]
        ]
        assert all(
            item.parent == folder
            and np.array_equal(decoded_image(item.read_bytes()), decoded_image(originals[0]))
            for item in generated
        )
        stem = generated[0].stem.rsplit("-", 1)[0]
        assert {item.name for item in folder.glob("*.jpg")} == {
            f"{stem}_contact.jpg",
            *(
                f"{item.stem}_{kind}.jpg"
                for item in generated
                for kind in ("thumb", "diff", "source_thumb")
            ),
        }
        preview = cv2.imread(str(folder / f"{generated[0].stem}_source_thumb.jpg"))
        assert np.allclose(preview[20, 20], color, atol=3)
        job = json.loads(sidecar.read_text())
        assert job["parameters"]["prompt"] == prompt
        relative_source = source.relative_to(tmp_path).as_posix()
        assert job["parameters"]["images"] == [relative_source]
        assert job["input_files"] == [
            {"path": relative_source, "sha256": hashlib.sha256(source.read_bytes()).hexdigest()}
        ]
        assert job["parameters"]["seed"] == seed
        assert job["output_dir"] == str(folder)
        assert job["slug"] == "different"
        assert job["iterations"] == 1 and "matrix_axes" not in job
        assert job["results"][0]["request_id"] == "accepted"
        assert job["results"][0]["submitted_at"] is not None
        assert job["results"][0]["completed_at"] is not None
    assert len(requests) == 2
    assert [source.read_bytes() for source in sources] == originals
    assert sorted(sources[0].parent.iterdir()) == sorted(sources)


@pytest.mark.req("SP-GEVANNI-44")
@pytest.mark.req("SP-GEVANNI-56")
@pytest.mark.req("SP-GEVANNI-57")
@pytest.mark.req("SP-GEVANNI-58")
@pytest.mark.parametrize("failure", [False, True])
@pytest.mark.parametrize("helper_failure", ["media", "json"])
def test_cli_matrix_helpers_keep_skips_partial_results_and_warning_exit_codes(
    tmp_path,
    write_job,
    monkeypatch,
    failure,
    helper_failure,
    create_cli,
):
    """Only new successful cells get helpers, while warnings preserve matrix output and failures."""

    key = "synthetic-private-key"
    monkeypatch.setenv("GEMINI_API_KEY", key)
    monkeypatch.setitem(sys.modules, "cv2", None)
    root = tmp_path / "output"
    skipped = root / "c1-v1-1"
    skipped.mkdir(parents=True)
    (skipped / "robot_c1_v1-1-1.png").write_bytes(b"previous")
    (skipped / "robot.json").write_bytes(b"previous helper")
    before = {item.name: item.read_bytes() for item in skipped.iterdir()}
    if helper_failure == "json":
        (root / "c2-v1-1/robot.json").mkdir(parents=True)
    path = write_job(
        parameters={"prompt": "base"},
        max_concurrency=1,
        matrix_axes={
            "mode": "cartesian",
            "axes": [{"field": "prompt", "values": ["skip", key, "last"]}],
        },
    )
    submitted = []
    data = base64.b64encode(b"generated").decode()

    def respond(request):
        submitted.append(json.loads(request.content))
        if failure and len(submitted) == 2:
            return httpx.Response(400, json={"error": {"message": "generation failed"}})
        return httpx.Response(200, json=response_images(data, count=2))

    outcome = CliRunner().invoke(
        create_cli(transport=httpx.MockTransport(respond)),
        ["gemini", "run", "-c", str(path)],
    )
    assert outcome.exit_code == (1 if failure else 0), outcome.output
    payload = json.loads(outcome.stdout)
    assert set(payload) == {"id", "matrix", "status", "cells", "skipped_cells"}
    assert payload["status"] == ("failed" if failure else "completed")
    assert payload["skipped_cells"] == [{"cell": 1, "take": 1}]
    assert [item["cell"] for item in payload["cells"]] == [2, 3]
    assert payload["cells"][0]["status"] == "completed"
    assert payload["cells"][1]["status"] == ("failed" if failure else "completed")
    assert len(submitted) == 2
    assert {item.name: item.read_bytes() for item in skipped.iterdir()} == before
    assert "contact sheet" in outcome.stderr and "gevanni[media]" in outcome.stderr
    if helper_failure == "json":
        assert "Could not write result JSON" in outcome.stderr
        assert (root / "c2-v1-1/robot.json").is_dir()
    else:
        sidecar = json.loads((root / "c2-v1-1/robot.json").read_text())
        assert sidecar["parameters"]["prompt"] == "[REDACTED]"
    assert (root / "c3-v1-1/robot.json").is_file() == (not failure)
    assert not list(root.rglob("*.jpg"))
    assert [item.read_bytes() for item in sorted((root / "c2-v1-1").glob("*.png"))] == [
        b"generated"
    ] * 2
    assert key not in outcome.stdout + outcome.stderr


@pytest.mark.req("SP-GEVANNI-44")
@pytest.mark.req("SP-GEVANNI-58")
@pytest.mark.parametrize("saved", [False, True])
@pytest.mark.parametrize("failure", [False, True])
def test_library_matrix_returns_cell_jobs_without_writing_result_helpers(
    tmp_path, monkeypatch, saved, failure
):
    """Matrix outcomes retain redacted standalone cell jobs without running helpers."""
    from gevanni.core import GeminiConfig
    from gevanni.server import GenerationBatchError, Session
    from gevanni.server.schema import load_job

    monkeypatch.setitem(sys.modules, "cv2", None)
    key = "synthetic-private-key"
    job = Job.from_mapping(
        {
            "app_id": "gemini-nano-banana-2.1",
            "parameters": {"prompt": "base", "seed": 5},
            "iterations": 3,
            "matrix_axes": {
                "mode": "cartesian",
                "axes": [{"fields": ["prompt", "seed"], "value_set": [[key, 11], ["last", 22]]}],
            },
        },
        base_dir=tmp_path,
    )
    root = tmp_path / "output"
    submitted = []

    def respond(request):
        submitted.append(json.loads(request.content))
        if failure and len(submitted) == 2:
            return httpx.Response(400, json={"error": {"message": "generation failed"}})
        return httpx.Response(
            200, json=response_images(base64.b64encode(b"image").decode(), count=2)
        )

    async def exercise():
        async with Session(
            "gemini", config=GeminiConfig(api_key=key), transport=httpx.MockTransport(respond)
        ) as session:
            if failure:
                with pytest.raises(GenerationBatchError) as caught:
                    await session.run_matrix(
                        job, output=Output(output_dir=root, slug="demo") if saved else None
                    )
                return caught.value.matrix_result
            return await session.run_matrix(
                job, output=Output(output_dir=root, slug="demo") if saved else None
            )

    result = asyncio.run(exercise())
    assert [cell.job.parameters["prompt"] for cell in result.cells] == ["[REDACTED]", "last"]
    assert [cell.job.parameters["seed"] for cell in result.cells] == [11, 22]
    assert all(cell.job.matrix_axes is None and cell.job.iterations == 1 for cell in result.cells)
    assert all(cell.job.base_dir == tmp_path for cell in result.cells)
    assert key not in repr(result)
    assert result.cells[0].result.status == "completed"
    assert (result.cells[1].result is None) == failure
    if saved:
        children = sorted(root.glob("*/*-job.json"))
        assert len(children) == 2
        for cell, child in zip(result.cells, children, strict=True):
            stored = load_job(child)
            assert cell.job.output_dir == stored.output_dir == child.parent
            assert cell.job.parameters["seed"] == stored.parameters["seed"]
            assert cell.job.slug == stored.slug
        assert set(root.glob("*/*.json")) == set(children)
        assert not list(root.rglob("*.jpg"))
    else:
        assert not root.exists()


@pytest.mark.req("SP-GEVANNI-55")
@pytest.mark.req("SP-GEVANNI-58")
def test_multiple_local_inputs_do_not_get_single_input_previews(
    tmp_path, write_job, monkeypatch, create_cli
):
    """Two local input images still get a result JSON without single-source comparisons."""

    for name in ("one.png", "two.png"):
        image(tmp_path / name)
    data = base64.b64encode((tmp_path / "one.png").read_bytes()).decode()
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-key")
    app = create_cli(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json=response_images(data))
        )
    )
    outcome = CliRunner().invoke(
        app,
        [
            "gemini",
            "run",
            "-c",
            str(write_job(parameters={"prompt": "image", "images": ["one.png", "two.png"]})),
        ],
    )
    assert outcome.exit_code == 0, outcome.output
    folder = tmp_path / "output/v1-1"
    assert not list(folder.glob("*.jpg"))
    assert (folder / "robot.json").is_file()


@pytest.mark.req("SP-GEVANNI-57")
def test_cli_warns_on_stderr_without_changing_success_or_generated_bytes(
    tmp_path,
    write_job,
    monkeypatch,
    create_cli,
):
    """A missing media extra prints redacted warnings while the completed command succeeds."""

    key = "synthetic-private-key"
    monkeypatch.setenv("GEMINI_API_KEY", key)
    monkeypatch.setitem(sys.modules, "cv2", None)
    data = base64.b64encode(b"generated").decode()
    app = create_cli(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json=response_images(data, count=2))
        )
    )
    outcome = CliRunner().invoke(app, ["gemini", "run", "-c", str(write_job(slug=key))])
    assert outcome.exit_code == 0, outcome.output
    assert json.loads(outcome.stdout)["status"] == "completed"
    assert "media" in outcome.stderr.lower()
    assert key not in outcome.stdout + outcome.stderr
    folder = tmp_path / "output/v1-1"
    assert [path.read_bytes() for path in sorted(folder.glob("*.png"))] == [b"generated"] * 2
    assert not list(folder.glob("*.jpg"))


@pytest.mark.req("SP-GEVANNI-57")
@pytest.mark.req("SP-GEVANNI-56")
def test_fetch_with_missing_secret_named_input_cannot_leak_decoder_diagnostics(
    tmp_path,
    write_job,
    monkeypatch,
    capfd,
    create_cli,
):
    """A missing source file is a redacted warning and native decoder logs cannot disclose it."""

    key = "synthetic-input-key"
    source = tmp_path / "available.png"
    image(source)
    data = base64.b64encode(source.read_bytes()).decode()
    monkeypatch.setenv("GEMINI_API_KEY", key)
    path = write_job(parameters={"prompt": "image", "images": [f"missing-{key}.png"]})
    app = create_cli(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json=response_images(data))
        )
    )
    outcome = CliRunner().invoke(
        app, ["gemini", "fetch", "--job-id", create_cli.recover("gemini", path, "accepted")]
    )
    assert outcome.exit_code == 0, outcome.output
    assert "Could not write" in outcome.stderr
    assert key not in outcome.stdout + outcome.stderr + capfd.readouterr().err
    folder = tmp_path / "output/v1-1"
    assert not (folder / "robot.json").exists()
    assert not (folder / "robot_v1-1-1_diff.jpg").exists()


@pytest.mark.req("SP-GEVANNI-57")
@pytest.mark.req("SP-GEVANNI-97")
@pytest.mark.parametrize("include_parameters", [False, True])
def test_fetch_without_original_job_warns_and_keeps_saved_generation(
    tmp_path,
    raw_response,
    monkeypatch,
    include_parameters,
    create_cli,
):
    """Missing original parameters skip the job JSON; an explicit empty mapping is retained."""

    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-key")
    path = tmp_path / "fetch.json"
    payload = {
        "app_id": "gemini-nano-banana-2.1",
        "output_dir": "output",
        "slug": "robot",
    }
    if include_parameters:
        payload["parameters"] = {}
    with path.open("w") as file:
        json.dump(payload, file, indent=2)
    app = create_cli(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json=raw_response("image_create"))
        )
    )
    outcome = CliRunner().invoke(
        app, ["gemini", "fetch", "--job-id", create_cli.recover("gemini", path, "image-001")]
    )
    assert outcome.exit_code == 0, outcome.output
    assert json.loads(outcome.stdout)["status"] == "completed"
    folder = tmp_path / "output/v1-1"
    assert (folder / "robot_v1-1-1.png").read_bytes() == b"generated image"
    assert (folder / "robot.json").exists() == include_parameters
    if include_parameters:
        assert "image metadata" in outcome.stderr
        assert json.loads((folder / "robot.json").read_text())["parameters"] == {}
    else:
        assert "original job parameters" in outcome.stderr


@pytest.mark.req("SP-GEVANNI-57")
@pytest.mark.req("SP-GEVANNI-97")
@pytest.mark.parametrize("parameters", [{"images": ["http://["]}, {"nested": {"1": "value"}}])
def test_fetch_preserves_original_parameters_without_revalidating_them(
    tmp_path,
    write_job,
    raw_response,
    monkeypatch,
    parameters,
    create_cli,
):
    """Helpers do not reject retained parameters when fetching an already accepted generation."""

    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-key")
    path = write_job(parameters=parameters)
    app = create_cli(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json=raw_response("image_create"))
        )
    )
    outcome = CliRunner().invoke(
        app, ["gemini", "fetch", "--job-id", create_cli.recover("gemini", path, "image-001")]
    )
    assert outcome.exit_code == 0, outcome.output
    assert "image metadata" in outcome.stderr
    sidecar = tmp_path / "output/v1-1/robot.json"
    assert json.loads(sidecar.read_text())["parameters"] == parameters


@pytest.mark.req("SP-GEVANNI-49")
@pytest.mark.req("SP-GEVANNI-56")
def test_each_generation_has_its_own_utc_submission_and_completion_times():
    """Sequential iterations record their own send and completion instants in UTC."""
    from gevanni.core import GeminiConfig
    from gevanni.server import Session

    observed = []

    def respond(request):
        observed.append(datetime.now(UTC))
        return httpx.Response(200, json=response_images(base64.b64encode(b"image").decode()))

    async def exercise():
        async with Session(
            "gemini",
            config=GeminiConfig(api_key="synthetic"),
            transport=httpx.MockTransport(respond),
        ) as session:
            results = await session.run_all(
                Job(
                    app_id="gemini-nano-banana-2.1",
                    parameters={"prompt": "image"},
                    iterations=2,
                    max_concurrency=1,
                )
            )
        times = [
            tuple(
                datetime.fromisoformat(result.metadata[key])
                for key in ("submitted_at", "completed_at")
            )
            for result in results
        ]
        for (submitted, completed), request_time in zip(times, observed, strict=True):
            assert submitted.utcoffset().total_seconds() == 0
            assert completed.utcoffset().total_seconds() == 0
            assert submitted <= request_time <= completed
        assert times[0][1] <= times[1][0]

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-56")
@pytest.mark.parametrize("submitted", [None, "2026-11-29T01:00:00+00:00"])
def test_fetch_retains_provider_submission_time_and_never_invents_it(submitted):
    """Fetch retains an available send time and otherwise leaves it unknown."""
    from gevanni.core import GeminiConfig
    from gevanni.server import Session

    def respond(request):
        metadata = {"submitted_at": submitted} if submitted else {}
        return httpx.Response(
            200, json=response_images(base64.b64encode(b"image").decode(), **metadata)
        )

    async def exercise():
        async with Session(
            "gemini",
            config=GeminiConfig(api_key="synthetic"),
            transport=httpx.MockTransport(respond),
        ) as session:
            result = await session.fetch("accepted")
        assert result.metadata.get("submitted_at") == submitted
        assert datetime.fromisoformat(result.metadata["completed_at"]).tzinfo is not None

    asyncio.run(exercise())
