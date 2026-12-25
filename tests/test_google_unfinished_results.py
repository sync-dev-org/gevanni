"""Google generations that a provider refuses, truncates or fails keep their state and reason."""

import asyncio
import base64
import json

import httpx
import pytest
from google.auth.credentials import AnonymousCredentials
from task_support import artifact_bytes

from gevanni.core import (
    AcceptedInteractionError,
    APIError,
    GeminiConfig,
    InteractionReference,
    Job,
    LiteLLMConfig,
    Session,
    VertexAIConfig,
)

CONFIGS = {
    "gemini": GeminiConfig(api_key="synthetic-key", base_url="https://provider.test"),
    "vertex-ai": VertexAIConfig(
        project="test-project",
        location="global",
        base_url="https://provider.test",
        credentials=AnonymousCredentials(),
    ),
    "litellm": LiteLLMConfig(api_key="synthetic-key", base_url="https://provider.test"),
}
IMAGE_MODEL = "gemini-nano-banana-2.1"
SPEECH_MODEL = "gemini-3.8-flash-tts"
VIDEO_MODEL = "gemini-omni-1.2-flash"
USAGE = {"promptTokenCount": 5}


def exercise(provider, response, operation):
    async def run():
        async with Session(
            provider,
            config=CONFIGS[provider],
            transport=httpx.MockTransport(lambda request: response),
            poll_interval=0,
        ) as session:
            return await operation(session)

    return asyncio.run(run())


def generate(provider, model, response):
    job = Job(app_id=model, parameters={"prompt": "Create"})
    return exercise(provider, response, lambda session: session.run(job))


def generate_content(payload, model=IMAGE_MODEL):
    return generate("vertex-ai", model, httpx.Response(200, json=payload))


def inline(mime_type, data):
    return {"inlineData": {"mimeType": mime_type, "data": base64.b64encode(data).decode()}}


@pytest.mark.req("SP-GEVANNI-46")
@pytest.mark.req("SP-GEVANNI-49")
@pytest.mark.parametrize("model", [IMAGE_MODEL, SPEECH_MODEL])
@pytest.mark.parametrize(
    "reason",
    [
        "SAFETY",
        "OTHER",
        "BLOCKLIST",
        "PROHIBITED_CONTENT",
        "MODEL_ARMOR",
        "IMAGE_SAFETY",
        "JAILBREAK",
    ],
)
def test_agent_platform_blocked_prompt_is_rejected_with_the_provider_reason(model, reason):
    """A prompt Agent Platform blocks is a rejected result that keeps the block reason.

    The values are PromptFeedback.BlockedReason in
    https://docs.cloud.google.com/gemini-enterprise-agent-platform/reference/rest/v1/GenerateContentResponse
    (fetched 2026-12-25), whose prompt feedback exists only when content violations
    left no candidates.
    """
    feedback = {"blockReason": reason, "blockReasonMessage": "The prompt was blocked."}

    result = generate_content({"promptFeedback": feedback, "usageMetadata": USAGE}, model)

    assert (result.status, result.provider_status) == ("rejected", reason)
    assert result.metadata["promptFeedback"] == feedback
    assert result.metadata["usageMetadata"] == USAGE
    assert result.artifacts == ()


@pytest.mark.req("SP-GEVANNI-46")
@pytest.mark.req("SP-GEVANNI-49")
@pytest.mark.parametrize("model", [IMAGE_MODEL, SPEECH_MODEL])
@pytest.mark.parametrize(
    "reason,status",
    [
        ("SAFETY", "rejected"),
        ("RECITATION", "rejected"),
        ("BLOCKLIST", "rejected"),
        ("PROHIBITED_CONTENT", "rejected"),
        ("SPII", "rejected"),
        ("MODEL_ARMOR", "rejected"),
        ("IMAGE_SAFETY", "rejected"),
        ("IMAGE_PROHIBITED_CONTENT", "rejected"),
        ("IMAGE_RECITATION", "rejected"),
        ("MAX_TOKENS", "incomplete"),
        ("CONTINUATION", "incomplete"),
    ],
)
def test_agent_platform_finish_reason_decides_the_state_of_a_result_without_media(
    model, reason, status
):
    """Refused output is rejected, truncated output is incomplete, and both keep the reason.

    The values are Candidate.FinishReason in
    https://docs.cloud.google.com/gemini-enterprise-agent-platform/reference/rest/v1/GenerateContentResponse
    (fetched 2026-12-25). It describes the first nine as content that violates a policy,
    is blocked or is recited, and the last two as reaching a token limit.
    """
    candidate = {"content": {}, "finishReason": reason, "finishMessage": "Generation stopped."}

    result = generate_content({"candidates": [candidate], "usageMetadata": USAGE}, model)

    assert (result.status, result.provider_status) == (status, reason)
    assert result.metadata["candidates"] == [candidate]
    assert result.metadata["usageMetadata"] == USAGE
    assert result.artifacts == ()


@pytest.mark.req("SP-GEVANNI-46")
@pytest.mark.req("SP-GEVANNI-49")
@pytest.mark.parametrize(
    "content",
    [
        {},
        {"content": None},
        {"content": {"role": "model"}},
        {"content": {"role": "model", "parts": None}},
        {"content": {"parts": [{"text": "I can't create that image."}]}},
    ],
    ids=["absent", "null", "no-parts", "null-parts", "explanation"],
)
def test_agent_platform_refusal_is_read_whatever_content_accompanies_it(content):
    """A refused image without content, or with only an explanation, is a rejected result.

    SAFETY's content is empty when filters block the output, according to
    https://docs.cloud.google.com/gemini-enterprise-agent-platform/reference/rest/v1/GenerateContentResponse
    (fetched 2026-12-25).
    """
    candidate = {**content, "finishReason": "SAFETY"}

    result = generate_content({"candidates": [candidate]})

    assert (result.status, result.provider_status) == ("rejected", "SAFETY")
    assert result.metadata["candidates"] == [candidate]
    assert result.artifacts == ()


@pytest.mark.req("SP-GEVANNI-46")
@pytest.mark.parametrize("model", [IMAGE_MODEL, SPEECH_MODEL])
def test_agent_platform_token_limit_keeps_explanation_as_metadata(model):
    """A token limit with only an explanation leaves the result incomplete without media."""
    candidate = {
        "content": {"parts": [{"text": "The generation reached the token limit."}]},
        "finishReason": "MAX_TOKENS",
    }

    result = generate_content({"candidates": [candidate]}, model)

    assert (result.status, result.provider_status) == ("incomplete", "MAX_TOKENS")
    assert result.metadata["candidates"] == [candidate]
    assert result.artifacts == ()


@pytest.mark.req("SP-GEVANNI-46")
@pytest.mark.req("SP-GEVANNI-49")
@pytest.mark.req("SP-GEVANNI-75")
def test_agent_platform_missing_image_failure_keeps_the_provider_reason():
    """A completion with no output fails after acceptance and still tells why it has none.

    NO_IMAGE means that the model was expected to generate an image but did not, according to
    https://docs.cloud.google.com/gemini-enterprise-agent-platform/reference/rest/v1/GenerateContentResponse
    (fetched 2026-12-25). That is neither a refusal nor a truncation.
    """
    candidate = {"content": None, "finishReason": "NO_IMAGE"}

    with pytest.raises(AcceptedInteractionError) as caught:
        generate_content({"candidates": [candidate]})

    assert caught.value.status == "completed"
    assert caught.value.result.provider_status == "NO_IMAGE"
    assert caught.value.result.metadata["candidates"] == [candidate]


@pytest.mark.req("SP-GEVANNI-46")
@pytest.mark.req("SP-GEVANNI-49")
@pytest.mark.parametrize(
    "model,mime_type", [(IMAGE_MODEL, "image/png"), (SPEECH_MODEL, "audio/wav")]
)
@pytest.mark.parametrize(
    "reason,status",
    [
        ("SAFETY", "incomplete"),
        ("RECITATION", "incomplete"),
        ("BLOCKLIST", "incomplete"),
        ("PROHIBITED_CONTENT", "incomplete"),
        ("SPII", "incomplete"),
        ("MODEL_ARMOR", "incomplete"),
        ("IMAGE_SAFETY", "incomplete"),
        ("IMAGE_PROHIBITED_CONTENT", "incomplete"),
        ("IMAGE_RECITATION", "incomplete"),
        ("MAX_TOKENS", "incomplete"),
        ("CONTINUATION", "incomplete"),
        ("STOP", "completed"),
        ("OTHER", "completed"),
        ("MALFORMED_RESPONSE", "completed"),
    ],
)
def test_agent_platform_delivers_media_and_reports_early_stops(model, mime_type, reason, status):
    """Images and audio survive early stops, with the result state and original reason."""
    candidate = {"content": {"parts": [inline(mime_type, b"media")]}, "finishReason": reason}

    result = generate_content({"candidates": [candidate], "usageMetadata": USAGE}, model)

    assert result.status == status
    assert result.provider_status == (None if reason == "STOP" else reason)
    assert set(result.metadata) == {"usageMetadata", "submitted_at", "completed_at"}
    [artifact] = result.artifacts
    assert artifact.mime_type == mime_type
    assert asyncio.run(artifact_bytes(artifact)) == b"media"


@pytest.mark.req("SP-GEVANNI-46")
@pytest.mark.parametrize("operation", ["run", "fetch"])
@pytest.mark.parametrize(
    "code,status",
    [
        ("safety", "rejected"),
        ("recitation", "rejected"),
        ("language", "rejected"),
        ("prohibited_content", "rejected"),
        ("spii", "rejected"),
        ("blocklist", "rejected"),
        ("image_safety", "rejected"),
        ("image_prohibited_content", "rejected"),
        ("image_recitation", "rejected"),
        ("image_other", "rejected"),
        ("content_blocked", "rejected"),
        ("no_image", "failed"),
        ("api_error", "failed"),
    ],
)
def test_the_same_failed_interaction_has_the_same_state_in_every_provider(operation, code, status):
    """One Omni failure is read alike through Gemini, Agent Platform and litellm.

    The rejected codes are the whole "Generation blocked codes" table of
    https://aistudio.google.com/docs/api-errors.md (fetched 2026-12-25), which lists
    no_image and api_error as other kinds of failure.
    """
    errors = [{"code": code, "message": "Generation stopped."}]
    payload = {"id": "video-1", "status": "failed", "model": VIDEO_MODEL, "errors": errors}

    def outcome(provider):
        response = httpx.Response(200, json=payload)
        if operation == "run":
            return generate(provider, VIDEO_MODEL, response)
        reference = InteractionReference("video-1", model=VIDEO_MODEL)
        return exercise(provider, response, lambda session: session.fetch(reference))

    results = {provider: outcome(provider) for provider in CONFIGS}

    assert {
        provider: (result.status, result.provider_status, result.metadata["errors"])
        for provider, result in results.items()
    } == dict.fromkeys(CONFIGS, (status, "failed", errors))


@pytest.mark.req("SP-GEVANNI-46")
@pytest.mark.parametrize("provider", CONFIGS)
@pytest.mark.parametrize("with_output", [True, False])
def test_incomplete_omni_interaction_keeps_returned_video(provider, with_output):
    """Each Interactions adapter returns incomplete with exactly the video it received."""
    parts = [{"type": "video", "mime_type": "video/mp4", "data": "dmlkZW8="}] if with_output else []
    payload = {
        "id": "video-1",
        "status": "incomplete",
        "model": VIDEO_MODEL,
        "steps": [{"type": "model_output", "content": parts}],
    }
    reference = InteractionReference("video-1", model=VIDEO_MODEL)
    result = exercise(
        provider, httpx.Response(200, json=payload), lambda session: session.fetch(reference)
    )
    assert (result.status, result.provider_status) == ("incomplete", "incomplete")
    assert [asyncio.run(artifact_bytes(item)) for item in result.artifacts] == (
        [b"video"] if with_output else []
    )


@pytest.mark.req("SP-GEVANNI-46")
def test_incomplete_gemini_interaction_with_empty_audio_has_no_artifact():
    """An unusable audio part leaves the result incomplete without a download."""
    audio = {"type": "audio", "mime_type": "audio/wav", "data": ""}
    payload = {
        "id": "speech-1",
        "status": "incomplete",
        "model": SPEECH_MODEL,
        "steps": [{"type": "model_output", "content": [audio]}],
    }
    result = generate("gemini", SPEECH_MODEL, httpx.Response(200, json=payload))
    assert (result.status, result.provider_status) == ("incomplete", "incomplete")
    assert result.artifacts == ()


@pytest.mark.req("SP-GEVANNI-36")
@pytest.mark.req("SP-GEVANNI-46")
@pytest.mark.parametrize(
    "status,has_readable_parts",
    [
        pytest.param("incomplete", True, id="incomplete-mixed"),
        pytest.param("incomplete", False, id="incomplete-unreadable"),
        pytest.param("completed", True, id="completed-mixed"),
    ],
)
def test_gemini_keeps_readable_music_parts_when_generation_stops(status, has_readable_parts):
    """Readable parts stay in order, and completed responses still reject invalid media."""
    unreadable = [
        {"type": "audio", "mime_type": "audio/wav", "data": ""},
        {"type": "audio", "mime_type": "audio/wav"},
        {"type": "audio", "mime_type": "audio/wav", "data": "!"},
        {"type": "text", "text": 42},
    ]
    parts = unreadable
    if has_readable_parts:
        parts = [
            {"type": "audio", "mime_type": "audio/wav", "data": "YQ=="},
            *unreadable,
            {"type": "text", "text": "Caption"},
            {"type": "audio", "mime_type": "audio/wav", "data": "Yg=="},
        ]
    payload = {
        "id": "music-1",
        "status": status,
        "model": "lyria-3.5",
        "steps": [{"type": "model_output", "content": parts}],
    }
    response = httpx.Response(200, json=payload)
    if status == "completed":
        with pytest.raises(AcceptedInteractionError) as caught:
            generate("gemini", payload["model"], response)
        assert caught.value.status == "completed"
        assert "empty audio output" in str(caught.value.cause)
        return

    result = generate("gemini", payload["model"], response)
    assert (result.status, result.provider_status) == ("incomplete", "incomplete")
    expected = [("audio/wav", b"a"), ("text/plain", b"Caption"), ("audio/wav", b"b")]
    assert [(item.mime_type, asyncio.run(artifact_bytes(item))) for item in result.artifacts] == (
        expected if has_readable_parts else []
    )


def music_stream(*events):
    started = {
        "event_type": "interaction.start",
        "interaction": {"id": "", "status": "in_progress"},
    }
    return httpx.Response(
        200,
        headers={"content-type": "text/event-stream", "x-goog-request-id": "request-1"},
        text="".join(f"data: {json.dumps(event)}\n\n" for event in (started, *events)),
    )


@pytest.mark.req("SP-GEVANNI-31")
@pytest.mark.req("SP-GEVANNI-46")
@pytest.mark.parametrize("audio", [None, b"", b"partial media"])
def test_incomplete_lyria3_stream_keeps_received_output(audio):
    """Lyria 3 preserves returned text and audio without treating empty audio as an error."""
    events = []
    if audio is not None:
        events.extend(
            [
                {"event_type": "content.start", "index": 1, "content": {"type": "audio"}},
                {
                    "event_type": "content.delta",
                    "index": 1,
                    "delta": {
                        "mime_type": "audio/mpeg",
                        "data": base64.b64encode(audio).decode(),
                    },
                },
            ]
        )
    if audio:
        events.extend(
            [
                {"event_type": "content.start", "index": 0, "content": {"type": "text"}},
                {"event_type": "content.delta", "index": 0, "delta": {"text": "Caption"}},
            ]
        )
    events.append({"event_type": "interaction.complete", "interaction": {"status": "incomplete"}})
    result = generate("vertex-ai", "lyria-3-clip-preview", music_stream(*events))
    assert (result.status, result.provider_status, result.request_id) == (
        "incomplete",
        "incomplete",
        None,
    )
    assert [(item.mime_type, asyncio.run(artifact_bytes(item))) for item in result.artifacts] == (
        [("text/plain", b"Caption"), ("audio/mpeg", audio)] if audio else []
    )


@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.req("SP-GEVANNI-200")
@pytest.mark.parametrize(
    "code,message",
    [
        ("gateway_timeout", "Deadline expired before operation could complete."),
        ("prohibited_content", "The prompt was blocked."),
    ],
)
def test_lyria3_stream_error_event_raises_the_provider_code_and_message(code, message):
    """An error event ends the generation with the code and message the provider sent.

    The event's shape and the gateway_timeout example come from
    https://ai.google.dev/gemini-api/docs/interactions/streaming.md.txt, and
    https://aistudio.google.com/docs/api-errors.md describes it as the streaming form of
    an HTTP error body (both fetched 2026-12-25).
    """
    event = {"event_type": "error", "error": {"code": code, "message": message}}

    with pytest.raises(APIError) as caught:
        generate("vertex-ai", "lyria-3-pro-preview", music_stream(event))

    assert (caught.value.code, caught.value.message) == (code, message)
    assert (caught.value.status_code, caught.value.request_id) == (200, "request-1")


@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.req("SP-GEVANNI-46")
@pytest.mark.req("SP-GEVANNI-200")
@pytest.mark.parametrize(
    "raw,code,status",
    [
        ("failed", "api_error", "failed"),
        ("failed", "prohibited_content", "rejected"),
        ("incomplete", "max_tokens", "incomplete"),
        ("cancelled", "cancelled", "cancelled"),
    ],
)
def test_lyria3_unsuccessful_completion_is_a_result_with_the_provider_errors(raw, code, status):
    """A stream that completes without success returns its state, code and message.

    The states are the interaction's status values, and errors its diagnostic faults, in
    https://docs.cloud.google.com/gemini-enterprise-agent-platform/reference/models/interactions-api.md
    (fetched 2026-12-25).
    """
    errors = [{"code": code, "message": "The song was not generated."}]
    completion = {"id": "", "status": raw, "errors": errors, "usage": {"total_tokens": 3}}

    result = generate(
        "vertex-ai",
        "lyria-3-pro-preview",
        music_stream({"event_type": "interaction.complete", "interaction": completion}),
    )

    assert (result.status, result.provider_status) == (status, raw)
    assert result.metadata["errors"] == errors
    assert result.metadata["usage"] == {"total_tokens": 3}
    assert result.request_id is None
    assert result.artifacts == ()
