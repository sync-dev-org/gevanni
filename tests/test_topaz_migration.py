"Topaz model contracts captured from topazx d1ef1fe, using gevanni's job wrapper."

import asyncio
import copy
import json
from email.parser import BytesParser
from email.policy import default
from pathlib import Path

import httpx
import pytest
from input_schema import STORED_INPUT_SCHEMA
from pydantic import ValidationError
from task_support import run_task

from gevanni.core import JobValidationError, Session, TopazConfig
from gevanni.core.providers.topaz import TopazProvider
from gevanni.server import Job

REFERENCE = json.loads(
    (Path(__file__).parent / "fixtures" / "topaz-models-d1ef1fe.json").read_text(encoding="utf-8")
)
RETIRED_MODELS = {"topaz/starlight-hq", "topaz/starlight-sharp"}
MODELS = {
    app_id: contract
    for app_id, contract in REFERENCE["models"].items()
    if app_id not in RETIRED_MODELS
}
VIDEO_MODELS = [app_id for app_id, contract in MODELS.items() if contract["family"] == "video"]
CASES = [
    pytest.param(app_id, case, id=f"{app_id}-{case['name']}")
    for app_id, contract in MODELS.items()
    for case in contract["cases"]
]


def parameters_for(app_id, **updates):
    return {**MODELS[app_id]["cases"][0]["parameters"], **updates}


@pytest.fixture
def migration_job(tmp_path):
    """Supply the readable source file named in the captured video parameters."""
    (tmp_path / "input.mp4").write_bytes(b"video source")

    def job(app_id, parameters):
        return Job.from_mapping({"app_id": app_id, "parameters": parameters}, base_dir=tmp_path)

    return job


def schema_properties(app_id):
    contract = MODELS[app_id]
    return {**REFERENCE["common"][contract["family"]]["properties"], **contract["properties"]}


def range_violations():
    for app_id in MODELS:
        for field, schema in schema_properties(app_id).items():
            for shape in schema.get("anyOf", [schema]):
                for bound, delta in (("minimum", -1), ("exclusiveMinimum", 0), ("maximum", 1)):
                    if bound in shape:
                        yield pytest.param(
                            app_id, field, shape[bound] + delta, id=f"{app_id}-{field}-{bound}"
                        )
                if "enum" in shape:
                    yield pytest.param(app_id, field, "unsupported", id=f"{app_id}-{field}-enum")
                if "maxLength" in shape:
                    yield pytest.param(
                        app_id, field, "x" * (shape["maxLength"] + 1), id=f"{app_id}-{field}-length"
                    )


@pytest.mark.req("SP-GEVANNI-61")
@pytest.mark.parametrize("app_id", MODELS)
def test_session_validates_migrated_models_offline(app_id, monkeypatch, migration_job):
    """The library validates Topaz models and rejects out-of-range inputs without a key."""
    monkeypatch.delenv("TOPAZ_API_KEY", raising=False)
    parameters = parameters_for(app_id)
    session = Session(TopazProvider)
    assert session.validate(migration_job(app_id, parameters)).app_id == app_id
    field = "creativity" if MODELS[app_id]["family"] == "image" else "output_width"
    parameters[field] = 0
    with pytest.raises(JobValidationError):
        session.validate(migration_job(app_id, parameters))


@pytest.mark.req("SP-GEVANNI-61")
@pytest.mark.req("SP-GEVANNI-106")
@pytest.mark.req("SP-GEVANNI-161")
@pytest.mark.parametrize("app_id", MODELS)
def test_migrated_model_schema_preserves_settings_and_endpoint_source_requirements(
    app_id, migration_job
):
    """Regular video requires a local or stored source, and Bloom has no default seed."""
    contract = MODELS[app_id]
    common = REFERENCE["common"][contract["family"]]
    schema = TopazProvider.model_for(app_id).model_json_schema()
    expected = copy.deepcopy(schema_properties(app_id))
    if contract["family"] == "video":
        expected.pop("express")
        expected.pop("source_external")
    path_options = expected["source_path"]["anyOf"]
    if contract["family"] == "video":
        expected["source_path"].pop("default")
        expected["source_path"]["anyOf"] = [path_options[0], STORED_INPUT_SCHEMA]
        # SP-GEVANNI-165 declares the bitrate form the migrated rule checked.
        expected["video_bitrate"]["anyOf"][0]["pattern"] = "^[0-9]+[km]$"
    else:
        expected["source_path"]["anyOf"] = [path_options[0], STORED_INPUT_SCHEMA, *path_options[1:]]
    parameters = parameters_for(app_id)
    model = TopazProvider.validate(migration_job(app_id, parameters))
    if app_id.startswith("topaz/bloom-"):
        expected["seed"].pop("default")
        assert "default" not in schema["properties"]["seed"]
        assert model.seed is None
    for name, field in expected.items():
        if "default" in field and name not in parameters:
            assert getattr(model, name) == field["default"], name
        if "default" in schema["properties"][name]:
            assert schema["properties"][name]["default"] == field["default"], name
    # Main-control annotations preserve the migrated parameter validation contract.
    assert {
        name: {key: value for key, value in field.items() if key not in {"default", "ui"}}
        for name, field in schema["properties"].items()
    } == {
        name: {key: value for key, value in field.items() if key != "default"}
        for name, field in expected.items()
    }
    required = common["required"]
    if contract["family"] == "video":
        required = ["source_path", *required]
    assert schema.get("required", []) == required
    assert schema.get("$defs", {}) == common["$defs"]
    assert schema["additionalProperties"] is False


@pytest.mark.req("SP-GEVANNI-61")
@pytest.mark.parametrize("app_id,case", CASES)
def test_migrated_model_preserves_default_and_configured_api_requests(app_id, case, migration_job):
    """The migrated API payload preserves configured fields and omits an unwritten Bloom seed."""
    model = TopazProvider.validate(migration_job(app_id, case["parameters"]))
    payload = (
        model.to_form_fields()
        if MODELS[app_id]["family"] == "image"
        else model.to_create_request_payload()
    )
    expected = dict(case["payload"])
    if app_id.startswith("topaz/bloom-") and "seed" not in case["parameters"]:
        expected.pop("seed")
    assert payload == expected


@pytest.mark.req("SP-GEVANNI-61")
@pytest.mark.parametrize("app_id,field,value", list(range_violations()))
def test_migrated_models_reject_values_outside_topazx_parameter_limits(
    app_id, field, value, migration_job
):
    """Each range, enum and prompt length restriction rejects a violation in that field."""
    with pytest.raises(ValidationError) as caught:
        TopazProvider.validate(migration_job(app_id, parameters_for(app_id, **{field: value})))
    assert any(error["loc"][0] == field for error in caught.value.errors())


@pytest.mark.req("SP-GEVANNI-61")
@pytest.mark.parametrize("app_id", ["topaz/bloom-creative", "topaz/bloom-realism"])
@pytest.mark.parametrize(
    "updates",
    [
        {"source_id": None},
        {"source_url": "https://input.test/image.png"},
        {"face_enhancement": True},
        {"face_enhancement": True, "face_enhancement_strength": 0.5},
        {"face_enhancement": True, "face_enhancement_creativity": 0.5},
        {"detail": True},
    ],
)
def test_bloom_variants_require_one_source_and_complete_enhancement_settings(app_id, updates):
    """Bloom variants reject ambiguous sources and incomplete face or detail enhancement."""
    with pytest.raises(ValidationError):
        TopazProvider.validate(Job(app_id=app_id, parameters=parameters_for(app_id, **updates)))


@pytest.mark.req("SP-GEVANNI-61")
@pytest.mark.parametrize(
    "missing", ["grain_model", "grain_strength", "grain_density", "grain_size"]
)
def test_bloom_creative_requires_every_grain_setting(missing):
    """Enabling Creative grain requires the model, strength, density and size together."""
    parameters = parameters_for(
        "topaz/bloom-creative",
        grain=True,
        grain_model="gaussian",
        grain_strength=0.5,
        grain_density=0.5,
        grain_size=1,
    )
    parameters.pop(missing)
    with pytest.raises(ValidationError, match="required when grain is true"):
        TopazProvider.validate(Job(app_id="topaz/bloom-creative", parameters=parameters))


@pytest.mark.req("SP-GEVANNI-61")
@pytest.mark.parametrize(
    "app_id,updates",
    [
        ("topaz/bloom-realism", {"face_preservation": True}),
        ("topaz/starlight-mini", {"keep_original": False}),
    ],
)
def test_model_variants_reject_parameters_belonging_to_other_models(app_id, updates, migration_job):
    """Realism and Mini reject options supported only by sibling models."""
    with pytest.raises(ValidationError) as caught:
        TopazProvider.validate(migration_job(app_id, parameters_for(app_id, **updates)))
    assert caught.value.errors()[0]["type"] == "extra_forbidden"


@pytest.mark.req("SP-GEVANNI-61")
@pytest.mark.parametrize("app_id", VIDEO_MODELS)
@pytest.mark.parametrize(
    "updates",
    [
        {"video_encoder": "H264", "video_profile": "Main10"},
        {"video_encoder": "ProRes", "output_container": "mp4"},
        {"video_encoder": "ProRes", "dynamic_compression_level": "High"},
        {"video_bitrate": "10m", "dynamic_compression_level": "Low"},
        {"video_encoder": "VP9"},
        {"video_encoder": "H264", "output_width": 4097},
        {"video_encoder": "AV1", "video_bitrate": "801m"},
        {"video_encoder": "H265", "video_bitrate": "2001m"},
        {"video_bitrate": "1.5m"},
        {"audio_transfer": "None", "audio_bitrate": "128k"},
        {"destination_external": {"bucket_name": "missing-credentials"}},
        {"source_external": {"presigned_url": "https://storage.test/source.mp4"}},
    ],
)
def test_video_models_preserve_shared_output_and_external_storage_validation(
    app_id, updates, migration_job
):
    """New video models retain codec, bitrate, resolution, audio and storage dependencies."""
    with pytest.raises(ValidationError):
        TopazProvider.validate(migration_job(app_id, parameters_for(app_id, **updates)))


@pytest.mark.req("SP-GEVANNI-61")
@pytest.mark.parametrize("app_id", VIDEO_MODELS)
def test_express_video_preserves_model_filters_and_explicit_frame_rate(app_id, tmp_path):
    """Express video accepts a local file without decoding it and omits source metadata."""
    source = tmp_path / "input.mp4"
    source.write_bytes(b"not-a-real-video")
    model = TopazProvider.validate(
        Job(
            app_id=app_id + "/express",
            parameters={
                "source_path": str(source),
                "output_width": 1600,
                "output_height": 896,
                "output_frame_rate": 60,
            },
        )
    )
    payload = model.to_create_express_request_payload()
    assert payload["source"] == {"container": "mp4"}
    assert payload["output"]["frameRate"] == 60
    assert (
        payload["filters"][0]["model"]
        == MODELS[app_id]["cases"][0]["payload"]["filters"][0]["model"]
    )
    assert "input_width" not in payload["filters"][0]
    assert "input_height" not in payload["filters"][0]


@pytest.mark.req("SP-GEVANNI-61")
@pytest.mark.parametrize("app_id", MODELS)
def test_new_models_send_original_payloads_through_the_shared_transport(app_id):
    """Each model sends its configured fields through gevanni's shared HTTP client."""
    contract = MODELS[app_id]
    case = contract["cases"][1]
    parameters = dict(case["parameters"])
    image = contract["family"] == "image"
    if not image:
        app_id += "/express"
        parameters.update(source_external={"presigned_url": "https://storage.test/source.mp4"})
        parameters.pop("source_path")
    posts = []

    def respond(request):
        assert request.headers.get("X-API-Key") == "synthetic-key"
        if request.method == "POST":
            posts.append(request)
            if image:
                assert request.url.path == "/image/v1/enhance-gen/async"
                form = BytesParser(policy=default).parsebytes(
                    f"Content-Type: {request.headers['content-type']}\r\n\r\n".encode()
                    + request.content
                )
                assert form.get_content_type() == "multipart/form-data"
                assert {
                    part.get_param("name", header="content-disposition"): part.get_payload(
                        decode=True
                    )
                    for part in form.iter_parts()
                } == {key: value.encode() for key, value in case["payload"].items()}
                return httpx.Response(200, json={"process_id": "image"})
            assert request.url.path == "/video/express"
            payload = json.loads(request.content)
            expected = case["payload"]
            assert payload["filters"] == [
                {
                    key: value
                    for key, value in expected["filters"][0].items()
                    if key not in {"input_width", "input_height"}
                }
            ]
            assert payload["source"] == {
                "container": "mp4",
                "external": {"provider": "s3", "presignedUrl": "https://storage.test/source.mp4"},
            }
            assert payload["output"] == expected["output"]
            assert payload["destination"] == expected["destination"]
            assert payload["notifications"] == expected["notifications"]
            return httpx.Response(200, json={"requestId": "video"})
        assert request.method == "GET"
        assert request.url.path == ("/image/v1/status/image" if image else "/video/video/status")
        return httpx.Response(200, json={"status": "Failed" if image else "failed"})

    async def exercise():
        async with Session(
            TopazProvider,
            config=TopazConfig("synthetic-key", "https://topaz.test"),
            transport=httpx.MockTransport(respond),
            poll_interval=0,
        ) as session:
            result = await run_task(session, Job(app_id=app_id, parameters=parameters))
        assert result.status == "failed"

    asyncio.run(exercise())
    assert len(posts) == 1
