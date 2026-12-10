"Value-only generation and five model contracts from falx 00425e8."

import asyncio
import copy
import json
from pathlib import Path

import httpx
import pytest
from fal_ui_support import fal_multi_line
from input_schema import STORED_INPUT_SCHEMA
from task_support import run_task
from typer.testing import CliRunner

from gevanni.core import FalConfig, Session
from gevanni.core.errors import JobValidationError
from gevanni.core.providers.fal import FalProvider
from gevanni.server import Job

CASES = json.loads(
    (Path(__file__).parent / "fixtures/fal/value-models.json").read_text(encoding="utf-8")
)["models"]
FIELD_GROUPS = json.loads(
    (Path(__file__).parent / "fixtures/fal_ui_important.json").read_text(encoding="utf-8")
)
BY_APP = {case["app_id"]: case for case in CASES}
KOTOBA = "kotoba-technologies/kotoba-stt/v1/speech-to-text"
IMAGE_RLE = "fal-ai/sam-3-1/image-rle"
VIDEO_RLE = "fal-ai/sam-3-1/video-rle"
LOCAL_INPUT_FIELDS = {
    KOTOBA: ("audio_url",),
    "mureka/api/files/upload": ("file_url",),
    IMAGE_RLE: ("image_url",),
    VIDEO_RLE: ("video_url", "mask_url"),
}
CONFIG = FalConfig(api_key="synthetic-private-key", base_url="https://queue.test")


def normalize_schema(value):
    if isinstance(value, dict):
        return {key: normalize_schema(item) for key, item in value.items() if key != "title"}
    if isinstance(value, list):
        return [normalize_schema(item) for item in value]
    return value


def value_transport(value, sent):

    def respond(request):
        assert request.url.host == "queue.test"
        if request.method == "POST":
            sent.append((request.url.path, json.loads(request.content)))
            return httpx.Response(
                200,
                json={"request_id": "accepted", "status": "COMPLETED", "response_url": "/result"},
            )
        assert request.url.path == "/result"
        return httpx.Response(
            200, content=json.dumps(value).encode(), headers={"content-type": "application/json"}
        )

    return httpx.MockTransport(respond)


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.req("SP-GEVANNI-106")
@pytest.mark.req("SP-GEVANNI-161")
@pytest.mark.req("SP-GEVANNI-162")
@pytest.mark.parametrize("case", CASES, ids=lambda case: case["app_id"])
def test_value_model_schemas_preserve_falx_fields_with_playground_metadata(case, monkeypatch):
    """Falx constraints and defaults remain alongside stored inputs and author UI metadata."""
    monkeypatch.delenv("FAL_KEY", raising=False)
    session = Session("fal")
    for parameters, expected in [
        (case["parameters"], case["expected"]),
        (case["populated"], case["populated_expected"]),
    ]:
        job = Job(app_id=case["app_id"], parameters=parameters)
        assert session.validate(job).status == "valid"
        model = FalProvider.validate(job)
        assert model.model_dump(mode="json") == expected
        assert model.seed_field is None
    expected_schema = copy.deepcopy(case["schema"])
    important = set(FIELD_GROUPS["models"][case["app_id"]]) | set(
        FIELD_GROUPS["author_selected"].get(case["app_id"], [])
    )
    for name in important:
        expected_schema["properties"][name]["ui"] = {"important": True}
    for name in fal_multi_line(case["schema"], case["app_id"]):
        definition, _, field_name = name.rpartition(".")
        owner = expected_schema["$defs"][definition] if definition else expected_schema
        field = owner["properties"][field_name]
        field["ui"] = {**field.get("ui", {}), "field": "textarea"}
    for name in LOCAL_INPUT_FIELDS.get(case["app_id"], ()):
        field = expected_schema["properties"][name]
        if "type" in field:
            assert field.pop("type") == "string"
            field["anyOf"] = [{"type": "string"}, normalize_schema(STORED_INPUT_SCHEMA)]
        else:
            assert field["anyOf"] == [{"type": "string"}, {"type": "null"}]
            field["anyOf"].insert(1, normalize_schema(STORED_INPUT_SCHEMA))
    assert normalize_schema(type(model).model_json_schema()) == expected_schema
    with pytest.raises(JobValidationError):
        session.validate(Job(app_id=case["app_id"], parameters={**parameters, "unexpected": True}))


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("app_id", "changes"),
    [
        (KOTOBA, {"language": "fr"}),
        (KOTOBA, {"language": None}),
        (KOTOBA, {"keywords": ["x" * 65]}),
        (KOTOBA, {"keywords": ["word"] * 1001}),
        (KOTOBA, {"with_timestamps": "invalid"}),
        (KOTOBA, {"diarization": "invalid"}),
        (KOTOBA, {"kana": "invalid"}),
        ("hyper3d/rigging/animations", {"category": "custom"}),
        ("mureka/api/files/upload", {"purpose": "video"}),
        ("mureka/api/files/upload", {"purpose": None}),
        (IMAGE_RLE, {"max_masks": 0}),
        (IMAGE_RLE, {"max_masks": 33}),
        (IMAGE_RLE, {"output_format": "gif"}),
        (IMAGE_RLE, {"point_prompts": [{"label": 2}]}),
        (IMAGE_RLE, {"box_prompts": [{"unknown": 1}]}),
        (VIDEO_RLE, {"detection_threshold": 0.009}),
        (VIDEO_RLE, {"detection_threshold": 1.01}),
        (VIDEO_RLE, {"max_num_objects": 0}),
        (VIDEO_RLE, {"max_num_objects": 129}),
        (VIDEO_RLE, {"point_prompts": [{"label": -1}]}),
        (VIDEO_RLE, {"box_prompts": [{"frame_index": "invalid"}]}),
    ],
)
def test_value_models_reject_inputs_outside_falx_constraints(app_id, changes):
    """Invalid languages, purposes, prompt objects and bounds are rejected before submission."""
    session = Session("fal")
    with pytest.raises(JobValidationError) as caught:
        session.validate(Job(app_id=app_id, parameters={**BY_APP[app_id]["parameters"], **changes}))
    assert any(next(iter(changes)) in issue.location for issue in caught.value.issues)


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.req("SP-GEVANNI-75")
@pytest.mark.parametrize("case", CASES, ids=lambda case: case["app_id"])
@pytest.mark.parametrize("stored", [False])
def test_value_models_send_their_parameters_and_return_complete_json(tmp_path, case, stored):
    """Every endpoint sends populated parameters and returns its full secret-safe value artifact."""
    value = {
        "text": "書き起こし",
        "words": [{"start": 0, "end": 0.4}],
        "rle": ["0 4"],
        "file_id": "upload-1",
        "metadata": {"credential": "synthetic-private-key"},
    }
    sent = []

    async def exercise():
        async with Session("fal", config=CONFIG, transport=value_transport(value, sent)) as session:
            result = await run_task(
                session, Job(app_id=case["app_id"], parameters=case["populated"])
            )
        assert sent == [("/" + case["app_id"], case["populated_payload"])]
        assert result.status == "completed"
        assert len(result.artifacts) == 1
        artifact = result.artifacts[0]
        assert artifact.mime_type == "application/json"
        content = artifact.data
        assert artifact.data is not None
        assert list(tmp_path.iterdir()) == []
        assert json.loads(content) == {**value, "metadata": {"credential": "[REDACTED]"}}
        assert b"synthetic-private-key" not in content
        assert result.metadata["file_id"] == "upload-1"

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-75")
def test_vggt_without_exports_returns_values_as_json():
    """Disabling all VGGT file exports still completes with camera values as a JSON artifact."""
    value = {"pose_enc": [[1, 2, 3]], "depth": [], "intrinsic": [[0.1, 0.2]]}
    sent = []

    async def exercise():
        async with Session("fal", config=CONFIG, transport=value_transport(value, sent)) as session:
            result = await run_task(
                session,
                Job(
                    app_id="fal-ai/vggt-1b",
                    parameters={
                        "image_urls": ["https://input.test/frame.png"],
                        "export_prediction_data": False,
                        "export_depth_maps": False,
                        "export_point_cloud": False,
                    },
                ),
            )
        assert result.status == "completed"
        assert json.loads(result.artifacts[0].data) == value
        assert result.artifacts[0].mime_type == "application/json"
        for field in ("export_prediction_data", "export_depth_maps", "export_point_cloud"):
            assert sent[0][1][field] is False

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-75")
def test_fal_fetch_preserves_a_text_only_completion_as_json():
    """A fetched JSON string remains a JSON string, including newlines and non-ASCII text."""
    from gevanni.core import InteractionReference

    text = "答え\nsynthetic-private-key"
    seen = []

    def respond(request):
        seen.append(request.url.path)
        if request.url.path == "/status":
            return httpx.Response(200, json={"status": "COMPLETED", "response_url": "/result"})
        return httpx.Response(200, content=json.dumps(text).encode())

    async def exercise():
        async with Session("fal", config=CONFIG, transport=httpx.MockTransport(respond)) as session:
            result = await session.fetch(
                InteractionReference("accepted", model=KOTOBA, status_url="/status")
            )
        assert result.status == "completed"
        assert result.request_id == "accepted"
        assert json.loads(result.artifacts[0].data) == "答え\n[REDACTED]"
        assert result.artifacts[0].mime_type == "application/json"
        assert seen == ["/status", "/result"]

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-75")
def test_video_rle_file_response_keeps_the_file_artifact():
    """Video RLE responses containing a downloadable file retain their existing file output."""
    value = {"rle": ["0 4"], "boundingbox_zip": {"url": "data:application/zip,archive"}}

    async def exercise():
        async with Session("fal", config=CONFIG, transport=value_transport(value, [])) as session:
            result = await run_task(
                session, Job(app_id=VIDEO_RLE, parameters=BY_APP[VIDEO_RLE]["parameters"])
            )
        assert [(item.mime_type, item.data) for item in result.artifacts] == [
            ("application/zip", b"archive")
        ]
        assert result.metadata["rle"] == ["0 4"]

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-75")
@pytest.mark.req("SP-GEVANNI-71")
def test_service_stores_value_json_without_writing_a_result_file(tmp_path, monkeypatch, create_cli):
    """The service stores a value-only result as JSON and writes no separate result file."""
    monkeypatch.setenv("FAL_KEY", "synthetic-private-key")
    monkeypatch.setenv("FAL_QUEUE_RUN_HOST", "queue.test")
    path = tmp_path / "job.json"
    path.write_text(
        json.dumps({"app_id": KOTOBA, "parameters": BY_APP[KOTOBA]["parameters"]}, indent=2),
        encoding="utf-8",
    )
    value = {"text": "transcript"}
    result = CliRunner().invoke(
        create_cli(transport=value_transport(value, [])), ["fal", "run", "-c", str(path)]
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["status"] == "completed"
    artifact = payload["tasks"][0]["artifacts"][0]
    assert artifact["mime_type"] == "application/json"
    assert create_cli.service().client.get(artifact["url"]).json() == value
    assert not (tmp_path / "out").exists()
