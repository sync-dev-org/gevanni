import asyncio
import base64
import hashlib
import io
import json
import struct
import sys
import zlib
from dataclasses import replace
from importlib.metadata import version

import httpx
import pytest
from typer.testing import CliRunner

from gevanni.server import Artifact, Job, Output, Result

Image = pytest.importorskip("PIL.Image")


def image_bytes(format="PNG", **options):
    stream = io.BytesIO()
    Image.new("RGB", (8, 6), (10, 70, 120)).save(stream, format=format, **options)
    return stream.getvalue()


def png_chunks(data):
    offset = 8
    chunks = []
    while offset < len(data):
        length = int.from_bytes(data[offset : offset + 4], "big")
        kind = data[offset + 4 : offset + 8]
        payload = data[offset + 8 : offset + 8 + length]
        crc = int.from_bytes(data[offset + 8 + length : offset + 12 + length], "big")
        assert crc == zlib.crc32(kind + payload)
        chunks.append((kind, payload))
        offset += length + 12
    return chunks


def jpeg_parts(data):
    offset = 2
    segments = []
    while data[offset : offset + 2] != b"\xff\xda":
        length = int.from_bytes(data[offset + 2 : offset + 4], "big")
        segments.append((data[offset + 1], data[offset + 4 : offset + 2 + length]))
        offset += length + 2
    return segments, data[offset:]


def read_record(path):
    with Image.open(path) as loaded:
        loaded.load()
        if loaded.format == "PNG":
            return json.loads(loaded.text["gevanni"])
        comment = loaded.getexif().get_ifd(0x8769)[0x9286]
        assert comment.startswith(b"ASCII\0\0\0")
        assert comment[8:].isascii()
        return json.loads(comment[8:].decode("ascii"))


def generation(tmp_path, format="PNG", **options):
    folder = tmp_path / "output/v3-1"
    folder.mkdir(parents=True)
    path = folder / ("demo.png" if format == "PNG" else "demo.jpg")
    path.write_bytes(image_bytes(format, **options))
    job = Job.from_mapping(
        {
            "app_id": "example-image",
            "parameters": {"prompt": "日本語 secret-token"},
            "iterations": 4,
        },
        base_dir=tmp_path,
    )
    output = Output(output_dir=folder.parent, slug="demo", version=3)
    result = Result(
        "accepted-secret-token",
        "completed",
        (Artifact("image/png" if format == "PNG" else "image/jpeg", file_path=path),),
        take=1,
        metadata={"seed": 37, "usage": {"images": 1}, "credential": "secret-token"},
    )
    return job, output, result, path


@pytest.mark.req("SP-GEVANNI-97")
@pytest.mark.parametrize("format", ["PNG", "JPEG"])
@pytest.mark.parametrize("provider", ["gemini", "vertex-ai", "fal", "topaz", "openai"])
def test_saved_image_contains_runnable_redacted_record_without_changing_compressed_data(
    tmp_path, format, provider
):
    """Images retain safe replay records and identify the generating package, provider and model."""
    from gevanni.helper import embed_result_metadata, write_result_json
    from gevanni.server.schema import load_job

    job, output, result, path = generation(
        tmp_path, format, **({"progressive": True} if format == "JPEG" else {})
    )
    before = path.read_bytes()
    times = {
        "submitted_at": "2026-11-30T01:00:00+00:00",
        "completed_at": "2026-11-30T01:01:00+00:00",
    }
    report = embed_result_metadata(
        job,
        result,
        provider=provider,
        output=output,
        folder=path.parent,
        secrets=["secret-token"],
        **times,
    )
    assert report.paths == (path,) and report.warnings == ()
    assert not list(path.parent.glob("*.json"))
    embedded = read_record(path)
    assert "secret-token" not in json.dumps(embedded)
    assert embedded["schema"] == "gevanni.result" and embedded["schema_version"] == 2
    generator = {
        "name": "gevanni",
        "version": version("gevanni"),
        "provider": provider,
        "model": job.app_id,
    }
    assert embedded["generator"] == generator
    assert embedded["version"] == 3 and embedded["iterations"] == 1
    assert embedded["parameters"] == {"prompt": "日本語 [REDACTED]", "seed": 37}
    assert embedded["results"][0]["submitted_at"] == times["submitted_at"]
    assert embedded["results"][0]["completed_at"] == times["completed_at"]
    sidecar = write_result_json(
        job, result, output=output, folder=path.parent, secrets=["secret-token"], **times
    ).paths[0]
    sidecar_record = json.loads(sidecar.read_text())
    assert "generator" not in sidecar_record
    assert embedded == {
        **sidecar_record,
        "schema": "gevanni.result",
        "schema_version": 2,
        "generator": generator,
    }
    assert load_job(sidecar).parameters == embedded["parameters"]
    replay = path.parent / "replay.json"
    replay.write_text(
        json.dumps(
            {
                key: value
                for key, value in embedded.items()
                if key not in {"schema", "schema_version", "generator"}
            }
        )
    )
    assert load_job(replay).parameters == embedded["parameters"]
    after = path.read_bytes()
    if format == "PNG":
        assert [c for c in png_chunks(before) if c[0] == b"IDAT"] == [
            c for c in png_chunks(after) if c[0] == b"IDAT"
        ]
        assert any(kind == b"iTXt" and b"\xe6\x97\xa5" in data for kind, data in png_chunks(after))
    else:
        assert jpeg_parts(before)[1] == jpeg_parts(after)[1]
    assert result.status == "completed" and result.metadata["credential"] == "secret-token"


@pytest.mark.req("SP-GEVANNI-97")
def test_jpeg_retains_existing_exif_icc_orientation_and_scan(tmp_path):
    """Adding UserComment retains existing camera tags, nested tags and ICC bytes."""
    from gevanni.helper import embed_result_metadata

    exif = Image.Exif()
    exif[0x0112] = 6
    exif[0x010F] = "Camera maker"
    exif[0x8769] = {
        0x9003: "2026:11:30 10:00:00",
        0x927C: b"opaque maker data",
        0xA005: {1: "R98", 2: b"0100"},
    }
    exif[0x8825] = {1: "N", 2: (35.0, 0.0, 0.0)}
    job, output, result, path = generation(
        tmp_path, "JPEG", exif=exif, icc_profile=b"synthetic ICC profile"
    )
    before = path.read_bytes()
    for _ in range(2):
        report = embed_result_metadata(
            job, result, provider="example", output=output, folder=path.parent
        )
        assert report.warnings == ()
        with Image.open(path) as loaded:
            retained = loaded.getexif()
            assert retained[0x0112] == 6 and retained[0x010F] == "Camera maker"
            assert retained.get_ifd(0x8769)[0x9003] == "2026:11:30 10:00:00"
            assert retained.get_ifd(0x8769)[0x927C] == b"opaque maker data"
            assert retained.get_ifd(0xA005) == {1: "R98", 2: b"0100"}
            assert retained.get_ifd(0x8825)[1] == "N"
            assert loaded.info["icc_profile"] == b"synthetic ICC profile"
        segments, scan = jpeg_parts(path.read_bytes())
        assert scan == jpeg_parts(before)[1]
        assert [(m, p) for m, p in segments if m != 0xE1] == [
            (m, p) for m, p in jpeg_parts(before)[0] if m != 0xE1
        ]
        assert (
            len([p for marker, p in segments if marker == 0xE1 and p.startswith(b"Exif\0\0")]) == 1
        )
        assert read_record(path)["results"][0]["seed"] == 37


@pytest.mark.req("SP-GEVANNI-97")
def test_png_replaces_previous_gevanni_text_and_retains_other_chunks(tmp_path):
    """Updating the record replaces its keyword without dropping unrelated PNG metadata."""
    from PIL.PngImagePlugin import PngInfo

    from gevanni.helper import embed_result_metadata

    info = PngInfo()
    info.add_text("Author", "Camera")
    info.add_text("gevanni", "old record")
    info.add_itxt("gevanni", "old duplicate")
    job, output, result, path = generation(tmp_path, pnginfo=info)
    original = [c for c in png_chunks(path.read_bytes()) if c[1].split(b"\0", 1)[0] != b"gevanni"]
    for _ in range(2):
        assert (
            embed_result_metadata(
                job, result, provider="example", output=output, folder=path.parent
            ).warnings
            == ()
        )
    chunks = png_chunks(path.read_bytes())
    assert len([c for c in chunks if c[0] == b"iTXt" and c[1].startswith(b"gevanni\0")]) == 1
    assert [c for c in chunks if c[1].split(b"\0", 1)[0] != b"gevanni"] == original
    with Image.open(path) as loaded:
        assert loaded.text["Author"] == "Camera"


@pytest.mark.req("SP-GEVANNI-97")
@pytest.mark.req("SP-GEVANNI-57")
def test_jpeg_with_thumbnail_directory_warns_without_losing_existing_tags(tmp_path):
    """A JPEG with IFD1 keeps all its original bytes when Pillow cannot preserve that directory."""
    from PIL import ExifTags

    from gevanni.helper import embed_result_metadata

    # Minimal TIFF: IFD0 orientation at offset 8, IFD1 description at 26,
    # and its six-byte ASCII value at 44. Image.save only creates the fixture.
    exif = (
        b"Exif\0\0MM\0*"
        + struct.pack(">I", 8)
        + struct.pack(">H", 1)
        + struct.pack(">HHI", 274, 3, 1)
        + struct.pack(">H", 6)
        + b"\0\0"
        + struct.pack(">I", 26)
        + struct.pack(">H", 1)
        + struct.pack(">HHII", 270, 2, 6, 44)
        + b"\0\0\0\0Thumb\0"
    )
    job, output, result, path = generation(tmp_path, "JPEG", exif=exif)
    before = path.read_bytes()
    with Image.open(path) as loaded:
        assert loaded.getexif().get_ifd(ExifTags.IFD.IFD1) == {270: "Thumb"}
    report = embed_result_metadata(
        job, result, provider="example", output=output, folder=path.parent
    )
    assert report.paths == () and len(report.warnings) == 1
    assert "IFD1" in report.warnings[0].message
    assert path.read_bytes() == before and result.status == "completed"


@pytest.mark.req("SP-GEVANNI-97")
@pytest.mark.req("SP-GEVANNI-57")
@pytest.mark.parametrize("large_field", ["job", "existing_exif"])
def test_jpeg_overflow_warns_without_touching_the_saved_image(tmp_path, large_field):
    """An Exif record beyond APP1 capacity leaves the original generation file intact."""
    from gevanni.helper import embed_result_metadata

    exif = Image.Exif()
    if large_field == "existing_exif":
        exif[0x010E] = "d" * 61000
    job, output, result, path = generation(tmp_path, "JPEG", exif=exif)
    prompt = "あ" * 12000 if large_field == "job" else "x" * 5000
    job = job.model_copy(update={"parameters": {"prompt": prompt}})
    before = path.read_bytes()
    report = embed_result_metadata(
        job, result, provider="example", output=output, folder=path.parent
    )
    assert report.paths == () and len(report.warnings) == 1
    assert report.warnings[0].file_path == path
    assert "65533" in report.warnings[0].message
    assert path.read_bytes() == before and result.status == "completed"


@pytest.mark.req("SP-GEVANNI-57")
@pytest.mark.parametrize("problem", ["invalid", "missing_media", "write", "parameters", "non_json"])
def test_embedding_failures_warn_and_preserve_original_bytes(tmp_path, monkeypatch, problem):
    """Unavailable media, invalid input or a failed write cannot change generation success."""
    import gevanni.helper as helpers
    from gevanni.helper import embed_result_metadata
    from gevanni.server.schema import OutputJob

    job, output, result, path = generation(tmp_path)
    if problem == "invalid":
        path.write_bytes(b"invalid PNG")
    elif problem == "missing_media":
        monkeypatch.setitem(sys.modules, "PIL", None)
    elif problem == "write":

        def fail(*args):
            raise OSError("secret-token")

        monkeypatch.setattr(helpers.os, "replace", fail)
    elif problem == "parameters":
        job = OutputJob.from_mapping(
            {"app_id": "example-image", "output_dir": str(output.output_dir), "slug": "demo"},
            base_dir=tmp_path,
        )
    else:
        result = replace(result, metadata={"seed": float("inf")})
    before = path.read_bytes()
    report = embed_result_metadata(
        job, result, provider="example", output=output, folder=path.parent
    )
    assert report.paths == () and len(report.warnings) == 1
    assert report.warnings[0].file_path == path
    assert "secret-token" not in report.warnings[0].message
    if problem == "missing_media":
        assert "gevanni[media]" in report.warnings[0].message
    assert path.read_bytes() == before and result.status == "completed"
    assert list(path.parent.iterdir()) == [path]


@pytest.mark.req("SP-GEVANNI-58")
@pytest.mark.req("SP-GEVANNI-97")
@pytest.mark.parametrize("format", ["PNG", "JPEG"])
def test_aggregate_helpers_embed_only_current_result_and_handle_blocked_json(tmp_path, format):
    """Each image keeps its own result while JSON appends history and can fail independently."""
    from gevanni.helper import write_result_helpers

    job, output, result, path = generation(tmp_path, format)
    first = write_result_helpers(
        job,
        replace(result, request_id="previous"),
        provider="fal",
        output=output,
        folder=path.parent,
    )
    assert not first.warnings
    first_image = path.with_stem("previous")
    path.rename(first_image)
    path.write_bytes(image_bytes(format))
    sidecar = path.parent / "demo.json"
    report = write_result_helpers(job, result, provider="fal", output=output, folder=path.parent)
    assert not report.warnings
    embedded = read_record(path)
    generator = {
        "name": "gevanni",
        "version": version("gevanni"),
        "provider": "fal",
        "model": job.app_id,
    }
    sidecar_record = json.loads(sidecar.read_text())
    assert "generator" not in sidecar_record
    assert embedded == {
        **sidecar_record,
        "results": sidecar_record["results"][-1:],
        "schema": "gevanni.result",
        "schema_version": 2,
        "generator": generator,
    }
    assert len(sidecar_record["results"]) == 2
    assert [entry["request_id"] for entry in embedded["results"]] == [result.request_id]
    assert [entry["request_id"] for entry in read_record(first_image)["results"]] == ["previous"]
    sidecar.unlink()
    sidecar.mkdir()
    path.write_bytes(image_bytes(format))
    report = write_result_helpers(job, result, provider="fal", output=output, folder=path.parent)
    assert report.paths == (path,)
    assert any(w.file_path == sidecar for w in report.warnings)
    assert read_record(path)["results"][0]["request_id"] == result.request_id
    assert read_record(path)["generator"] == generator


@pytest.mark.req("SP-GEVANNI-58")
@pytest.mark.req("SP-GEVANNI-97")
@pytest.mark.req("SP-GEVANNI-56")
@pytest.mark.parametrize("format", ["PNG", "JPEG"])
@pytest.mark.parametrize("aggregate", [False, True])
def test_image_record_preserves_written_paths_and_local_input_hashes(tmp_path, format, aggregate):
    """Individual and aggregate helpers embed written paths and hashes of the actual input bytes."""
    from gevanni.helper import embed_result_metadata, write_result_helpers
    from gevanni.server.schema import StoredJob

    _, _, result, path = generation(tmp_path, format)
    source = tmp_path / "source.png"
    source.write_bytes(image_bytes())
    job = StoredJob.from_mapping(
        {
            "app_id": "example-image",
            "parameters": {"images": ["./source.png"]},
            "output_dir": "./output/",
            "slug": "demo",
        },
        base_dir=tmp_path,
    )
    helper = write_result_helpers if aggregate else embed_result_metadata
    report = helper(job, result, provider="fal", output=job, folder=path.parent)
    assert not report.warnings
    embedded = read_record(path)
    assert embedded["parameters"]["images"] == ["./source.png"]
    assert embedded["output_dir"] == "./output/"
    assert embedded["input_files"] == [
        {"path": "./source.png", "sha256": hashlib.sha256(source.read_bytes()).hexdigest()}
    ]
    assert len(embedded["results"]) == 1
    if aggregate:
        record = json.loads((path.parent / "demo.json").read_text())
        assert record["input_files"] == embedded["input_files"]
        assert record["parameters"] == embedded["parameters"]
        assert record["output_dir"] == embedded["output_dir"]


@pytest.mark.req("SP-GEVANNI-57")
@pytest.mark.req("SP-GEVANNI-97")
@pytest.mark.req("SP-GEVANNI-56")
@pytest.mark.parametrize("format", ["PNG", "JPEG"])
def test_colon_in_local_input_name_is_hashed_like_provider_input(tmp_path, format):
    """Gemini local filenames containing a colon retain their path and hash in both records."""
    from gevanni.core.providers.gemini import GeminiProvider
    from gevanni.helper import write_result_helpers

    _, output, result, path = generation(tmp_path, format)
    source = tmp_path / "source:1.png"
    source.write_bytes(image_bytes())
    job = Job.from_mapping(
        {
            "app_id": "gemini-nano-banana-2.1",
            "parameters": {"prompt": "Bird", "images": [source.name]},
        },
        base_dir=tmp_path,
    )
    assert GeminiProvider.local_inputs(GeminiProvider.validate(job)) == (source,)
    report = write_result_helpers(job, result, provider="gemini", output=output, folder=path.parent)
    assert not report.warnings
    sidecar = path.parent / "demo.json"
    for record in (json.loads(sidecar.read_text()), read_record(path)):
        assert record["parameters"]["images"] == [source.name]
        assert record["input_files"] == [
            {"path": source.name, "sha256": hashlib.sha256(source.read_bytes()).hexdigest()}
        ]
    before_json, before_image = sidecar.read_bytes(), path.read_bytes()
    source.unlink()
    report = write_result_helpers(job, result, provider="gemini", output=output, folder=path.parent)
    assert any(warning.file_path == sidecar for warning in report.warnings)
    assert any(warning.file_path == path for warning in report.warnings)
    assert sidecar.read_bytes() == before_json and path.read_bytes() == before_image


@pytest.mark.req("SP-GEVANNI-57")
@pytest.mark.req("SP-GEVANNI-97")
@pytest.mark.parametrize("aggregate", [False, True])
def test_missing_input_warns_without_embedding_or_writing_record(tmp_path, aggregate):
    """Unreadable input skips both record forms and keeps the generated image intact."""
    from gevanni.helper import embed_result_metadata, write_result_helpers

    job, output, result, path = generation(tmp_path)
    job = job.model_copy(update={"parameters": {"file": "missing.bin"}})
    before = path.read_bytes()
    helper = write_result_helpers if aggregate else embed_result_metadata
    report = helper(job, result, provider="fal", output=output, folder=path.parent)
    assert len(report.warnings) == (2 if aggregate else 1)
    assert not report.paths and path.read_bytes() == before
    assert not list(path.parent.glob("*.json"))
    assert result.status == "completed"


@pytest.mark.req("SP-GEVANNI-58")
@pytest.mark.req("SP-GEVANNI-97")
@pytest.mark.parametrize("operation", ["run", "run_all", "run_matrix", "fetch"])
def test_library_saves_original_images_without_embedding(tmp_path, operation):
    """Library generation and retrieval leave metadata insertion to the caller."""
    from test_iterations import example_session

    original = image_bytes()
    payload = {
        "id": "accepted",
        "state": "ready",
        "images": [{"data": base64.b64encode(original).decode()}],
    }

    async def exercise():
        async with example_session(lambda request: httpx.Response(200, json=payload)) as session:
            job = Job(app_id="example-image", parameters={"prompt": "image"})
            output = Output(output_dir=tmp_path / "output", slug="demo")
            if operation == "fetch":
                await session.fetch("accepted", output=output)
            elif operation == "run_matrix":
                job = Job.from_mapping(
                    {
                        "app_id": "example-image",
                        "parameters": {"prompt": "image"},
                        "matrix_axes": {
                            "mode": "cartesian",
                            "axes": [{"field": "prompt", "values": ["A", "B"]}],
                        },
                    },
                    base_dir=tmp_path,
                )
                await session.run_matrix(job, output=output)
            else:
                await getattr(session, operation)(job, output=output)

    asyncio.run(exercise())
    files = list(tmp_path.rglob("*.png"))
    assert files and all(path.read_bytes() == original for path in files)


@pytest.mark.req("SP-GEVANNI-65")
@pytest.mark.req("SP-GEVANNI-71")
@pytest.mark.req("SP-GEVANNI-56")
@pytest.mark.req("SP-GEVANNI-97")
@pytest.mark.parametrize("matrix", [False, True])
def test_rest_result_records_use_written_paths_relative_to_service_root(
    tmp_path, monkeypatch, matrix
):
    """REST keeps root-relative input and output paths and hashes inputs in JSON and images."""
    from test_server_jobs import job, service, submit, until

    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")
    source = tmp_path / "source.png"
    source.write_bytes(image_bytes())
    payload = {
        "id": "accepted",
        "state": "ready",
        "images": [{"data": base64.b64encode(image_bytes()).decode()}],
    }

    async def exercise():
        async with service(tmp_path, lambda request: httpx.Response(200, json=payload)) as (
            client,
            _,
        ):
            options = (
                {
                    "matrix_axes": {
                        "mode": "cartesian",
                        "axes": [{"field": "prompt", "values": ["A"]}],
                    }
                }
                if matrix
                else {}
            )
            url = await submit(
                client,
                job(
                    parameters={"prompt": "image", "images": ["./source.png"]},
                    output_dir="./output/",
                    **options,
                ),
            )
            body = await until(client, url, lambda body: body["status"] == "completed")
            assert not body["generations"][0]["helper_warnings"]
            path = next((tmp_path / "output").rglob("*.png"))
            embedded = read_record(path)
            record = json.loads((path.parent / "bird.json").read_text())
            for entry in (record, embedded):
                assert entry["parameters"]["images"] == ["./source.png"]
                assert entry["output_dir"] == ("output/c1-v1-1" if matrix else "./output/")
                assert entry["input_files"] == [
                    {
                        "path": "./source.png",
                        "sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
                    }
                ]
                assert len(entry["results"]) == 1

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-58")
@pytest.mark.req("SP-GEVANNI-57")
@pytest.mark.req("SP-GEVANNI-97")
@pytest.mark.parametrize("operation", ["run", "fetch", "matrix"])
@pytest.mark.parametrize("problem", [None, "invalid", "missing_media"])
def test_cli_embeds_saved_outputs_and_reports_embedding_warnings(
    tmp_path,
    write_job,
    monkeypatch,
    operation,
    problem,
    create_cli,
):
    """CLI run and fetch add the record after saving and keep success on embedding failure."""
    from test_result_helpers import response_images

    original = b"invalid image" if problem == "invalid" else image_bytes()
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-key")
    if problem == "missing_media":
        monkeypatch.setitem(sys.modules, "PIL", None)
    app = create_cli(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200, json=response_images(base64.b64encode(original).decode())
            )
        )
    )
    options = (
        {"matrix_axes": {"mode": "cartesian", "axes": [{"field": "prompt", "values": ["A", "B"]}]}}
        if operation == "matrix"
        else {}
    )
    config = write_job(**options)
    args = ["gemini", "run" if operation == "matrix" else operation, "-c", str(config)]
    if operation == "fetch":
        args = ["gemini", "fetch", "--job-id", create_cli.recover("gemini", config, "accepted")]
    outcome = CliRunner().invoke(app, args)
    assert outcome.exit_code == 0, outcome.output
    assert json.loads(outcome.stdout)["status"] == "completed"
    path = next((tmp_path / "output").rglob("*.png"))
    if problem:
        assert path.read_bytes() == original and "metadata" in outcome.stderr
    else:
        for path in (tmp_path / "output").rglob("*.png"):
            embedded = read_record(path)
            assert embedded["schema"] == "gevanni.result" and (
                outcome.stderr == ""
                if operation == "fetch"
                else outcome.stderr.startswith("Job accepted: ")
            )
            assert embedded["generator"] == {
                "name": "gevanni",
                "version": version("gevanni"),
                "provider": "gemini",
                "model": "gemini-nano-banana-2.1",
            }
        for sidecar in (tmp_path / "output").rglob("*.json"):
            assert "generator" not in json.loads(sidecar.read_text())


@pytest.mark.req("SP-GEVANNI-71")
@pytest.mark.req("SP-GEVANNI-57")
@pytest.mark.req("SP-GEVANNI-97")
@pytest.mark.req("SP-GEVANNI-104")
@pytest.mark.parametrize("problem", [None, "invalid", "missing_media"])
def test_rest_service_embeds_and_exposes_warnings_separately(tmp_path, monkeypatch, problem):
    """REST saved images carry the record while embedding warnings preserve completed status."""
    from test_server_jobs import service, submit, until

    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")
    original = b"invalid image" if problem == "invalid" else image_bytes()
    if problem == "missing_media":
        monkeypatch.setitem(sys.modules, "PIL", None)
    payload = {
        "id": "accepted",
        "state": "ready",
        "images": [{"data": base64.b64encode(original).decode()}],
    }

    async def exercise():
        async with service(tmp_path, lambda request: httpx.Response(200, json=payload)) as (
            client,
            _,
        ):
            url = await submit(client)
            body = await until(client, url, lambda body: body["status"] == "completed")
            generation = body["generations"][0]
            assert generation["result"]["status"] == "completed" and generation["error"] is None
            warnings = generation["helper_warnings"]
            path = next((tmp_path / "output").rglob("*.png"))
            artifact = generation["result"]["artifacts"][0]
            assert artifact["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
            assert artifact["size_bytes"] == path.stat().st_size
            if problem:
                assert path.read_bytes() == original
                assert any("metadata" in w["message"] for w in warnings)
            else:
                embedded = read_record(path)
                assert not warnings and embedded["schema_version"] == 2
                assert embedded["generator"] == {
                    "name": "gevanni",
                    "version": version("gevanni"),
                    "provider": "example",
                    "model": "example-image",
                }
                for sidecar in (tmp_path / "output").rglob("*.json"):
                    assert "generator" not in json.loads(sidecar.read_text())

    asyncio.run(exercise())
