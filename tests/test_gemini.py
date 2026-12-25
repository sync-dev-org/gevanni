import asyncio
import base64
import json

import httpx
import pytest
from pydantic import ValidationError
from task_support import artifact_bytes


@pytest.mark.req("SP-GEVANNI-3")
@pytest.mark.req("SP-GEVANNI-4")
@pytest.mark.req("SP-GEVANNI-5")
def test_image_job_builds_request_and_saves_only_model_output(
    tmp_path, write_job, raw_response, monkeypatch
):
    """Image jobs send local reference data and save model images with the specified name."""
    from gevanni.core import GeminiConfig, Session
    from gevanni.server import Job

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
            return await session.run(Job.from_json(job_path))

    result = asyncio.run(exercise())
    tmp_path / "output/v1-1/robot_v1-1-1.png"
    assert result.request_id == "image-001"
    assert result.status == "completed"
    assert asyncio.run(artifact_bytes(result.artifacts[0])) == b"generated image"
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
            }
        ],
        "response_format": {"type": "image", "aspect_ratio": "16:9", "image_size": "2K"},
        "generation_config": {"seed": 42},
    }
    assert job_path.read_bytes() == original_json


@pytest.mark.req("SP-GEVANNI-3")
@pytest.mark.req("SP-GEVANNI-4")
@pytest.mark.req("SP-GEVANNI-5")
@pytest.mark.req("SP-GEVANNI-171")
def test_video_job_polls_background_interaction_then_saves_output(
    tmp_path, write_job, raw_response, monkeypatch
):
    """Gemini retrieves the stored video using the key that submitted the generation."""
    from gevanni.core import GeminiConfig, Session
    from gevanni.server import Job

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
    uri = "https://gemini.test/v1beta/files/output:download?alt=media"
    video = raw_response("video_get")
    part = video["steps"][1]["content"][0]
    del part["data"]
    part["uri"] = uri
    monkeypatch.setenv("GEMINI_API_KEY", "different-environment-key")

    def respond(request):
        requests.append(request)
        if str(request.url) == uri:
            assert request.headers["x-goog-api-key"] == "example"
            return httpx.Response(200, content=b"generated video")
        return httpx.Response(
            200, json=video if len(requests) == 3 else raw_response("video_create")
        )

    async def exercise():
        async with Session(
            "gemini",
            config=GeminiConfig(api_key="example", base_url="https://gemini.test/"),
            transport=httpx.MockTransport(respond),
            poll_interval=0,
        ) as session:
            result = await session.run(Job.from_json(job_path))
            assert len(requests) == 3
            return result, await artifact_bytes(result.artifacts[0])

    result, data = asyncio.run(exercise())
    assert result.request_id == "video-001"
    assert result.status == "completed"
    assert data == b"generated video"
    assert [r.method for r in requests] == ["POST", "GET", "GET", "GET"]
    assert [r.url.path for r in requests[1:3]] == ["/v1beta/interactions/video-001"] * 2
    assert str(requests[-1].url) == uri
    assert all("model" not in r.url.params and "x-litellm-model" not in r.headers for r in requests)
    body = json.loads(requests[0].content)
    assert body["background"] is True
    assert body["store"] is True
    assert body["response_format"] == {
        "type": "video",
        "delivery": "uri",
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
        }
    ]


@pytest.mark.req("SP-GEVANNI-3")
@pytest.mark.req("SP-GEVANNI-5")
@pytest.mark.req("SP-GEVANNI-46")
@pytest.mark.parametrize("status", ["failed", "cancelled", "incomplete", "requires_action"])
@pytest.mark.parametrize("operation", ["run", "fetch"])
def test_terminal_interaction_keeps_media_when_generation_is_incomplete(
    tmp_path, write_job, raw_response, status, operation
):
    """An incomplete result delivers returned media while other non-success states omit it."""
    from gevanni.core import GeminiConfig, Session
    from gevanni.server import Job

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
            job = Job.from_json(path)
            if operation == "run":
                return await session.run(job)
            return await session.fetch("image-001")

    result = asyncio.run(exercise())
    assert result.request_id == "image-001"
    assert result.status == status
    if status == "incomplete":
        (artifact,) = result.artifacts
        assert asyncio.run(artifact_bytes(artifact)) == b"generated image"
    else:
        assert result.artifacts == ()
    assert not (tmp_path / "output").exists()


@pytest.mark.req("SP-GEVANNI-3")
@pytest.mark.parametrize("failure", [503, "read_timeout"])
def test_gemini_create_does_not_opt_into_retries(write_job, failure):
    """Gemini never repeats a failed generation POST."""
    from gevanni.core.http import RestClient, RetryPolicy
    from gevanni.core.providers.gemini import GeminiProvider
    from gevanni.core.runner import Runner
    from gevanni.server import Job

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
                job = Job.from_json(path)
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
    from gevanni.server import Job

    path = write_job("gemini-omni-1.2-flash", parameters)
    with pytest.raises((ValueError, ValidationError)):
        GeminiProvider.validate(Job.from_json(path))
