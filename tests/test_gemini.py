import asyncio
import base64
import json

import httpx
import pytest
from pydantic import ValidationError


@pytest.mark.req("SP-GEVANNI-3")
@pytest.mark.req("SP-GEVANNI-4")
@pytest.mark.req("SP-GEVANNI-5")
def test_image_job_builds_request_and_saves_only_model_output(
    tmp_path, write_job, raw_response, monkeypatch
):
    """Image jobs send local reference data and save model images with the specified name."""
    from gevanni.core import GeminiConfig
    from gevanni.server import Session
    from gevanni.server.schema import load_job

    reference = tmp_path / "reference.png"
    reference.write_bytes(b"local reference")
    job_path = write_job(
        parameters={
            "prompt": "A robot",
            "images": ["reference.png"],
            "aspect_ratio": "16:9",
            "image_size": "2K",
            "seed": 42,
        }
    )
    original_json = job_path.read_bytes()
    monkeypatch.chdir(tmp_path.parent)
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json=raw_response("image_create"))

    async def exercise():
        async with Session(
            "gemini",
            config=GeminiConfig(api_key="example", base_url="https://gemini.test/"),
            transport=httpx.MockTransport(respond),
        ) as session:
            return await session.run(load_job(job_path))

    result = asyncio.run(exercise())
    expected = tmp_path / "output/v1-1/robot_v1-1-1.png"
    assert result.request_id == "image-001"
    assert result.status == "completed"
    assert result.take == 1
    assert [
        {"batch": batch, "file_path": str(item.file_path)}
        for batch, item in enumerate(result.artifacts, start=1)
    ] == [{"batch": 1, "file_path": str(expected)}]
    assert expected.read_bytes() == b"generated image"
    assert list(expected.parent.iterdir()) == [expected]
    assert len(requests) == 1
    assert requests[0].url.path == "/v1beta/interactions"
    assert requests[0].headers["x-goog-api-key"] == "example"
    body = json.loads(requests[0].content)
    assert body == {
        "model": "gemini-nano-banana-2.1",
        "input": [
            {
                "type": "user_input",
                "content": [
                    {"type": "text", "text": "A robot"},
                    {
                        "type": "image",
                        "mime_type": "image/png",
                        "data": base64.b64encode(b"local reference").decode(),
                    },
                ],
            },
        ],
        "response_format": {
            "type": "image",
            "aspect_ratio": "16:9",
            "image_size": "2K",
        },
        "generation_config": {"seed": 42},
    }
    assert job_path.read_bytes() == original_json


@pytest.mark.req("SP-GEVANNI-3")
@pytest.mark.req("SP-GEVANNI-4")
@pytest.mark.req("SP-GEVANNI-5")
def test_video_job_polls_background_interaction_then_saves_output(
    tmp_path, write_job, raw_response
):
    """Video generation submits once with storage and polls until the model video is ready."""
    from gevanni.core import GeminiConfig
    from gevanni.server import Session
    from gevanni.server.schema import load_job

    (tmp_path / "reference.png").write_bytes(b"reference image")
    (tmp_path / "reference.mp4").write_bytes(b"reference video")
    job_path = write_job(
        "gemini-omni-1.2-flash",
        {
            "prompt": "A camera move",
            "images": ["reference.png"],
            "videos": ["reference.mp4"],
            "aspect_ratio": "9:16",
            "resolution": "720p",
            "duration": "6s",
        },
    )
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(
            200, json=raw_response("video_get" if len(requests) == 3 else "video_create")
        )

    async def exercise():
        async with Session(
            "gemini",
            config=GeminiConfig(api_key="example", base_url="https://gemini.test/"),
            transport=httpx.MockTransport(respond),
            poll_interval=0,
        ) as session:
            return await session.run(load_job(job_path))

    result = asyncio.run(exercise())
    assert result.request_id == "video-001"
    assert result.status == "completed"
    batches = [
        {"batch": batch, "file_path": str(item.file_path)}
        for batch, item in enumerate(result.artifacts, start=1)
    ]
    expected = tmp_path / "output/v1-1/robot_v1-1-1.mp4"
    assert batches == [{"batch": 1, "file_path": str(expected)}]
    assert expected.read_bytes() == b"generated video"
    assert [r.method for r in requests] == ["POST", "GET", "GET"]
    assert [r.url.path for r in requests[1:]] == ["/v1beta/interactions/video-001"] * 2
    body = json.loads(requests[0].content)
    assert body["background"] is True
    assert body["store"] is True
    assert body["response_format"] == {
        "type": "video",
        "aspect_ratio": "9:16",
        "resolution": "720p",
        "duration": "6s",
    }
    assert body["input"] == [
        {
            "type": "user_input",
            "content": [
                {"type": "text", "text": "A camera move"},
                {
                    "type": "image",
                    "mime_type": "image/png",
                    "data": base64.b64encode(b"reference image").decode(),
                },
                {
                    "type": "video",
                    "mime_type": "video/mp4",
                    "data": base64.b64encode(b"reference video").decode(),
                },
            ],
        },
    ]


@pytest.mark.req("SP-GEVANNI-3")
@pytest.mark.req("SP-GEVANNI-5")
@pytest.mark.parametrize("status", ["failed", "cancelled", "incomplete", "requires_action"])
@pytest.mark.parametrize("operation", ["run", "fetch"])
def test_unsuccessful_interaction_never_saves_media(
    tmp_path, write_job, raw_response, status, operation
):
    """Noncompleted interactions keep their status and do not save response media as success."""
    from gevanni.core import GeminiConfig
    from gevanni.server import Session
    from gevanni.server.schema import load_job

    payload = raw_response("image_create")
    payload["status"] = status
    path = write_job()

    async def exercise():
        async with Session(
            "gemini",
            config=GeminiConfig(api_key="example", base_url="https://gemini.test/"),
            transport=httpx.MockTransport(lambda request: httpx.Response(200, json=payload)),
            poll_interval=0,
        ) as session:
            job = load_job(path)
            if operation == "run":
                return await session.run(job)
            return await session.fetch("image-001", output=job)

    result = asyncio.run(exercise())
    assert result.request_id == "image-001"
    assert result.status == status
    assert result.artifacts == ()
    assert result.take is None
    assert not (tmp_path / "output").exists()


@pytest.mark.req("SP-GEVANNI-3")
@pytest.mark.parametrize("failure", [503, "read_timeout"])
def test_gemini_create_does_not_opt_into_retries(write_job, failure):
    """Gemini never repeats a failed generation POST."""
    from gevanni.core.http import RestClient, RetryPolicy
    from gevanni.core.providers.gemini import GeminiProvider
    from gevanni.core.runner import Runner
    from gevanni.server.schema import load_job

    attempts = []
    path = write_job()

    def respond(request):
        attempts.append(request)
        if failure == "read_timeout":
            raise httpx.ReadTimeout("response lost", request=request)
        return httpx.Response(failure)

    async def exercise():
        async with RestClient(
            "https://gemini.test/",
            transport=httpx.MockTransport(respond),
            retry_policy=RetryPolicy(delay=0),
        ) as client:
            with pytest.raises(httpx.HTTPError):
                job = load_job(path)
                await Runner(GeminiProvider(client)).run(job, GeminiProvider.validate(job))

    asyncio.run(exercise())
    assert len(attempts) == 1


@pytest.mark.req("SP-GEVANNI-4")
@pytest.mark.parametrize(
    "parameters",
    [
        {},
        {"prompt": ""},
        {"prompt": "p", "unknown": True},
        {"prompt": "p", "duration": "2s"},
        {"prompt": "p", "resolution": "8k"},
        {"prompt": "p", "images": ["missing.png"]},
        {"prompt": "p", "videos": ["https://example.test/input.mp4"]},
    ],
)
def test_invalid_video_parameters_are_rejected(write_job, parameters):
    """Model validation rejects invalid generation settings and unavailable local media."""
    from gevanni.core.providers.gemini import GeminiProvider
    from gevanni.server.schema import load_job

    path = write_job("gemini-omni-1.2-flash", parameters)
    with pytest.raises((ValueError, ValidationError)):
        GeminiProvider.validate(load_job(path))
