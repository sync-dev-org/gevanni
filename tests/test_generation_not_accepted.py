"""A failed generation tells whether the provider is known not to have accepted it."""

import asyncio

import httpx
import pytest
from google.auth.credentials import AnonymousCredentials
from google.auth.exceptions import RefreshError

from gevanni.core import (
    AcceptedInteractionError,
    FalConfig,
    GeminiConfig,
    GevanniError,
    HiggsfieldConfig,
    Job,
    LiteLLMConfig,
    OpenAIConfig,
    RunwayConfig,
    Session,
    TopazConfig,
    VertexAIConfig,
    default_registry,
)

URL = "https://provider.test"
FAL = ("fal", "alibaba/qwen-image-3/text-to-image", {"prompt": "bird"})
FAL_EDIT = ("fal", "alibaba/qwen-image-3/edit", {"prompt": "bird", "image_urls": ["input.png"]})
HIGGS = ("higgs", "xai/grok-imagine-image-2.0", {"prompt": "bird"})
CONFIGS = {
    "fal": FalConfig(api_key="fake", base_url=URL, upload_base_url=URL),
    "gemini": GeminiConfig(api_key="fake", base_url=URL),
    "higgs": HiggsfieldConfig(api_key="fake:key", base_url=URL),
    "litellm": LiteLLMConfig(api_key="fake", base_url=URL),
    "openai": OpenAIConfig(api_key="fake", base_url=URL),
    "runway": RunwayConfig(api_key="fake", base_url=URL),
    "topaz": TopazConfig(api_key="fake", base_url=URL),
    "vertex-ai": VertexAIConfig("test", "global", URL, AnonymousCredentials()),
}
# One job for each place where an adapter sends a generation request.
GENERATIONS = [
    FAL,
    HIGGS,
    ("gemini", "gemini-nano-banana-2.1", {"prompt": "bird"}),
    ("litellm", "gemini-omni-1.2-flash", {"prompt": "bird"}),
    ("litellm", "gpt-image-2", {"prompt": "bird"}),
    ("openai", "gpt-image-2", {"prompt": "bird"}),
    ("openai", "gpt-transcribe", {"file": "input.wav"}),
    ("runway", "text_to_image/gen4_image", {"promptText": "bird", "ratio": "1920:1080"}),
    ("topaz", "topaz/bloom-2", {"source_url": f"{URL}/input.png"}),
    ("topaz", "topaz/bloom-2", {"source_path": "input.png"}),
    (
        "topaz",
        "topaz/proteus",
        {
            "source_path": "input.mp4",
            "source_container": "mp4",
            "source_size": 5,
            "frame_count": 24,
            "frame_rate": 24,
            "duration": 1,
            "input_width": 32,
            "input_height": 24,
            "output_width": 64,
            "output_height": 48,
        },
    ),
    ("vertex-ai", "gemini-nano-banana-2.1", {"prompt": "bird"}),
    ("vertex-ai", "gemini-3.8-flash-tts", {"prompt": "bird", "voice": "Kore"}),
    ("vertex-ai", "lyria-002", {"prompt": "bird"}),
    ("vertex-ai", "lyria-3-pro-preview", {"prompt": "bird"}),
]


class UnavailableCredentials(AnonymousCredentials):
    def before_request(self, *args):
        raise RefreshError("no token")


def answer(step, request):
    """Return the given status or response, or fail with the given transport error."""
    if isinstance(step, httpx.Response):
        return step
    if isinstance(step, int):
        return httpx.Response(step, json={"detail": "failed"})
    raise step("failed", request=request)


@pytest.fixture
def fail(monkeypatch, tmp_path):
    """Run one job to its failure, and check that the finished event reports the same value."""

    async def sleep(delay):
        pass

    monkeypatch.setattr(asyncio, "sleep", sleep)
    for name in ("input.png", "input.mp4", "input.wav"):
        (tmp_path / name).write_bytes(b"input")

    def run(generation, respond, *, config=None):
        provider, model, parameters = generation
        events = []

        async def exercise():
            async with Session(
                provider,
                config=config or CONFIGS[provider],
                transport=httpx.MockTransport(respond),
                poll_interval=0,
            ) as session:
                job = Job.from_mapping(
                    {"app_id": model, "parameters": parameters}, base_dir=tmp_path
                )
                await session.run(job, on_event=events.append)

        with pytest.raises(GevanniError) as caught:
            asyncio.run(exercise())
        for event in events:
            if event.kind == "finished":
                assert type(event.error) is type(caught.value)
                assert event.error.generation_not_accepted is caught.value.generation_not_accepted
        return caught.value, [event.kind for event in events]

    return run


@pytest.mark.req("SP-GEVANNI-230")
@pytest.mark.parametrize(
    ("step", "not_accepted"),
    [
        *((status, True) for status in (400, 401, 402, 403, 404, 413, 415, 422, 423, 429)),
        *((status, False) for status in (304, 408, 409, 499, 500, 502, 503, 504)),
        (httpx.ConnectError, True),
        (httpx.ConnectTimeout, True),
        (httpx.PoolTimeout, True),
        (httpx.ProxyError, True),
        (httpx.ReadTimeout, False),
        (httpx.WriteTimeout, False),
        (httpx.ReadError, False),
        (httpx.WriteError, False),
        (httpx.RemoteProtocolError, False),
        pytest.param(httpx.Response(200, content=b"not json"), False, id="unreadable-success"),
        pytest.param(
            httpx.Response(307, headers={"Location": f"{URL}/other"}), False, id="redirect"
        ),
    ],
)
def test_only_a_refused_or_undelivered_request_is_known_not_to_be_accepted(
    fail, step, not_accepted
):
    """A status or transport failure that leaves the acceptance open is not reported as known."""
    error, events = fail(FAL, lambda request: answer(step, request))
    assert error.generation_not_accepted is not_accepted
    assert events == ["finished"]


@pytest.mark.req("SP-GEVANNI-230")
@pytest.mark.parametrize("generation", GENERATIONS, ids=lambda value: f"{value[0]}-{value[1]}")
def test_every_generation_request_separates_a_lost_answer_from_a_failed_connection(
    fail, generation
):
    """A provider may hold a generation after a read timeout, but not without a connection."""
    error, _ = fail(generation, lambda request: answer(httpx.ReadTimeout, request))
    assert error.generation_not_accepted is False
    error, _ = fail(generation, lambda request: answer(httpx.ConnectError, request))
    assert error.generation_not_accepted is True


@pytest.mark.req("SP-GEVANNI-230")
def test_the_generation_requests_above_cover_every_registered_provider():
    """A provider added to the catalog needs its generation requests in the list above."""
    assert {provider for provider, _, _ in GENERATIONS} == {
        provider.name for provider in default_registry().all()
    }


@pytest.mark.req("SP-GEVANNI-230")
@pytest.mark.parametrize("step", [httpx.ReadTimeout, 500, 401])
def test_a_failed_input_upload_is_known_not_to_be_accepted(fail, step):
    """The upload fails before any generation request, whatever its own failure means."""
    paths = []

    def respond(request):
        paths.append(request.url.path)
        return answer(step, request)

    error, events = fail(FAL_EDIT, respond)
    assert error.generation_not_accepted is True
    assert events == ["finished"]
    assert paths and all(path.startswith("/storage/") for path in paths)


@pytest.mark.req("SP-GEVANNI-230")
@pytest.mark.parametrize("failure", ["authentication", "configuration", "validation"])
def test_a_job_that_fails_before_sending_is_known_not_to_be_accepted(fail, monkeypatch, failure):
    """Missing credentials and invalid parameters send nothing to the provider."""
    monkeypatch.delenv("FAL_KEY", raising=False)
    generation, config = {
        "authentication": (
            ("vertex-ai", "gemini-nano-banana-2.1", {"prompt": "bird"}),
            VertexAIConfig("test", "global", URL, UnavailableCredentials()),
        ),
        "configuration": (FAL, FalConfig(base_url=URL)),
        "validation": (("fal", FAL[1], {"prompt": 3}), None),
    }[failure]

    def forbid_request(_):
        pytest.fail("The failed job contacted the provider")

    error, _ = fail(generation, forbid_request, config=config)
    assert error.generation_not_accepted is True


@pytest.mark.req("SP-GEVANNI-208")
@pytest.mark.req("SP-GEVANNI-230")
@pytest.mark.parametrize(
    ("steps", "not_accepted"),
    [
        ([httpx.ConnectError] * 3, True),
        ([429] * 3, True),
        ([503] * 3, True),
        ([httpx.ConnectError, 422], True),
        ([httpx.ReadTimeout, httpx.ConnectError, httpx.ConnectError], False),
        ([httpx.ReadTimeout, 422], False),
        ([500, 429, 429], False),
    ],
)
def test_one_possibly_accepted_attempt_leaves_a_repeated_generation_unknown(
    fail, steps, not_accepted
):
    """Higgsfield refuses with 503 before acceptance, and every attempt counts, not the last."""
    remaining = list(steps)
    error, events = fail(HIGGS, lambda request: answer(remaining.pop(0), request))
    assert not remaining
    assert error.generation_not_accepted is not_accepted
    assert events == ["finished"]


@pytest.mark.req("SP-GEVANNI-78")
@pytest.mark.req("SP-GEVANNI-230")
@pytest.mark.parametrize(
    "generation",
    [
        ("openai", "gpt-image-2", {"prompt": "bird"}),
        ("openai", "gpt-image-2/edit", {"prompt": "bird", "image": "input.png"}),
    ],
    ids=["generation", "edit"],
)
@pytest.mark.parametrize(
    ("error", "not_accepted"),
    [
        ({"moderation_details": {"moderation_stage": "output"}}, False),
        ({"moderation_details": {"moderation_stage": "unknown"}}, False),
        ({"moderation_details": {}}, False),
        ({"moderation_details": "output"}, False),
        ({}, False),
        ({"moderation_details": {"moderation_stage": "input"}}, True),
        ({"code": "invalid_value"}, True),
    ],
    ids=["output", "unknown", "no_stage", "wrong_shape", "no_details", "input", "other_400"],
)
def test_openai_moderation_may_block_an_image_that_was_already_generated(
    fail, generation, error, not_accepted
):
    """Only a block that OpenAI traces to the input proves that no image was generated."""
    body = {"error": {"code": "moderation_blocked", "message": "Blocked", **error}}
    failure, _ = fail(generation, lambda request: httpx.Response(400, json=body))
    assert (failure.status_code, failure.code) == (400, body["error"]["code"])
    assert failure.generation_not_accepted is not_accepted


@pytest.mark.req("SP-GEVANNI-152")
@pytest.mark.req("SP-GEVANNI-230")
@pytest.mark.parametrize("model", ["gpt-image-2", "gemini-omni-1.2-flash"])
@pytest.mark.parametrize(
    ("status", "not_accepted"), [(400, False), (401, True), (403, True), (429, True)]
)
def test_a_litellm_400_may_follow_a_generation(fail, model, status, not_accepted):
    """litellm also reports a moderation block of a finished output as a plain 400."""
    error, _ = fail(("litellm", model, {"prompt": "bird"}), lambda request: answer(status, request))
    assert error.generation_not_accepted is not_accepted


@pytest.mark.req("SP-GEVANNI-230")
def test_a_refused_status_request_does_not_undo_the_acceptance(fail):
    """After acceptance, neither the failure nor its cause reports an unaccepted generation."""

    def respond(request):
        if request.method == "POST":
            return httpx.Response(200, json={"request_id": "accepted", "status": "queued"})
        return httpx.Response(401)

    error, events = fail(HIGGS, respond)
    assert isinstance(error, AcceptedInteractionError) and error.request_id == "accepted"
    assert error.cause.status_code == 401
    assert error.generation_not_accepted is False
    assert error.cause.generation_not_accepted is False
    assert events == ["accepted", "submitted", "finished"]
