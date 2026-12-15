import hashlib
import io
import json
import struct
import sys
import zlib
from dataclasses import replace
from importlib.metadata import version

import pytest

from gevanni.core import Job, Result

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
    return (segments, data[offset:])


def read_record(path):
    with Image.open(io.BytesIO(path) if isinstance(path, bytes) else path) as loaded:
        loaded.load()
        if loaded.format == "PNG":
            return json.loads(loaded.text["gevanni"])
        comment = loaded.getexif().get_ifd(34665)[37510]
        assert comment.startswith(b"ASCII\x00\x00\x00")
        assert comment[8:].isascii()
        return json.loads(comment[8:].decode("ascii"))


@pytest.mark.req("SP-GEVANNI-200")
@pytest.mark.req("SP-GEVANNI-56")
@pytest.mark.req("SP-GEVANNI-97")
@pytest.mark.parametrize("format", ["PNG", "JPEG"])
def test_storage_fields_differ_between_json_and_embedded_records(tmp_path, format):
    """Only images omit the AWS role and identity, while both records omit signed URLs."""
    from gevanni.helper import build_result_record, embed_result_metadata, write_result_json

    role = {"role_arn": "arn:example", "external_id": "a", "duration": 60}
    parameters = {
        "source_external": {"provider": "s3", "presigned_url": "https://input.test/?sign=sample"},
        "destination_external": {
            "provider": "s3",
            "bucket_name": "output-a",
            "key": "video-a.mp4",
            "aws_credentials": role,
        },
    }
    job = Job(app_id="topaz/proteus/express", parameters=parameters)
    result = Result("accepted-a", "completed", metadata={"provider": {"detail": "a"}})
    record = build_result_record(job, result, provider="topaz", input_files=[])
    assert record["parameters"]["source_external"] == {"provider": "s3"}
    # Direct helper calls also accept an older or externally supplied record.
    supplied = {**record, "parameters": parameters}
    sidecar = tmp_path / "record.json"
    assert not write_result_json(supplied, path=sidecar).warnings
    assert json.loads(sidecar.read_text()) == record
    embedded = embed_result_metadata(image_bytes(format), supplied)
    assert not embedded.warnings
    saved = read_record(embedded.data)
    assert saved["schema_version"] == 4
    assert saved["results"] == record["results"]
    assert saved["parameters"] == {
        "source_external": {"provider": "s3"},
        "destination_external": {
            "provider": "s3",
            "bucket_name": "output-a",
            "key": "video-a.mp4",
            "aws_credentials": {"duration": 60},
        },
    }
    assert supplied["parameters"]["destination_external"]["aws_credentials"] == role


def generation(tmp_path, format="PNG", **options):
    folder = tmp_path / "output/v3-1"
    folder.mkdir(parents=True)
    path = folder / ("demo.png" if format == "PNG" else "demo.jpg")
    path.write_bytes(image_bytes(format, **options))
    job = Job.from_mapping(
        {"app_id": "example-image", "parameters": {"prompt": "日本語 secret-token"}},
        base_dir=tmp_path,
    )
    result = Result(
        "accepted-secret-token",
        "completed",
        metadata={"seed": 37, "usage": {"images": 1}, "credential": "secret-token"},
    )
    return (job, result, path)


@pytest.mark.req("SP-GEVANNI-97")
@pytest.mark.parametrize("format", ["PNG", "JPEG"])
@pytest.mark.parametrize("provider", ["gemini", "vertex-ai", "fal", "topaz", "openai"])
def test_saved_image_contains_replay_record_without_changing_compressed_data(
    tmp_path, format, provider
):
    """Images retain safe replay records and identify the generating package, provider and model."""
    from gevanni.helper import build_result_record, embed_result_metadata, write_result_json

    (job, result, path) = generation(
        tmp_path, format, **{"progressive": True} if format == "JPEG" else {}
    )
    before = path.read_bytes()
    times = {
        "submitted_at": "2026-11-30T01:00:00+00:00",
        "completed_at": "2026-11-30T01:01:00+00:00",
    }
    record = build_result_record(job, result, provider=provider, **times)
    report = embed_result_metadata(before, record)
    assert report.data != before and report.warnings == ()
    assert path.read_bytes() == before and (not list(path.parent.glob("*.json")))
    embedded = read_record(report.data)
    assert embedded["schema"] == "gevanni.result" and embedded["schema_version"] == 4
    generator = {
        "name": "gevanni",
        "version": version("gevanni"),
        "provider": provider,
        "model": job.app_id,
    }
    assert embedded["generator"] == generator
    assert {"version", "output_dir", "slug", "iterations"}.isdisjoint(embedded)
    assert embedded["parameters"] == {"prompt": "日本語 secret-token", "seed": 37}
    assert embedded["results"][0]["submitted_at"] == times["submitted_at"]
    assert embedded["results"][0]["completed_at"] == times["completed_at"]
    sidecar = write_result_json(record, path=path.parent / "chosen.json").paths[0]
    sidecar_record = json.loads(sidecar.read_text(encoding="utf-8"))
    assert embedded == {**sidecar_record, "schema": "gevanni.result", "schema_version": 4}
    replay = Job.from_mapping(
        {key: embedded[key] for key in ("app_id", "parameters")}, base_dir=tmp_path
    )
    assert replay.parameters == embedded["parameters"]
    after = report.data
    if format == "PNG":
        assert [c for c in png_chunks(before) if c[0] == b"IDAT"] == [
            c for c in png_chunks(after) if c[0] == b"IDAT"
        ]
        assert any(
            kind == b"iTXt" and b"\xe6\x97\xa5" in data for (kind, data) in png_chunks(after)
        )
    else:
        assert jpeg_parts(before)[1] == jpeg_parts(after)[1]
    assert result.status == "completed" and result.metadata["credential"] == "secret-token"


@pytest.mark.req("SP-GEVANNI-97")
def test_jpeg_retains_existing_exif_icc_orientation_and_scan(tmp_path):
    """Adding UserComment retains existing camera tags, nested tags and ICC bytes."""
    from gevanni.helper import build_result_record, embed_result_metadata

    exif = Image.Exif()
    exif[274] = 6
    exif[271] = "Camera maker"
    exif[34665] = {
        36867: "2026:11:30 10:00:00",
        37500: b"opaque maker data",
        40965: {1: "R98", 2: b"0100"},
    }
    exif[34853] = {1: "N", 2: (35.0, 0.0, 0.0)}
    (job, result, path) = generation(
        tmp_path, "JPEG", exif=exif, icc_profile=b"synthetic ICC profile"
    )
    before = path.read_bytes()
    data = before
    for _ in range(2):
        report = embed_result_metadata(data, build_result_record(job, result, provider="example"))
        assert report.warnings == ()
        data = report.data
        with Image.open(io.BytesIO(data)) as loaded:
            retained = loaded.getexif()
            assert retained[274] == 6 and retained[271] == "Camera maker"
            assert retained.get_ifd(34665)[36867] == "2026:11:30 10:00:00"
            assert retained.get_ifd(34665)[37500] == b"opaque maker data"
            assert retained.get_ifd(40965) == {1: "R98", 2: b"0100"}
            assert retained.get_ifd(34853)[1] == "N"
            assert loaded.info["icc_profile"] == b"synthetic ICC profile"
        (segments, scan) = jpeg_parts(data)
        assert scan == jpeg_parts(before)[1]
        assert [(m, p) for (m, p) in segments if m != 225] == [
            (m, p) for (m, p) in jpeg_parts(before)[0] if m != 225
        ]
        assert (
            len([p for (marker, p) in segments if marker == 225 and p.startswith(b"Exif\x00\x00")])
            == 1
        )
        assert read_record(data)["results"][0]["seed"] == 37


@pytest.mark.req("SP-GEVANNI-97")
def test_png_replaces_previous_gevanni_text_and_retains_other_chunks(tmp_path):
    """Updating the record replaces its keyword without dropping unrelated PNG metadata."""
    from PIL.PngImagePlugin import PngInfo

    from gevanni.helper import build_result_record, embed_result_metadata

    info = PngInfo()
    info.add_text("Author", "Camera")
    info.add_text("gevanni", "old record")
    info.add_itxt("gevanni", "old duplicate")
    (job, result, path) = generation(tmp_path, pnginfo=info)
    original = [c for c in png_chunks(path.read_bytes()) if c[1].split(b"\x00", 1)[0] != b"gevanni"]
    data = path.read_bytes()
    for _ in range(2):
        report = embed_result_metadata(data, build_result_record(job, result, provider="example"))
        assert not report.warnings
        data = report.data
    chunks = png_chunks(data)
    assert len([c for c in chunks if c[0] == b"iTXt" and c[1].startswith(b"gevanni\x00")]) == 1
    assert [c for c in chunks if c[1].split(b"\x00", 1)[0] != b"gevanni"] == original
    with Image.open(io.BytesIO(data)) as loaded:
        assert loaded.text["Author"] == "Camera"


@pytest.mark.req("SP-GEVANNI-97")
@pytest.mark.req("SP-GEVANNI-57")
def test_jpeg_with_thumbnail_directory_warns_without_losing_existing_tags(tmp_path):
    """A JPEG with IFD1 keeps all its original bytes when Pillow cannot preserve that directory."""
    from PIL import ExifTags

    from gevanni.helper import build_result_record, embed_result_metadata

    exif = (
        b"Exif\x00\x00MM\x00*"
        + struct.pack(">I", 8)
        + struct.pack(">H", 1)
        + struct.pack(">HHI", 274, 3, 1)
        + struct.pack(">H", 6)
        + b"\x00\x00"
        + struct.pack(">I", 26)
        + struct.pack(">H", 1)
        + struct.pack(">HHII", 270, 2, 6, 44)
        + b"\x00\x00\x00\x00Thumb\x00"
    )
    (job, result, path) = generation(tmp_path, "JPEG", exif=exif)
    before = path.read_bytes()
    with Image.open(path) as loaded:
        assert loaded.getexif().get_ifd(ExifTags.IFD.IFD1) == {270: "Thumb"}
    report = embed_result_metadata(before, build_result_record(job, result, provider="example"))
    assert report.data == before and len(report.warnings) == 1
    assert "IFD1" in report.warnings[0].message
    assert path.read_bytes() == before and result.status == "completed"


@pytest.mark.req("SP-GEVANNI-97")
@pytest.mark.req("SP-GEVANNI-57")
@pytest.mark.parametrize("large_field", ["job", "existing_exif"])
def test_jpeg_overflow_warns_without_touching_the_saved_image(tmp_path, large_field):
    """An Exif record beyond APP1 capacity leaves the original generation file intact."""
    from gevanni.helper import build_result_record, embed_result_metadata

    exif = Image.Exif()
    if large_field == "existing_exif":
        exif[270] = "d" * 61000
    (job, result, path) = generation(tmp_path, "JPEG", exif=exif)
    prompt = "あ" * 12000 if large_field == "job" else "x" * 5000
    job = job.model_copy(update={"parameters": {"prompt": prompt}})
    before = path.read_bytes()
    report = embed_result_metadata(before, build_result_record(job, result, provider="example"))
    assert report.data == before and len(report.warnings) == 1
    assert report.warnings[0].file_path is None
    assert "65533" in report.warnings[0].message
    assert path.read_bytes() == before and result.status == "completed"


@pytest.mark.req("SP-GEVANNI-57")
@pytest.mark.parametrize("problem", ["invalid", "missing_media", "non_json"])
def test_embedding_failures_warn_and_preserve_original_bytes(tmp_path, monkeypatch, problem):
    """Unavailable media, invalid input or a failed write cannot change generation success."""
    from gevanni.helper import build_result_record, embed_result_metadata

    (job, result, path) = generation(tmp_path)
    if problem == "invalid":
        path.write_bytes(b"invalid PNG")
    elif problem == "missing_media":
        monkeypatch.setitem(sys.modules, "PIL", None)
    else:
        result = replace(result, metadata={"seed": float("inf")})
    before = path.read_bytes()
    report = embed_result_metadata(before, build_result_record(job, result, provider="example"))
    assert report.data == before and len(report.warnings) == 1
    assert report.warnings[0].file_path is None
    assert "secret-token" not in report.warnings[0].message
    if problem == "missing_media":
        assert "gevanni[media]" in report.warnings[0].message
    assert path.read_bytes() == before and result.status == "completed"
    assert list(path.parent.iterdir()) == [path]


@pytest.mark.req("SP-GEVANNI-57")
@pytest.mark.req("SP-GEVANNI-97")
@pytest.mark.req("SP-GEVANNI-56")
@pytest.mark.parametrize("format", ["PNG", "JPEG"])
def test_colon_in_local_input_name_is_hashed_like_provider_input(tmp_path, format):
    """JSON and embedded records retain the digest and original name of a file with a colon."""
    from gevanni.core import default_registry
    from gevanni.helper import build_result_record, embed_result_metadata, write_result_json

    GeminiProvider = next(p for p in default_registry().all() if p.name == "gemini")

    (_, result, path) = generation(tmp_path, format)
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
    record = build_result_record(job, result, provider="gemini")
    sidecar = path.parent / "chosen.json"
    assert not write_result_json(record, path=sidecar).warnings
    report = embed_result_metadata(path.read_bytes(), record)
    assert not report.warnings
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    identity = {"digest": f"sha256:{digest}", "filename": source.name, "mime_type": "image/png"}
    for entry in (json.loads(sidecar.read_text(encoding="utf-8")), read_record(report.data)):
        assert entry["parameters"]["images"] == [identity]
        assert entry["input_files"] == [{"input": identity, "sha256": digest}]
    (before_json, before_image) = (sidecar.read_bytes(), path.read_bytes())
    source.unlink()
    with pytest.raises(FileNotFoundError):
        build_result_record(job, result, provider="gemini")
    assert sidecar.read_bytes() == before_json and path.read_bytes() == before_image
