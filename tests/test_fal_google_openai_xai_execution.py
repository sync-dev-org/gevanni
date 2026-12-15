"Run migrated Google, OpenAI and xAI fal jobs through shared validation and storage."

import asyncio
import json

import httpx
import pytest
from task_support import artifact_bytes, run_task

from gevanni.core import FalConfig, Job, JobValidationError, Session, default_registry
from gevanni.server import JobService, ResultAcknowledgement

FAL = next(provider for provider in default_registry().all() if provider.name == "fal")
ENDPOINTS = [
    ("fal-ai/gemini-3.1-flash-tts", {"prompt": "A friendly robot"}, None),
    ("fal-ai/gemini-tts", {"prompt": "A friendly robot"}, None),
    ("fal-ai/lyria2", {"prompt": "A friendly robot"}, "seed"),
    ("fal-ai/lyria3", {"prompt": "A friendly robot"}, None),
    ("fal-ai/lyria3/pro", {"prompt": "A friendly robot"}, None),
    ("fal-ai/veo3", {"prompt": "A friendly robot"}, "seed"),
    ("fal-ai/veo3.1", {"prompt": "A friendly robot"}, "seed"),
    (
        "fal-ai/veo3.1/extend-video",
        {"prompt": "A friendly robot", "video_url": "https://input.test/input.mp4"},
        "seed",
    ),
    ("fal-ai/veo3.1/fast", {"prompt": "A friendly robot"}, "seed"),
    (
        "fal-ai/veo3.1/fast/extend-video",
        {"prompt": "A friendly robot", "video_url": "https://input.test/input.mp4"},
        "seed",
    ),
    (
        "fal-ai/veo3.1/fast/first-last-frame-to-video",
        {
            "prompt": "A friendly robot",
            "first_frame_url": "https://input.test/input.png",
            "last_frame_url": "https://input.test/input.png",
        },
        "seed",
    ),
    (
        "fal-ai/veo3.1/fast/image-to-video",
        {"prompt": "A friendly robot", "image_url": "https://input.test/input.png"},
        "seed",
    ),
    (
        "fal-ai/veo3.1/fast/reference-to-video",
        {"prompt": "A friendly robot", "image_urls": ["https://input.test/input.png"]},
        None,
    ),
    (
        "fal-ai/veo3.1/first-last-frame-to-video",
        {
            "prompt": "A friendly robot",
            "first_frame_url": "https://input.test/input.png",
            "last_frame_url": "https://input.test/input.png",
        },
        "seed",
    ),
    (
        "fal-ai/veo3.1/image-to-video",
        {"prompt": "A friendly robot", "image_url": "https://input.test/input.png"},
        "seed",
    ),
    ("fal-ai/veo3.1/lite", {"prompt": "A friendly robot"}, "seed"),
    (
        "fal-ai/veo3.1/lite/first-last-frame-to-video",
        {
            "prompt": "A friendly robot",
            "first_frame_url": "https://input.test/input.png",
            "last_frame_url": "https://input.test/input.png",
        },
        "seed",
    ),
    (
        "fal-ai/veo3.1/lite/image-to-video",
        {"prompt": "A friendly robot", "image_url": "https://input.test/input.png"},
        "seed",
    ),
    (
        "fal-ai/veo3.1/reference-to-video",
        {"prompt": "A friendly robot", "image_urls": ["https://input.test/input.png"]},
        None,
    ),
    ("fal-ai/veo3/fast", {"prompt": "A friendly robot"}, "seed"),
    (
        "fal-ai/veo3/fast/image-to-video",
        {"prompt": "A friendly robot", "image_url": "https://input.test/input.png"},
        "seed",
    ),
    (
        "fal-ai/veo3/image-to-video",
        {"prompt": "A friendly robot", "image_url": "https://input.test/input.png"},
        "seed",
    ),
    ("google/gemini-3.8-flash-lite-tts", {"prompt": "A friendly robot"}, None),
    ("google/gemini-3.8-flash-tts", {"prompt": "A friendly robot"}, None),
    ("google/gemini-omni-flash", {"prompt": "A friendly robot"}, None),
    (
        "google/gemini-omni-flash/edit",
        {"prompt": "A friendly robot", "video_url": "https://input.test/input.mp4"},
        None,
    ),
    (
        "google/gemini-omni-flash/image-to-video",
        {"prompt": "A friendly robot", "image_url": "https://input.test/input.png"},
        None,
    ),
    (
        "google/gemini-omni-flash/reference-to-video",
        {"prompt": "A friendly robot", "image_urls": ["https://input.test/input.png"]},
        None,
    ),
    (
        "google/gemini-omni-flash/v1.1/edit",
        {"prompt": "A friendly robot", "video_url": "https://input.test/input.mp4"},
        None,
    ),
    (
        "google/gemini-omni-flash/v1.1/image-to-video",
        {"prompt": "A friendly robot", "image_url": "https://input.test/input.png"},
        None,
    ),
    ("google/gemini-omni-flash/v1.1/reference-to-video", {"prompt": "A friendly robot"}, None),
    ("google/gemini-omni-flash/v1.1/text-to-video", {"prompt": "A friendly robot"}, None),
    (
        "google/gemini-omni-flash/v1.2/edit",
        {"prompt": "A friendly robot", "video_url": "https://input.test/input.mp4"},
        None,
    ),
    (
        "google/gemini-omni-flash/v1.2/extend",
        {"prompt": "A friendly robot", "video_url": "https://input.test/input.mp4"},
        None,
    ),
    (
        "google/gemini-omni-flash/v1.2/image-to-video",
        {"prompt": "A friendly robot", "image_url": "https://input.test/input.png"},
        None,
    ),
    ("google/gemini-omni-flash/v1.2/reference-to-video", {"prompt": "A friendly robot"}, None),
    ("google/gemini-omni-flash/v1.2/text-to-video", {"prompt": "A friendly robot"}, None),
    ("google/gemini-omni-flash/v1.2/upscale", {"video_url": "https://input.test/input.mp4"}, None),
    ("google/lyria-3.5", {"prompt": "A friendly robot"}, None),
    ("openai/gpt-image-2", {"prompt": "A friendly robot"}, None),
    (
        "openai/gpt-image-2.5/flare/edit",
        {"prompt": "A friendly robot", "image_urls": ["https://input.test/input.png"]},
        None,
    ),
    ("openai/gpt-image-2.5/flare/text-to-image", {"prompt": "A friendly robot"}, None),
    (
        "openai/gpt-image-2.5/sunburst/edit",
        {"prompt": "A friendly robot", "image_urls": ["https://input.test/input.png"]},
        None,
    ),
    ("openai/gpt-image-2.5/sunburst/text-to-image", {"prompt": "A friendly robot"}, None),
    (
        "openai/gpt-image-2.6/flare/edit",
        {"prompt": "A friendly robot", "image_urls": ["https://input.test/input.png"]},
        None,
    ),
    ("openai/gpt-image-2.6/flare/text-to-image", {"prompt": "A friendly robot"}, None),
    (
        "openai/gpt-image-2.6/sunburst/edit",
        {"prompt": "A friendly robot", "image_urls": ["https://input.test/input.png"]},
        None,
    ),
    ("openai/gpt-image-2.6/sunburst/text-to-image", {"prompt": "A friendly robot"}, None),
    (
        "openai/gpt-image-2/edit",
        {"prompt": "A friendly robot", "image_urls": ["https://input.test/input.png"]},
        None,
    ),
    (
        "xai/grok-imagine-image/v2.0/edit",
        {"prompt": "A friendly robot", "image_urls": ["https://input.test/input.png"]},
        None,
    ),
    ("xai/grok-imagine-image/v2.0/text-to-image", {"prompt": "A friendly robot"}, None),
    (
        "xai/grok-imagine-video/v1.5/image-to-video",
        {"prompt": "A friendly robot", "image_url": "https://input.test/input.png"},
        None,
    ),
    (
        "xai/grok-imagine-video/v1.5/lite/image-to-video",
        {"prompt": "A friendly robot", "image_url": "https://input.test/input.png"},
        None,
    ),
    ("xai/grok-imagine-video/v1.5/lite/text-to-video", {"prompt": "A friendly robot"}, None),
    (
        "xai/grok-imagine-video/v1.5/reference-to-video",
        {"prompt": "A friendly robot", "reference_image_urls": ["https://input.test/input.png"]},
        None,
    ),
    ("xai/grok-imagine-video/v1.5/text-to-video", {"prompt": "A friendly robot"}, None),
]


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(("app_id", "parameters", "seed_field"), ENDPOINTS)
def test_migrated_endpoint_schemas_and_validation(monkeypatch, app_id, parameters, seed_field):
    """Each registered model preserves its seed policy and rejects unknown fields."""
    monkeypatch.delenv("FAL_KEY", raising=False)

    def unexpected_request(request):
        pytest.fail(f"Local validation sent {request.method} {request.url}")

    model = FAL.model_for(app_id)
    assert model.seed_field == seed_field
    assert "app_id" not in model.model_json_schema()["properties"]
    session = Session("fal", transport=httpx.MockTransport(unexpected_request))
    assert session.validate(Job(app_id=app_id, parameters=parameters)).app_id == app_id
    with pytest.raises(JobValidationError) as error:
        session.validate(Job(app_id=app_id, parameters={**parameters, "unknown_parameter": True}))
    assert any(issue.location == ("unknown_parameter",) for issue in error.value.issues)


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.req("SP-GEVANNI-43")
@pytest.mark.req("SP-GEVANNI-102")
@pytest.mark.req("SP-GEVANNI-191")
@pytest.mark.parametrize(("app_id", "parameters", "seed_field"), ENDPOINTS)
def test_migrated_endpoints_send_parameters_to_the_requested_route(
    monkeypatch, app_id, parameters, seed_field
):
    """Each route receives the validated parameters and the seed retained by the task and record."""
    submissions = []
    received = []

    async def respond(_transport, request):
        assert request.url.host == "queue.test"
        if request.method == "POST":
            assert request.url.path == "/" + app_id
            submissions.append(json.loads(request.content))
            return httpx.Response(200, json={"request_id": "sample", "status": "COMPLETED"})
        return httpx.Response(200, json={"file": {"url": "data:application/octet-stream,result"}})

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", respond)

    async def sink(delivery):
        (artifact,) = delivery.artifacts
        received.append((delivery.record, b"".join([chunk async for chunk in artifact.chunks])))
        return ResultAcknowledgement()

    async def exercise():
        finished = asyncio.Event()
        config = FalConfig(api_key="test-key", base_url="https://queue.test")
        service = JobService(
            result_sink=sink,
            provider_config=lambda _: config,
            on_attempt=lambda event: finished.set() if event.phase == "finished" else None,
        )
        accepted = await service.submit("fal", {"app_id": app_id, "parameters": parameters})
        await asyncio.wait_for(finished.wait(), 5)
        (task,) = service.get_job(accepted.job_id).tasks
        assert task.status == "completed", task.failure
        assert task.result.reference.model == app_id
        ((record, data),) = received
        assert data == b"result"
        expected = FAL.validate(Job(app_id=app_id, parameters=parameters)).model_dump(
            exclude_none=True
        )
        if seed_field:
            seed = submissions[0][seed_field]
            assert type(seed) is int
            assert seed == task.seed == task.parameters[seed_field]
            assert seed == record["parameters"][seed_field] == record["results"][0]["seed"]
            expected[seed_field] = seed
        else:
            assert task.seed is None and "seed" not in submissions[0]
        assert submissions == [expected]
        assert "app_id" not in submissions[0]

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.req("SP-GEVANNI-45")
@pytest.mark.req("SP-GEVANNI-51")
@pytest.mark.parametrize(
    ("app_id", "parameters", "files", "suffixes"),
    [
        (
            "openai/gpt-image-2",
            {"num_images": 2},
            [{"url": "data:image/png,first"}, {"url": "data:image/png,second"}],
            [".png", ".png"],
        ),
        (
            "openai/gpt-image-2.6/flare/text-to-image",
            {"output_format": "svg"},
            [{"url": "https://cdn.test/result", "file_name": "result.svg"}],
            [".svg"],
        ),
        (
            "openai/gpt-image-2.6/sunburst/text-to-image",
            {"output_format": "gif"},
            [{"url": "data:image/gif,animation"}],
            [".gif"],
        ),
        ("fal-ai/gemini-tts", {}, [{"url": "data:audio/mpeg,speech"}], [".mp3"]),
        ("google/lyria-3.5", {}, [{"url": "data:audio/wav,music"}], [".wav"]),
        ("google/gemini-omni-flash", {}, [{"url": "data:video/mp4,video"}], [".mp4"]),
    ],
)
def test_media_outputs_and_image_batches_use_shared_storage(
    tmp_path, app_id, parameters, files, suffixes
):
    """Image batches, SVG, GIF, speech, music and video retain their bytes and extensions."""
    submissions = []

    def respond(request):
        if request.url.host == "cdn.test":
            return httpx.Response(200, content=b"<svg/>")
        if request.method == "POST":
            submissions.append(json.loads(request.content))
            return httpx.Response(200, json={"request_id": "media", "status": "COMPLETED"})
        return httpx.Response(200, json={"outputs": files})

    async def exercise():
        async with Session(
            "fal",
            config=FalConfig(api_key="test-key", base_url="https://queue.test"),
            transport=httpx.MockTransport(respond),
        ) as session:
            result = await run_task(
                session, Job(app_id=app_id, parameters={"prompt": "A friendly robot", **parameters})
            )
            assert len(submissions) == 1
            assert len(result.artifacts) == len(files)
            for batch, (artifact, _suffix) in enumerate(
                zip(result.artifacts, suffixes, strict=True), 1
            ):
                url = files[batch - 1]["url"]
                expected = b"<svg/>" if url.startswith("https:") else url.split(",", 1)[1].encode()
                assert await artifact_bytes(artifact) == expected
        assert submissions[0].get("num_images", 1) == parameters.get("num_images", 1)

    asyncio.run(exercise())
