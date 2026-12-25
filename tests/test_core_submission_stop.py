"""Provider submission stops at the HTTP boundary while acceptance remains observable."""

import asyncio

import httpx
import pytest
from google.auth.credentials import AnonymousCredentials

from gevanni.core import (
    APIError,
    FalConfig,
    GeminiConfig,
    GevanniError,
    HiggsfieldConfig,
    Job,
    LiteLLMConfig,
    OpenAIConfig,
    Session,
    TopazConfig,
    TransportError,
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


async def run_higgs(monkeypatch, failures, *, stop_at_wait=None):
    """Fail the listed generation POSTs, accept the next, and stop during the given wait."""
    stop = asyncio.Event()
    posts, waits, events = [], [], []
    receipt = {
        "request_id": "accepted",
        "status": "queued",
        "status_url": f"{URL}/requests/accepted/status",
    }

    async def sleep(delay):
        waits.append(delay)
        if len(waits) == stop_at_wait:
            stop.set()

    def respond(request):
        if request.method == "GET":
            images = [{"url": f"{URL}/bird.png"}]
            return httpx.Response(200, json=receipt | {"status": "completed", "images": images})
        posts.append((request.headers["Idempotency-Key"], request.content))
        if len(posts) > len(failures):
            return httpx.Response(200, json=receipt)
        failure = failures[len(posts) - 1]
        if isinstance(failure, int):
            return httpx.Response(failure)
        raise failure("failed", request=request)

    monkeypatch.setattr(asyncio, "sleep", sleep)
    result = error = None
    async with Session(
        "higgs",
        config=HiggsfieldConfig(api_key="fake:key", base_url=URL),
        transport=httpx.MockTransport(respond),
        poll_interval=0,
    ) as session:
        try:
            result = await session.run(
                Job(app_id="xai/grok-imagine-image-2.0", parameters={"prompt": "bird"}),
                stop=stop,
                on_event=events.append,
            )
        except GevanniError as failure:
            error = failure
    assert stop.is_set() == (stop_at_wait is not None)
    return result, error, posts, [event.kind for event in events]


def assert_failure(error, expected):
    if isinstance(expected, int):
        assert isinstance(error, APIError) and error.status_code == expected
    else:
        assert isinstance(error, TransportError) and error.kind == expected.__name__


@pytest.mark.req("SP-GEVANNI-102")
@pytest.mark.parametrize(
    "failures",
    [
        [httpx.ConnectError],
        [httpx.ConnectTimeout],
        [httpx.PoolTimeout],
        [httpx.ProxyError],
        [429],
        [503],
        [503, httpx.ConnectError],
    ],
)
def test_stop_while_waiting_to_repeat_an_unaccepted_generation_sends_nothing_more(
    monkeypatch, failures
):
    """No earlier request was accepted, so another would be a new generation."""
    result, error, posts, events = asyncio.run(
        run_higgs(monkeypatch, failures, stop_at_wait=len(failures))
    )
    assert len(posts) == len(failures)
    assert result is None
    assert_failure(error, failures[-1])
    assert events == ["finished"]


@pytest.mark.req("SP-GEVANNI-102")
@pytest.mark.parametrize(
    "failures",
    [
        [httpx.ReadTimeout],
        [httpx.ReadError],
        [httpx.WriteError],
        [httpx.RemoteProtocolError],
        [500],
        [httpx.ReadTimeout, 503],
        [503, httpx.ReadTimeout],
    ],
)
def test_stop_still_recovers_the_id_of_a_generation_that_may_have_been_accepted(
    monkeypatch, failures
):
    """If any earlier request may have been accepted, the same key recovers its ID."""
    result, error, posts, events = asyncio.run(
        run_higgs(monkeypatch, failures, stop_at_wait=len(failures))
    )
    assert error is None
    assert len(posts) == len(failures) + 1
    assert len(set(posts)) == 1
    assert (result.status, result.request_id) == ("completed", "accepted")
    assert events == ["accepted", "submitted", "finished"]


@pytest.mark.req("SP-GEVANNI-53")
@pytest.mark.parametrize("failures", [[503, httpx.ConnectError], [httpx.ConnectError, 429, 503]])
def test_unused_stop_leaves_generation_retries_unchanged(monkeypatch, failures):
    """A generation is sent at most three times, always with the same key and body."""
    result, error, posts, _ = asyncio.run(run_higgs(monkeypatch, failures))
    assert len(posts) == 3
    assert len(set(posts)) == 1
    if len(failures) == 3:
        assert_failure(error, failures[-1])
    else:
        assert result.request_id == "accepted"


@pytest.mark.req("SP-GEVANNI-102")
def test_stop_while_waiting_to_repeat_an_input_upload_leaves_the_generation_unsent(
    monkeypatch, tmp_path
):
    """A refused upload before the generation ends as not submitted, not as a failure."""
    source = tmp_path / "input.png"
    source.write_bytes(b"image")
    stop = asyncio.Event()
    requests = []

    async def sleep(delay):
        stop.set()

    def respond(request):
        requests.append((request.method, request.url.path))
        if request.url.path == "/storage/upload/initiate":
            return httpx.Response(200, json={"upload_url": f"{URL}/input", "file_url": URL})
        return httpx.Response(503)

    monkeypatch.setattr(asyncio, "sleep", sleep)

    async def exercise():
        async with Session(
            "fal",
            config=FalConfig(api_key="fake", base_url=URL, upload_base_url=URL),
            transport=httpx.MockTransport(respond),
        ) as session:
            parameters = {"prompt": "bird", "image_urls": [str(source)]}
            return await session.run(
                Job(app_id="alibaba/qwen-image-3/edit", parameters=parameters), stop=stop
            )

    result = asyncio.run(exercise())
    assert stop.is_set()
    assert result.status == "not_submitted"
    assert requests == [
        ("POST", "/storage/auth/token"),
        ("POST", "/storage/upload/initiate"),
        ("PUT", "/input"),
    ]


@pytest.mark.req("SP-GEVANNI-102")
def test_stop_while_waiting_to_repeat_an_upload_for_an_accepted_generation_lets_it_finish(
    monkeypatch, tmp_path
):
    """Topaz accepted the generation, so a refused input upload is still repeated."""
    from test_topaz import video_parameters

    source = tmp_path / "input.mp4"
    source.write_bytes(b"input video")
    stop = asyncio.Event()
    uploads = []

    async def sleep(delay):
        stop.set()

    def respond(request):
        if request.url.path == "/video/":
            return httpx.Response(200, json={"requestId": "accepted"})
        if request.url.path.endswith("/accept"):
            return httpx.Response(200, json={"urls": [f"{URL}/input"]})
        if request.method == "PUT":
            uploads.append(request.content)
            if len(uploads) == 1:
                return httpx.Response(503)
            return httpx.Response(200, headers={"ETag": '"part"'})
        if request.url.path.endswith("/complete-upload/"):
            return httpx.Response(204)
        return httpx.Response(200, json={"status": "failed"})

    monkeypatch.setattr(asyncio, "sleep", sleep)

    async def exercise():
        async with Session(
            "topaz",
            config=TopazConfig(api_key="fake", base_url=URL),
            transport=httpx.MockTransport(respond),
            poll_interval=0,
        ) as session:
            return await session.run(
                Job(app_id="topaz/proteus", parameters=video_parameters(source)), stop=stop
            )

    result = asyncio.run(exercise())
    assert stop.is_set()
    assert uploads == [source.read_bytes()] * 2
    assert (result.status, result.request_id) == ("failed", "accepted")
