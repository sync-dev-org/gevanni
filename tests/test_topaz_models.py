import builtins
import subprocess
import sys

import pytest
from pydantic import ValidationError

from gevanni.core import InputFile, Session
from gevanni.core.providers.topaz import TopazProvider
from gevanni.core.providers.topaz.models import Bloom2, Proteus
from gevanni.server import Job


@pytest.fixture
def video_source(tmp_path):
    source = tmp_path / "input.mp4"
    source.write_bytes(b"video source")
    return source


def video_parameters(source, **updates):
    return {
        "source_path": str(source),
        "source_container": "mp4",
        "source_size": 12,
        "duration": 1,
        "frame_count": 24,
        "frame_rate": 24,
        "input_width": 32,
        "input_height": 24,
        "output_width": 64,
        "output_height": 48,
        **updates,
    }


@pytest.mark.req("SP-GEVANNI-200")
@pytest.mark.parametrize(
    ("target", "expected"),
    [
        ("record", {("source_external", "presigned_url")}),
        (
            "image",
            {
                ("source_external", "presigned_url"),
                ("destination_external", "aws_credentials", "role_arn"),
                ("destination_external", "aws_credentials", "external_id"),
            },
        ),
    ],
)
def test_external_storage_fields_can_be_located_in_partial_job_parameters(target, expected):
    """A consumer can locate omitted Topaz fields before validating a job or matrix cell."""
    model = TopazProvider.models["topaz/proteus/express"]
    parameters = {
        "source_external": {"presigned_url": "https://input.test/video?signature=sample"},
        "destination_external": {
            "provider": "s3",
            "bucket_name": "outputs",
            "key": "video.mp4",
            "aws_credentials": {"role_arn": "arn:example", "external_id": "a", "duration": 90},
        },
    }

    assert set(model.excluded_parameter_paths(parameters, target=target)) == expected
    assert not Bloom2.excluded_parameter_paths(parameters, target=target)


@pytest.mark.req("SP-GEVANNI-200")
def test_written_parameters_omit_only_declared_fields_in_independent_json_copies():
    """The same input can appear in a declared field and in unrelated data without losing either."""
    from types import MappingProxyType

    model = TopazProvider.model_for("topaz/proteus/express")
    signed = {"provider": "s3", "presigned_url": "https://input.test/?signature=sample"}
    source = MappingProxyType(signed)
    parameters = {"source_external": source, "other": [source, source]}
    written = model.parameters_for_writeback(parameters, target="record")
    assert written == {"source_external": {"provider": "s3"}, "other": [signed, signed]}
    written["other"][0]["provider"] = "edited"
    assert written["other"][1]["provider"] == signed["provider"] == "s3"
    assert "presigned_url" in signed


@pytest.mark.req("SP-GEVANNI-43")
@pytest.mark.req("SP-GEVANNI-25")
@pytest.mark.req("SP-GEVANNI-61")
def test_bloom_form_omits_unwritten_seed_and_preserves_sources(tmp_path):
    """Bloom's form keeps its other defaults and includes a seed only when supplied."""
    (tmp_path / "input.png").write_bytes(b"image")
    job = Job.from_mapping(
        {"app_id": "topaz/bloom-2", "parameters": {"source_path": "input.png"}}, base_dir=tmp_path
    )
    model = TopazProvider.validate(job)
    assert isinstance(model, Bloom2)
    assert model.source_file == tmp_path / "input.png"
    form = model.to_form_fields()
    assert form["model"] == "Bloom 2"
    assert "seed" not in form
    assert "default" not in Bloom2.model_json_schema()["properties"]["seed"]
    assert form["creativity"] == "3"
    assert form["grain"] == "false"
    assert form["color_preservation"] == "true"
    assert "source_path" not in form
    assert "app_id" not in form
    assert Bloom2(source_id="retained", seed=83).to_form_fields()["seed"] == "83"


@pytest.mark.req("SP-GEVANNI-25")
@pytest.mark.parametrize(
    "parameters",
    [
        {},
        {"source_url": "https://input.test/image", "source_id": "also"},
        {"source_id": "source", "seed": 0},
        {"source_id": "source", "creativity": 10},
        {"source_id": "source", "unknown": 1},
    ],
)
def test_bloom_rejects_ambiguous_sources_and_invalid_parameters(parameters):
    """Bloom rejects missing or duplicate sources and values outside its model limits."""
    with pytest.raises(ValidationError):
        Bloom2(**parameters)


@pytest.mark.req("SP-GEVANNI-165")
def test_bloom_counts_an_explicit_null_source_path_as_empty():
    """An explicit null source_path stays empty, so source_id alone is the one image source."""
    model = Bloom2(source_path=None, source_id="source")
    assert model.source_path is None
    assert model.source_file is None
    assert model.to_form_fields()["source_id"] == "source"


@pytest.mark.req("SP-GEVANNI-61")
@pytest.mark.req("SP-GEVANNI-187")
@pytest.mark.parametrize("model", ["topaz/proteus", "topaz/proteus/express"])
def test_uploaded_video_container_uses_original_filename(tmp_path, model):
    """Both video endpoints infer MP4 from the upload when the stored file has no suffix."""
    path = tmp_path / "opaque"
    path.write_bytes(b"video")
    source = InputFile(path, "input.mp4", "video/mp4")
    parameters = video_parameters(path, source_path=source)
    del parameters["source_container"]
    validated = TopazProvider.validate(Job(app_id=model, parameters=parameters))
    assert validated.source_container == "mp4"


@pytest.mark.req("SP-GEVANNI-25")
def test_proteus_sends_source_output_filters_and_external_storage(video_source):
    """Proteus maps validated inputs and output settings into the video API request."""
    external = {
        "bucket_name": "outputs",
        "key": "movie.mp4",
        "aws_credentials": {"role_arn": "role-secret", "external_id": "identity-secret"},
    }
    job = Job.from_mapping(
        {
            "app_id": "topaz/proteus",
            "parameters": video_parameters(
                video_source.name, destination_external=external, noise=0.5
            ),
        },
        base_dir=video_source.parent,
    )
    model = TopazProvider.validate(job)
    assert isinstance(model, Proteus)
    assert model.source_file == video_source
    payload = model.to_create_request_payload()
    assert payload["source"] == {
        "container": "mp4",
        "size": 12,
        "duration": 1,
        "frameCount": 24,
        "frameRate": 24,
        "resolution": {"width": 32, "height": 24},
    }
    assert payload["filters"] == [{"model": "prob-4", "noise": 0.5}]
    assert payload["output"] == {
        "resolution": {"width": 64, "height": 48},
        "frameRate": 24,
        "audioCodec": "AAC",
        "audioTransfer": "Copy",
        "container": "mp4",
        "dynamicCompressionLevel": "High",
    }
    assert payload["destination"]["external"]["bucketName"] == "outputs"
    assert model.external_destination() == "s3://outputs/movie.mp4"
    assert model.destination_external.public_descriptor() == {
        "kind": "external",
        "provider": "s3",
        "access_mode": "assume_role",
        "bucket_name": "outputs",
        "key": "movie.mp4",
    }


@pytest.mark.req("SP-GEVANNI-25")
@pytest.mark.parametrize(
    "updates",
    [
        {"noise": 1.1},
        {"video_encoder": "H264", "video_profile": "Main10"},
        {"video_encoder": "ProRes", "output_container": "mp4"},
        {"video_bitrate": "10m", "dynamic_compression_level": "Low"},
        {"video_encoder": "VP9"},
        {"video_encoder": "H264", "output_width": 5000},
        {"audio_transfer": "None", "audio_bitrate": "128k"},
        {"destination_external": {"bucket_name": "missing-credentials"}},
    ],
)
def test_proteus_rejects_invalid_filters_codecs_and_external_storage(video_source, updates):
    """Video validation preserves model ranges and the dependent output and storage rules."""
    with pytest.raises(ValidationError):
        Proteus(**video_parameters(video_source, **updates))


@pytest.mark.req("SP-GEVANNI-25")
def test_local_video_metadata_is_read_from_a_real_video_without_overwriting_values(tmp_path):
    """Local video dimensions, frame rate, frames, size and duration fill only absent fields."""
    cv2 = pytest.importorskip("cv2")
    source = tmp_path / "source.avi"
    writer = cv2.VideoWriter(str(source), cv2.VideoWriter_fourcc(*"MJPG"), 12, (32, 24))
    assert writer.isOpened()
    image = tmp_path / "frame.ppm"
    image.write_bytes(b"P6\n32 24\n255\n" + bytes([30, 60, 90]) * 32 * 24)
    frame = cv2.imread(str(image))
    try:
        for _ in range(6):
            writer.write(frame)
    finally:
        writer.release()
    model = Proteus(source_path=str(source), output_width=64, output_height=48, frame_rate=30)
    assert model.source_container == "avi"
    assert model.source_size == source.stat().st_size
    assert (model.frame_count, model.frame_rate) == (6, 30)
    assert (model.input_width, model.input_height) == (32, 24)
    assert model.duration == pytest.approx(0.2)


@pytest.mark.req("SP-GEVANNI-25")
def test_missing_media_extra_only_blocks_metadata_that_needs_video_decoding(
    monkeypatch, video_source
):
    """Explicit video metadata validates without OpenCV and absent metadata explains the extra."""
    original_import = builtins.__import__

    def without_cv2(name, *args, **kwargs):
        if name == "cv2":
            raise ModuleNotFoundError("No module named 'cv2'", name="cv2")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", without_cv2)
    job = Job(app_id="topaz/proteus", parameters=video_parameters(video_source))
    Session(TopazProvider).validate(job)
    with pytest.raises(ValueError, match="gevanni\\[media\\]"):
        Proteus(source_path=str(video_source), output_width=64, output_height=48)


@pytest.mark.req("SP-GEVANNI-26")
def test_library_import_and_offline_model_schema_and_validation_without_media_extra():
    """Imports, model inspection and validation with explicit metadata need no OpenCV."""
    script = (
        "\n"
        "import sys\n"
        'sys.modules["cv2"] = None\n'
        "import gevanni.core as gevanni\n"
        "from gevanni.core.providers.topaz import TopazProvider\n"
        "from gevanni.core.providers.topaz.models import Proteus\n"
        'assert {"topaz/bloom-2", "topaz/proteus"} <= set(TopazProvid'
        "er.models)\n"
        'assert Proteus.model_json_schema()["properties"]["output_wid'
        'th"]\n'
        'job = gevanni.Job(app_id="topaz/bloom-2", parameters={"sourc'
        'e_id": "x"})\n'
        "gevanni.Session(TopazProvider).validate(job)\n"
    )
    completed = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True)
    assert completed.returncode == 0, completed.stderr
