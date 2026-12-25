"""Helpers consume one generation and read-only media independently of server storage."""

import base64
import hashlib
import io
import json
import os
import subprocess
import sys
from importlib.metadata import version
from types import SimpleNamespace

import pytest

from gevanni.core import InputFile, InteractionReference, Job, Result


@pytest.fixture
def helper_topaz_provider(monkeypatch, renamed_topaz_provider):
    """Make the helper resolve the test provider from the record's identifiers."""
    from gevanni import helper

    catalog = SimpleNamespace(all=lambda: (renamed_topaz_provider,))
    monkeypatch.setattr(helper, "default_registry", lambda: catalog)
    return renamed_topaz_provider


def image_bytes(format="PNG", color=(10, 70, 120)):
    image = pytest.importorskip("PIL.Image")
    stream = io.BytesIO()
    image.new("RGB", (8, 6), color).save(stream, format=format)
    return stream.getvalue()


def record(tmp_path):
    from gevanni.helper import build_result_record

    job = Job.from_mapping(
        {"app_id": "example-image", "parameters": {"prompt": "日本語 secret-token"}},
        base_dir=tmp_path,
    )
    return build_result_record(
        job,
        Result("accepted-secret-token", "completed", metadata={"seed": 37, "usage": 1}),
        provider="example",
        submitted_at="2026-12-01T12:00:00+00:00",
        completed_at="2026-12-01T12:01:00+00:00",
    )


@pytest.mark.req("SP-GEVANNI-97")
@pytest.mark.req("SP-GEVANNI-56")
@pytest.mark.req("SP-GEVANNI-106")
def test_record_retains_task_inputs_and_accepts_recorded_hashes_without_reading_paths(tmp_path):
    """One task retains written inputs, seed, reference and times without output settings."""
    from gevanni.helper import build_result_record, write_result_json

    descriptor = {
        "digest": "sha256:" + "a" * 64,
        "filename": "original.png",
        "mime_type": "image/png",
    }
    inputs = [
        {"path": "inputs/original.png", "sha256": "b" * 64},
        {"input": descriptor, "sha256": "a" * 64},
    ]
    job = Job.from_mapping(
        {
            "app_id": "example-image",
            "parameters": {"images": ["inputs/original.png", descriptor], "prompt": "secret-token"},
        },
        base_dir=tmp_path / "unavailable-inputs",
    )
    result = Result(
        "accepted",
        "completed",
        metadata={"seed": 19, "token": "secret-token"},
        reference=InteractionReference(
            "accepted", model="example-image", status_url="https://provider.test/secret-token"
        ),
    )
    payload = build_result_record(
        job,
        result,
        provider="example",
        input_files=inputs,
        submitted_at="sent",
        completed_at="done",
    )
    assert payload["app_id"] == job.app_id
    assert payload["parameters"] == {**job.parameters, "seed": 19}
    assert payload["input_files"] == inputs
    assert payload["results"] == [
        {
            "request_id": "accepted",
            "status": "completed",
            "reference": {
                "request_id": "accepted",
                "model": "example-image",
                "status_url": "https://provider.test/secret-token",
                "cancel_url": None,
                "can_fetch": True,
                "can_cancel": True,
                "external_destination": None,
                "deployment_id": None,
            },
            "seed": 19,
            "submitted_at": "sent",
            "completed_at": "done",
            "metadata": {"seed": 19, "token": "secret-token"},
        }
    ]
    assert payload["generator"] == {
        "name": "gevanni",
        "version": version("gevanni"),
        "provider": "example",
        "model": "example-image",
    }
    assert {"output_dir", "slug", "version", "iterations", "max_concurrency"}.isdisjoint(payload)
    target = tmp_path / "chosen-name.json"
    report = write_result_json(payload, path=target)
    assert report.paths == (target,) and (not report.warnings)
    assert json.loads(target.read_text(encoding="utf-8")) == payload
    payload["input_files"][1]["input"]["filename"] = "edited"
    assert descriptor["filename"] == "original.png"
    assert result.metadata["token"] == "secret-token" and "seed" not in job.parameters


@pytest.mark.req("SP-GEVANNI-56")
@pytest.mark.req("SP-GEVANNI-200")
def test_write_result_json_uses_the_model_named_in_the_record(tmp_path, helper_topaz_provider):
    """JSON omits the model's signed URL without changing the supplied record."""
    from gevanni.helper import write_result_json

    signed = "https://input.test/?signature=sample"
    supplied = {
        "app_id": "topaz/proteus/express",
        "generator": {"provider": helper_topaz_provider.name},
        "parameters": {"source_external": {"provider": "s3", "presigned_url": signed}},
    }
    target = tmp_path / "record.json"
    report = write_result_json(supplied, path=target)
    assert report.paths == (target,) and not report.warnings
    assert json.loads(target.read_text(encoding="utf-8")) == {
        **supplied,
        "parameters": {"source_external": {"provider": "s3"}},
    }
    assert supplied["parameters"]["source_external"]["presigned_url"] == signed


@pytest.mark.req("SP-GEVANNI-56")
@pytest.mark.req("SP-GEVANNI-200")
@pytest.mark.req("SP-GEVANNI-97")
@pytest.mark.parametrize("output", ["JSON", "PNG", "JPEG"])
@pytest.mark.parametrize("case", ["missing_generator", "validated", "shared_url", "shared_role"])
def test_supplied_record_uses_the_model_named_in_the_record(
    tmp_path, helper_topaz_provider, output, case
):
    """The model controls each copy, including records with shared parameter values."""
    from copy import deepcopy

    from gevanni.helper import build_result_record, embed_result_metadata, write_result_json

    provider = helper_topaz_provider
    app_id = "topaz/proteus/express"
    signed = {"provider": "s3", "presigned_url": "https://input.test/?signature=sample"}
    role = {"role_arn": "arn:example", "external_id": "a", "duration": 60}
    destination = {
        "provider": "s3",
        "bucket_name": "outputs",
        "key": "out.mp4",
        "aws_credentials": role,
    }
    parameters = {
        "source_external": signed,
        "destination_external": destination,
        "source_container": "mp4",
        "output_width": 64,
        "output_height": 48,
    }
    if case == "validated":
        validated = provider.validate(Job(app_id=app_id, parameters=parameters))
        parameters["source_external"] = validated.source_external
    elif case == "shared_url":
        parameters["destination_external"] = signed
    elif case == "shared_role":
        parameters["source_external"] = {**destination, "key": "in.mp4"}

    def expected(credentials):
        external = {**destination, "aws_credentials": credentials}
        return {
            **parameters,
            "source_external": (
                {**external, "key": "in.mp4"} if case == "shared_role" else {"provider": "s3"}
            ),
            "destination_external": {"provider": "s3"} if case == "shared_url" else external,
        }

    original = deepcopy(parameters)
    record = build_result_record(
        Job(app_id=app_id, parameters=parameters),
        Result("accepted", "completed"),
        provider=provider.name,
        input_files=[],
    )
    assert record["parameters"] == expected(role)
    assert parameters == original
    if case == "missing_generator":
        del record["generator"]

    def write(values):
        supplied = {**record, "parameters": values}
        before = deepcopy(supplied)
        if output == "JSON":
            target = tmp_path / "record.json"
            report = write_result_json(supplied, path=target)
            assert report.paths == (target,) and not report.warnings
            saved = json.loads(target.read_text(encoding="utf-8"))
        else:
            from test_image_metadata import read_record

            embedded = embed_result_metadata(image_bytes(output), supplied)
            assert not embedded.warnings
            saved = read_record(embedded.data)
        assert supplied == before
        assert saved["results"] == record["results"]
        return saved["parameters"]

    saved = write(parameters)
    assert saved == expected(role if output == "JSON" else {"duration": 60})
    if case.startswith("shared"):
        separate = {**parameters, "source_external": deepcopy(parameters["source_external"])}
        assert saved == write(separate)


@pytest.mark.req("SP-GEVANNI-56")
@pytest.mark.req("SP-GEVANNI-200")
def test_result_record_retains_unmarked_copies_of_a_mapping(helper_topaz_provider):
    """An omission affects only the declared location, leaving the supplied mapping intact."""
    from collections import UserDict

    from gevanni.helper import build_result_record

    source = UserDict(provider="s3", presigned_url="https://input.test/?signature=sample")
    job = Job(
        app_id="topaz/proteus/express", parameters={"source_external": source, "other": source}
    )
    record = build_result_record(
        job,
        Result("accepted", "completed"),
        provider=helper_topaz_provider.name,
        input_files=[],
    )
    assert record["parameters"] == {"source_external": {"provider": "s3"}, "other": dict(source)}
    assert "presigned_url" in source
    record["parameters"]["other"]["provider"] = "edited"
    assert source["provider"] == "s3"


@pytest.mark.req("SP-GEVANNI-106")
@pytest.mark.req("SP-GEVANNI-56")
def test_record_uses_permanent_identifiers_for_local_and_borrowed_inputs(tmp_path):
    """A record identifies both local and borrowed files by digest, original name and MIME."""
    from gevanni.helper import build_result_record

    source = tmp_path / "source.png"
    source.write_bytes(b"source")
    borrowed = tmp_path / "internal-borrow"
    borrowed.write_bytes(b"stored")
    stored_digest = hashlib.sha256(b"stored").hexdigest()
    descriptor = {
        "digest": "sha256:" + stored_digest,
        "filename": "written.png",
        "mime_type": "image/png",
    }
    job = Job.from_mapping(
        {"app_id": "example", "parameters": {"images": ["./source.png", descriptor]}},
        base_dir=tmp_path,
    )

    def resolve_input(value):
        assert value == descriptor
        return InputFile(borrowed, value["filename"], value["mime_type"])

    payload = build_result_record(
        job, Result("id", "completed"), provider="example", input_resolver=resolve_input
    )
    local_digest = hashlib.sha256(b"source").hexdigest()
    local_descriptor = {
        "digest": f"sha256:{local_digest}",
        "filename": "source.png",
        "mime_type": "image/png",
    }
    assert payload["parameters"]["images"] == [local_descriptor, descriptor]
    assert payload["input_files"] == [
        {"input": local_descriptor, "sha256": local_digest},
        {"input": descriptor, "sha256": stored_digest},
    ]
    assert str(borrowed) not in json.dumps(payload)


@pytest.mark.req("SP-GEVANNI-187")
def test_record_identifies_symlink_inputs_using_the_written_paths(symlink_input_job):
    """Result records keep the input name, MIME and digest selected by the written paths."""
    from gevanni.core import Session
    from gevanni.helper import build_result_record

    job_file, expected = symlink_input_job
    job = Job.from_json(job_file)
    digest = hashlib.sha256(expected.read_bytes()).hexdigest()
    descriptor = {"digest": f"sha256:{digest}", "filename": expected.name, "mime_type": "image/png"}
    result = Result("id", "completed")

    record = build_result_record(job, result, provider="gemini")
    assert record["parameters"]["images"] == [descriptor]
    assert record["input_files"] == [{"input": descriptor, "sha256": digest}]
    Session("gemini").validate(job)
    assert build_result_record(job, result, provider="gemini") == record


@pytest.mark.req("SP-GEVANNI-210")
def test_record_identifies_the_file_selected_by_the_written_path(local_path_case):
    """The record uses the selected file's digest or identifies the field of an unknown home."""
    from gevanni.core import JobValidationError, Session
    from gevanni.helper import build_result_record

    reference, expected, directory = local_path_case()
    job = Job.from_mapping(
        {
            "app_id": "gemini-nano-banana-2.1",
            "parameters": {"prompt": "Bird", "images": [reference]},
        },
        base_dir=directory,
    )

    if expected is None:
        with pytest.raises(JobValidationError) as caught:
            build_result_record(job, Result("id", "completed"), provider="gemini")
        (issue,) = caught.value.issues
        assert issue.location == ("images", 0)
        assert "images[0]" in issue.message
        return

    digest = hashlib.sha256(expected.read_bytes()).hexdigest()
    descriptor = {"digest": f"sha256:{digest}", "filename": expected.name, "mime_type": "image/png"}
    result = Result("id", "completed")
    record = build_result_record(job, result, provider="gemini")
    assert record["parameters"]["images"] == [descriptor]
    assert record["input_files"] == [{"input": descriptor, "sha256": digest}]
    Session("gemini").validate(job)
    assert build_result_record(job, result, provider="gemini") == record


@pytest.mark.req("SP-GEVANNI-97")
@pytest.mark.parametrize("format", ["PNG", "JPEG"])
def test_embedding_bytes_keeps_compressed_data_and_only_one_task(tmp_path, format):
    """Embedding needs no image path or sidecar and retains PNG IDAT / JPEG scan bytes."""
    from test_image_metadata import jpeg_parts, png_chunks

    from gevanni.helper import embed_result_metadata

    original = image_bytes(format)
    payload = record(tmp_path)
    payload["results"][0]["metadata"]["later_secret"] = "new-secret"
    report = embed_result_metadata(original, payload)
    assert not report.warnings and report.data != original
    with pytest.importorskip("PIL.Image").open(io.BytesIO(report.data)) as image:
        image.load()
        embedded = json.loads(
            image.text["gevanni"] if format == "PNG" else image.getexif().get_ifd(34665)[37510][8:]
        )
    assert embedded["schema"] == "gevanni.result" and embedded["schema_version"] == 4
    assert embedded["parameters"]["seed"] == 37
    assert len(embedded["results"]) == 1
    assert embedded["generator"]["provider"] == "example"
    assert {"output_dir", "slug", "version"}.isdisjoint(embedded)
    assert embedded["results"][0]["metadata"]["later_secret"] == "new-secret"
    assert payload["results"][0]["metadata"]["later_secret"] == "new-secret"
    if format == "PNG":
        assert [c for c in png_chunks(original) if c[0] == b"IDAT"] == [
            c for c in png_chunks(report.data) if c[0] == b"IDAT"
        ]
    else:
        assert jpeg_parts(original)[1] == jpeg_parts(report.data)[1]


@pytest.mark.req("SP-GEVANNI-97")
@pytest.mark.req("SP-GEVANNI-57")
@pytest.mark.parametrize("problem", ["unsupported", "capacity", "missing_media", "non_json"])
def test_failed_embedding_returns_original_bytes_and_a_safe_warning(tmp_path, monkeypatch, problem):
    """Format, capacity, media and serialization failures return the original bytes and warning."""
    from gevanni.helper import embed_result_metadata

    payload = record(tmp_path)
    original = image_bytes("JPEG")
    if problem == "unsupported":
        original = b"unrecognized-format-secret-token"
    elif problem == "capacity":
        payload["parameters"]["prompt"] = "a" * 70000
    elif problem == "missing_media":
        monkeypatch.setitem(sys.modules, "PIL", None)
    else:
        payload["results"][0]["metadata"]["bad"] = float("inf")
    report = embed_result_metadata(original, payload)
    assert report.data == original and len(report.warnings) == 1
    assert "secret-token" not in report.warnings[0].message
    if problem == "capacity":
        assert "65533" in report.warnings[0].message


@pytest.mark.req("SP-GEVANNI-54")
@pytest.mark.req("SP-GEVANNI-55")
@pytest.mark.req("SP-GEVANNI-58")
def test_previews_use_unrelated_read_only_paths_and_chosen_destinations(tmp_path):
    """Contact sheets, thumbnails and comparisons read borrowed hard links without changing them."""
    from gevanni.helper import write_comparison, write_contact_sheet, write_thumbnail

    image = pytest.importorskip("PIL.Image")
    sources = []
    for index, color in enumerate(((255, 0, 0), (0, 255, 0))):
        original = tmp_path / f"original-{index}.png"
        original.write_bytes(image_bytes(color=color))
        folder = tmp_path / f"borrowed-{index}"
        folder.mkdir()
        borrowed = folder / "read-only.png"
        os.link(original, borrowed)
        borrowed.chmod(292)
        sources.append(borrowed)
    before = [source.read_bytes() for source in sources]
    targets = tmp_path / "previews"
    targets.mkdir()
    sheet, thumbnail, comparison = (
        targets / name for name in ("sheet.jpg", "thumb.jpg", "pair.jpg")
    )
    reports = [
        write_contact_sheet(sources, path=sheet),
        write_thumbnail(sources[0], path=thumbnail),
        write_comparison(sources[0], sources[1], path=comparison),
    ]
    assert all(not report.warnings for report in reports)
    assert [report.paths for report in reports] == [(sheet,), (thumbnail,), (comparison,)]
    with image.open(sheet) as loaded:
        assert loaded.size == (8, 3)
    with image.open(thumbnail) as loaded:
        assert loaded.size == (8, 6)
    with image.open(comparison) as loaded:
        assert loaded.size == (2048, 1024)
        assert loaded.getpixel((500, 500))[0] > 240
        assert loaded.getpixel((1500, 500))[1] > 240
    assert [source.read_bytes() for source in sources] == before
    assert [source.stat().st_ino for source in sources] == [
        (tmp_path / f"original-{i}.png").stat().st_ino for i in range(2)
    ]
    assert all(list(source.parent.iterdir()) == [source] for source in sources)


@pytest.mark.req("SP-GEVANNI-54")
def test_contact_sheet_keeps_the_proportions_of_images_with_different_sizes(tmp_path):
    """Each image is halved and centered in a cell that fits the widest and the tallest image."""
    from gevanni.helper import write_contact_sheet

    image = pytest.importorskip("PIL.Image")
    sources = []
    # The colors identify the images in the sheet by their order.
    for index, size in enumerate(((128, 128), (192, 96), (80, 200))):
        color = tuple(255 if channel == index else 0 for channel in range(3))
        source = tmp_path / f"{index}.png"
        image.new("RGB", size, color).save(source)
        sources.append(source)
    sheet = tmp_path / "sheet.jpg"

    report = write_contact_sheet(sources, path=sheet)

    assert report.paths == (sheet,) and not report.warnings
    with image.open(sheet) as loaded:
        assert loaded.size == (2 * 96, 2 * 100)
        areas = [band.point(lambda value: 255 * (value > 127)).getbbox() for band in loaded.split()]
    expected = [(16, 18, 80, 82), (96, 26, 192, 74), (28, 100, 68, 200)]
    for area, edges in zip(areas, expected, strict=True):
        # JPEG blurs an edge by up to two pixels where the colors share a block.
        assert area == pytest.approx(edges, abs=2)


@pytest.mark.req("SP-GEVANNI-54")
@pytest.mark.req("SP-GEVANNI-57")
@pytest.mark.req("SP-GEVANNI-58")
@pytest.mark.parametrize("operation", ["contact", "thumbnail", "comparison"])
def test_previews_refuse_to_replace_the_read_path(tmp_path, operation):
    """A mistaken destination equal to an input returns a warning and preserves its bytes."""
    from gevanni.helper import write_comparison, write_contact_sheet, write_thumbnail

    source, other = (tmp_path / "source.png", tmp_path / "other.png")
    original = image_bytes()
    source.write_bytes(original)
    other.write_bytes(original)
    if operation == "contact":
        report = write_contact_sheet([source, other], path=source)
    elif operation == "thumbnail":
        report = write_thumbnail(source, path=source)
    else:
        report = write_comparison(source, other, path=source)
    assert not report.paths and len(report.warnings) == 1
    assert source.read_bytes() == original


@pytest.mark.req("SP-GEVANNI-111")
@pytest.mark.req("SP-GEVANNI-58")
@pytest.mark.req("SP-GEVANNI-179")
def test_helpers_work_while_service_cli_and_database_imports_are_blocked(tmp_path):
    """A Python app can build and write a result without any server or database modules."""
    script = (
        "\n"
        "import importlib.abc\n"
        "import sys\n"
        "class DenyApplication(importlib.abc.MetaPathFinder):\n"
        "    def find_spec(self, fullname, *args):\n"
        '        if fullname.split(".")[0] in {"sqlite3", "digestore", "fastapi", '
        '"uvicorn"} or fullname.startswith(\n'
        '            ("gevanni.server", "gevanni.cli")\n'
        "        ):\n"
        '            raise ImportError("Application dependency: " + f'
        "ullname)\n"
        "sys.meta_path.insert(0, DenyApplication())\n"
        "from pathlib import Path\n"
        "from gevanni.core import Job, Result\n"
        "from gevanni.helper import build_result_record, write_result"
        "_json\n"
        "target = Path(sys.argv[1])\n"
        'job = Job.from_mapping({"app_id": "example", "parameters": {'
        "}}, base_dir=target.parent)\n"
        'payload = build_result_record(job, Result("id", "completed")'
        ', provider="example")\n'
        "assert write_result_json(payload, path=target).paths == (tar"
        "get,)\n"
    )
    outcome = subprocess.run(
        [sys.executable, "-c", script, str(tmp_path / "result.json")],
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert outcome.returncode == 0, outcome.stderr
    assert (
        json.loads((tmp_path / "result.json").read_text(encoding="utf-8"))["results"][0][
            "request_id"
        ]
        == "id"
    )


@pytest.mark.req("SP-GEVANNI-71")
@pytest.mark.req("SP-GEVANNI-97")
@pytest.mark.req("SP-GEVANNI-111")
@pytest.mark.req("SP-GEVANNI-57")
@pytest.mark.req("SP-GEVANNI-71")
@pytest.mark.parametrize("valid_image", [True, False])
def test_service_embeds_before_publishing_and_creates_no_optional_helper_files(
    tmp_path, monkeypatch, valid_image
):
    """The service publishes embedded image bytes and leaves preview / sidecar creation to apps."""
    import asyncio

    import httpx
    from test_server_jobs import service, submit, until

    pytest.importorskip("cv2")
    original = image_bytes() if valid_image else b"corrupted image"
    captured = []
    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")
    payload = {
        "id": "accepted",
        "state": "ready",
        "images": [{"data": base64.b64encode(original).decode()}] * 2,
    }

    async def exercise():
        async with service(tmp_path, lambda request: httpx.Response(200, json=payload)) as (
            client,
            _,
        ):
            url = await submit(client)
            body = await until(client, url, lambda value: value["status"] == "completed")
            generation = body["tasks"][0]
            assert generation["error"] is None
            warnings = generation["helper_warnings"]
            if valid_image:
                assert warnings == []
            else:
                assert len(warnings) == 2
                assert all("image metadata" in warning["message"] for warning in warnings)
                assert all(set(warning) == {"message"} for warning in warnings)
                events = await client.get(f"{url}/events")
                data = next(
                    line[6:] for line in events.text.splitlines() if line.startswith("data: ")
                )
                assert json.loads(data)["tasks"][0]["helper_warnings"] == warnings
            assert len(generation["artifacts"]) == 2
            for artifact in generation["artifacts"]:
                captured.append((await client.get(artifact["url"])).content)

    asyncio.run(exercise())
    assert len(captured) == 2
    for data in captured:
        if not valid_image:
            assert data == original
            continue
        with pytest.importorskip("PIL.Image").open(io.BytesIO(data)) as image:
            image.load()
            payload = json.loads(image.text["gevanni"])
        assert payload["schema_version"] == 4
        assert {"output_dir", "slug", "version"}.isdisjoint(payload)
    files = list((tmp_path / "output").rglob("*"))
    assert [file for file in files if file.is_file() and file.suffix != ".png"] == []
