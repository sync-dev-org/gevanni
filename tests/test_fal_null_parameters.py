"Explicit null parameters reach fal while omitted defaults retain their payloads."

import asyncio
import json

import httpx
import pytest
from task_support import artifact_bytes, run_task

from gevanni.core import FalConfig, Session
from gevanni.core.providers.fal import FalProvider
from gevanni.server import Job


def submitted_parameters(app_id, parameters):
    submissions = []

    def respond(request):
        if request.method == "POST":
            assert request.url.path == "/" + app_id
            submissions.append(json.loads(request.content))
            return httpx.Response(200, json={"request_id": "example", "status": "COMPLETED"})
        return httpx.Response(200, json={"video": {"url": "data:video/mp4,result"}})

    async def exercise():
        async with Session(
            "fal",
            config=FalConfig(api_key="test-key", base_url="https://queue.test"),
            transport=httpx.MockTransport(respond),
        ) as session:
            result = await run_task(session, Job(app_id=app_id, parameters=parameters))
            assert await artifact_bytes(result.artifacts[0]) == b"result"

    asyncio.run(exercise())
    assert len(submissions) == 1
    return submissions[0]


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    "app_id",
    [
        "alibaba/wan-3.0-prime/image-to-video",
        "alibaba/wan-3.0/image-to-video",
        "alibaba/wan-3.0-prime/reference-to-video",
        "alibaba/wan-3.0/reference-to-video",
    ],
)
@pytest.mark.parametrize(("duration", "expected"), [({}, 5), ({"duration": None}, None)])
def test_wan_sends_explicit_smart_duration_and_keeps_the_omitted_default(
    app_id, duration, expected
):
    """Wan receives null for smart duration and five seconds when duration is omitted."""
    parameters = {"prompt": "A quiet ocean", "seed": 17, **duration}
    if app_id.endswith("image-to-video"):
        parameters["start_image_url"] = "https://input.test/start.png"
    payload = submitted_parameters(app_id, parameters)
    assert payload["duration"] == expected
    assert "end_image_url" not in payload
    assert "file_url" not in payload


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("app_id", "parameters", "field", "expected"),
    [
        (
            "minimax/h3/text-to-video/lora",
            {
                "prompt": "A quiet ocean",
                "seed": 17,
                "loras": [{"path": "owner/first", "weight_name": None}, {"path": "owner/second"}],
            },
            "loras",
            [
                {"path": "owner/first", "weight_name": None, "scale": 1},
                {"path": "owner/second", "scale": 1},
            ],
        ),
        (
            "luma/agent/ray/v3.2/video-to-video",
            {
                "prompt": "A quiet ocean",
                "video_url": "https://input.test/source.mp4",
                "controls": {"pose": {"strength": None}, "depth": {}},
            },
            "controls",
            {"pose": {"enabled": True, "strength": None}, "depth": {"enabled": True}},
        ),
        (
            "fal-ai/nano-banana-2",
            {
                "prompt": "Draw an ocean",
                "seed": 17,
                "history": [
                    {
                        "role": "user",
                        "parts": [
                            {"type": "text", "text": "A quiet ocean", "thought": None},
                            {"type": "text", "text": "At sunset"},
                        ],
                    }
                ],
            },
            "history",
            [
                {
                    "role": "user",
                    "parts": [
                        {"type": "text", "text": "A quiet ocean", "thought": None},
                        {"type": "text", "text": "At sunset"},
                    ],
                }
            ],
        ),
    ],
)
def test_nested_parameters_keep_explicit_nulls_and_omit_unspecified_nulls(
    app_id, parameters, field, expected
):
    """Nested objects and lists preserve nulls only where the caller supplied those fields."""
    payload = submitted_parameters(app_id, parameters)
    assert payload[field] == expected


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("app_id", "parameters"),
    [
        ("alibaba/qwen-image-3/text-to-image", {"prompt": "Draw an ocean", "seed": 17}),
        (
            "kling/v4/flash/reference-to-video",
            {
                "prompt": "An ocean",
                "elements": [{"frontal_image_url": "https://input.test/start.png"}],
            },
        ),
        (
            "fal-ai/nano-banana-2",
            {
                "prompt": "Draw an ocean",
                "seed": 17,
                "history": [{"role": "user", "parts": [{"type": "text", "text": "Ocean"}]}],
            },
        ),
    ],
)
def test_jobs_without_explicit_nulls_keep_the_existing_submission_body(app_id, parameters):
    """Existing flat and nested jobs retain every value in the previous non-null payload."""
    expected = FalProvider.validate(Job(app_id=app_id, parameters=parameters)).model_dump(
        exclude_none=True
    )
    assert submitted_parameters(app_id, parameters) == expected
