"""Provider submission stops at the HTTP boundary while acceptance remains observable."""

import asyncio

import httpx
import pytest
from google.auth.credentials import AnonymousCredentials

from gevanni.core import (
    FalConfig,
    GeminiConfig,
    Job,
    LiteLLMConfig,
    OpenAIConfig,
    Session,
    TopazConfig,
    VertexAIConfig,
)

URL = "https://provider.test"


@pytest.mark.req("SP-GEVANNI-46")
@pytest.mark.req("SP-GEVANNI-102")
@pytest.mark.parametrize(
    ("provider", "config", "model"),
    [
        ("fal", FalConfig(api_key="fake", base_url=URL), "alibaba/qwen-image-3/text-to-image"),
        ("gemini", GeminiConfig(api_key="fake", base_url=URL), "gemini-nano-banana-2.1"),
        ("litellm", LiteLLMConfig(api_key="fake", base_url=URL), "gemini-omni-1.2-flash"),
        ("litellm", LiteLLMConfig(api_key="fake", base_url=URL), "gpt-image-2"),
        ("openai", OpenAIConfig(api_key="fake", base_url=URL), "gpt-image-2"),
        ("topaz", TopazConfig(api_key="fake", base_url=URL), "topaz/bloom-2"),
        (
            "vertex-ai",
            VertexAIConfig("test", "global", URL, AnonymousCredentials()),
            "gemini-nano-banana-2.1",
        ),
        (
            "vertex-ai",
            VertexAIConfig("test", "global", URL, AnonymousCredentials()),
            "lyria-002",
        ),
        (
            "vertex-ai",
            VertexAIConfig("test", "global", URL, AnonymousCredentials()),
            "lyria-3-pro-preview",
        ),
    ],
)
def test_stop_set_before_generation_sends_no_request(provider, config, model, tmp_path):
    """The provider is never contacted and the result carries no provider request ID."""

    def forbid_request(_):
        pytest.fail("A stopped generation contacted the provider")

    async def exercise():
        stop = asyncio.Event()
        stop.set()
        events = []
        parameters = {"prompt": "bird"}
        if provider == "topaz":
            source = tmp_path / "source.png"
            source.write_bytes(b"image")
            parameters = {"source_path": str(source)}
        async with Session(
            provider, config=config, transport=httpx.MockTransport(forbid_request)
        ) as session:
            result = await session.run(
                Job(app_id=model, parameters=parameters), stop=stop, on_event=events.append
            )
        assert result.status == "not_submitted"
        assert result.request_id is None
        assert [event.kind for event in events] == ["finished"]

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-46")
@pytest.mark.req("SP-GEVANNI-67")
@pytest.mark.req("SP-GEVANNI-102")
@pytest.mark.parametrize("provider", ["fal", "gemini", "litellm", "openai", "vertex-ai"])
def test_stop_after_send_preserves_acceptance_and_the_provider_reference(provider):
    """Once a generation request begins, its receipt still reaches the caller."""

    async def exercise():
        stop = asyncio.Event()
        events = []
        fal = provider == "fal"

        def respond(request):
            if request.method == "POST":
                stop.set()
            if fal:
                if request.method == "POST":
                    return httpx.Response(
                        200, json={"request_id": "accepted", "status": "IN_QUEUE"}
                    )
                if request.url.path.endswith("/status"):
                    return httpx.Response(200, json={"status": "COMPLETED"})
                return httpx.Response(200, json={"text": "bird"})
            if provider == "openai":
                return httpx.Response(200, json={"id": "accepted", "status": "completed"})
            return httpx.Response(
                200,
                json={
                    "id": "accepted",
                    "status": "completed",
                    "steps": [
                        {"type": "model_output", "content": [{"type": "text", "text": "bird"}]}
                    ],
                },
            )

        config, model = {
            "fal": (FalConfig(api_key="fake", base_url=URL), "alibaba/qwen-image-3/text-to-image"),
            "gemini": (GeminiConfig(api_key="fake", base_url=URL), "gemini-nano-banana-2.1"),
            "litellm": (LiteLLMConfig(api_key="fake", base_url=URL), "gemini-omni-1.2-flash"),
            "openai": (OpenAIConfig(api_key="fake", base_url=URL), "gpt-6.2-astra"),
            "vertex-ai": (
                VertexAIConfig("test", "global", URL, AnonymousCredentials()),
                "gemini-omni-1.2-flash",
            ),
        }[provider]
        async with Session(
            provider, config=config, transport=httpx.MockTransport(respond), poll_interval=0
        ) as session:
            result = await session.run(
                Job(
                    app_id=model, parameters={"input" if provider == "openai" else "prompt": "bird"}
                ),
                stop=stop,
                on_event=events.append,
            )
        assert stop.is_set()
        assert result.status == "completed"
        assert result.reference.request_id == "accepted"
        assert [event.kind for event in events] == ["accepted", "submitted", "finished"]
        assert events[0].result.reference == result.reference

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-67")
@pytest.mark.req("SP-GEVANNI-102")
@pytest.mark.req("SP-GEVANNI-109")
def test_topaz_stop_after_initial_submission_preserves_its_reference_and_upload(tmp_path):
    """After Topaz accepts a video job, its upload and submission events can finish."""
    from test_topaz import video_parameters

    source = tmp_path / "input.mp4"
    source.write_bytes(b"input video")

    async def exercise():
        stop = asyncio.Event()
        events = []
        uploaded = []

        def respond(request):
            if request.url.path == "/video/":
                stop.set()
                return httpx.Response(200, json={"requestId": "accepted"})
            if request.url.path.endswith("/accept"):
                return httpx.Response(200, json={"urls": ["https://provider.test/input"]})
            if request.method == "PUT":
                uploaded.append(request.content)
                return httpx.Response(200, headers={"ETag": '"part"'})
            if request.url.path.endswith("/complete-upload/"):
                return httpx.Response(204)
            assert request.url.path.endswith("/status")
            return httpx.Response(200, json={"status": "failed"})

        async with Session(
            "topaz",
            config=TopazConfig(api_key="fake", base_url=URL),
            transport=httpx.MockTransport(respond),
            poll_interval=0,
        ) as session:
            result = await session.run(
                Job(app_id="topaz/proteus", parameters=video_parameters(source)),
                stop=stop,
                on_event=events.append,
            )
        assert uploaded == [source.read_bytes()]
        assert result.status == "failed" and result.request_id == "accepted"
        assert [event.kind for event in events] == ["accepted", "submitted", "finished"]
        assert events[0].result.reference.request_id == "accepted"

    asyncio.run(exercise())
