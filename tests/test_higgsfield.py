"""Higgsfield requests through the public core session and the gev REST client."""

import asyncio
import json
import time
from dataclasses import asdict
from pathlib import Path
from threading import Event
from typing import Annotated

import httpx
import pytest
from pydantic import BaseModel, Field
from task_support import artifact_bytes
from typer.testing import CliRunner

from gevanni.core import (
    APIError,
    GevanniError,
    HiggsfieldConfig,
    InputFile,
    InteractionReference,
    Job,
    JobValidationError,
    Session,
    credentials_configured,
)
from gevanni.core.errors import validation_error
from gevanni.core.providers._higgs_models import HiggsfieldModel, HiggsfieldNumber
from gevanni.core.providers.higgsfield import HiggsfieldProvider

IMAGE = "xai/grok-imagine-image-2.0"
VIDEO = "minimax/hailuo-2.3/standard/text-to-video"
VIDEO_MODELS = {
    "alibaba/happy-horse/image-to-video",
    "alibaba/happy-horse/reference-to-video",
    "alibaba/happy-horse/text-to-video",
    "alibaba/happy-horse/v1.1/image-to-video",
    "alibaba/happy-horse/v1.1/reference-to-video",
    "alibaba/happy-horse/v1.1/text-to-video",
    "alibaba/happy-wan-prime/image-to-video",
    "alibaba/happy-wan-prime/reference-to-video",
    "alibaba/happy-wan-prime/text-to-video",
    "alibaba/happy-wan-prime/video-edit",
    "alibaba/happy-wan-prime/video-extend",
    "alibaba/happy-wan/image-to-video",
    "alibaba/happy-wan/reference-to-video",
    "alibaba/happy-wan/text-to-video",
    "alibaba/happy-wan/video-edit",
    "alibaba/happy-wan/video-extend",
    "alibaba/wan-3.0-prime/image-to-video",
    "alibaba/wan-3.0-prime/reference-to-video",
    "alibaba/wan-3.0-prime/text-to-video",
    "alibaba/wan-3.0/image-to-video",
    "alibaba/wan-3.0/reference-to-video",
    "alibaba/wan-3.0/text-to-video",
    "lightricks/ltx-2.5/image-to-video/fast",
    "lightricks/ltx-2.5/image-to-video/pro",
    "lightricks/ltx-2.5/text-to-video/fast",
    "lightricks/ltx-2.5/text-to-video/pro",
    "minimax/h3/image-to-video",
    "minimax/h3/reference-to-video",
    "minimax/h3/text-to-video",
    "minimax/hailuo-2.3/standard/image-to-video",
    "minimax/hailuo-2.3/standard/text-to-video",
    "pixverse/v6/image-to-video",
    "pixverse/v6/text-to-video",
    "wan/v2.6/image-to-video",
    "wan/v2.6/reference-to-video",
    "wan/v2.6/text-to-video",
    "wan/v2.7/image-to-video",
    "wan/v2.7/reference-to-video",
    "wan/v2.7/text-to-video",
    "xai/grok-imagine-video/v1.5/reference-to-video",
    "higgsfield/cinema-studio/4.0",
    "higgsfield/genjutsu/motion-transfer/v1.0",
    "higgsfield/genjutsu/object-swap/v1.0",
    "higgsfield/genjutsu/restyle/v1.0",
    "kling-video/v2.5-turbo/pro/image-to-video",
    "kling-video/v2.5-turbo/pro/text-to-video",
    "kling-video/v2.5-turbo/standard/image-to-video",
    "kling-video/v2.6/pro/image-to-video",
    "kling-video/v2.6/pro/text-to-video",
    "kling-video/motion-control/pro",
    "kling-video/motion-control/std",
    "kling-video/v3.0/4k/image-to-video",
    "kling-video/v3.0/4k/text-to-video",
    "kling-video/v3.0/pro/image-to-video",
    "kling-video/v3.0/pro/text-to-video",
    "kling-video/v3.0/std/image-to-video",
    "kling-video/v3.0/std/text-to-video",
    "kling-video/v3.0-turbo/image-to-video",
    "kling-video/v3.0-turbo/text-to-video",
    "kling-video/v3/motion-control/pro",
    "kling-video/v3/motion-control/std",
    "kling-video/o3/first-last-frame",
    "kling-video/o3/image-reference",
    "kling-video/o3/video-edit",
    "kling-video/o3/video-reference",
    "kling-video/omni/first-last-frame",
    "kling-video/omni/image-reference",
    "kling-video/omni/video-edit",
    "kling-video/omni/video-reference",
    "bytedance/seedance-2.0/image-to-video",
    "bytedance/seedance-2.0/reference-to-video",
    "bytedance/seedance-2.0/text-to-video",
    "bytedance/seedance-2.5/image-to-video",
    "bytedance/seedance-2.5/reference-to-video",
    "bytedance/seedance-2.5/text-to-video",
    "bytedance/seedance-2.5/video-edit",
    "bytedance/seedance-2.5/video-extend",
    "kling-video/v4.5-preview/text-to-video",
    "kling-video/v4.5-preview/image-to-video",
    "kling-video/v4.5-preview/finalize-draft",
    "meta/muse-video-2.0/text-to-video",
    "meta/muse-video-2.0/reference-to-video",
    "meta/muse-video-2.0/edit",
    "meta/muse-video-2.0/extend",
}
BASE = "http://higgs.test/gateway"
KEY = "test-key:synthetic-secret"
PUBLIC_IMAGE = "https://images.example:443/image%20v2.png?x=a%2Bb&d=3"
EXPIRY = "2026-12-25T06:30:00Z"
REQUEST_ID = "example-request"


@pytest.fixture
def higgs_environment(monkeypatch):
    monkeypatch.setenv("HIGGSFIELD_BASE_URL", BASE)
    monkeypatch.setenv("HF_KEY", KEY)


def accepted(base=BASE):
    return {
        "request_id": REQUEST_ID,
        "status": "queued",
        "status_url": base + "/accepted/status",
        "cancel_url": base + "/accepted/cancel",
    }


def completed():
    return {
        "request_id": REQUEST_ID,
        "status": "completed",
        "expires_at": EXPIRY,
        "images": [
            {"url": "https://output.test/second.jpg"},
            {"url": "https://output.test/first.png"},
        ],
        "video": {"url": "https://output.test/clip.mp4"},
        "audio": {"url": "https://output.test/sound.mp3"},
        "audios": [{"url": "https://output.test/other.wav"}],
    }


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-207")
@pytest.mark.parametrize(
    ("field", "value", "expected_type"),
    [
        ("prompt_optimizer", "false", "boolean"),
        ("prompt_optimizer", 0, "boolean"),
        ("duration", "6", "integer"),
        ("duration", 6.5, "integer"),
        ("duration", 6.0, "integer"),
        ("prompt", 42, "string"),
    ],
)
def test_hailuo_rejects_wrong_json_types_before_sending(
    higgs_environment, field, value, expected_type
):
    """Invalid Hailuo field types report the location and required type without sending."""
    job = Job(app_id=VIDEO, parameters={"prompt": "Draw a boat"} | {field: value})

    def respond(request):
        pytest.fail("The provider should not receive an invalid job")

    async def exercise():
        async with Session("higgs", transport=httpx.MockTransport(respond)) as session:
            with pytest.raises(JobValidationError) as caught:
                session.validate(job)
            with pytest.raises(JobValidationError):
                await session.run(job)
        (issue,) = caught.value.issues
        assert issue.location == (field,)
        assert expected_type in issue.message

    asyncio.run(exercise())


def _submitted_parameters(provider, job):
    bodies = []

    def respond(request):
        if request.method == "POST":
            bodies.append(json.loads(request.content))
            return httpx.Response(200, json=accepted())
        return httpx.Response(200, json=completed())

    async def exercise():
        async with Session(
            provider, poll_interval=0, transport=httpx.MockTransport(respond)
        ) as session:
            session.validate(job)
            result = await session.run(job)
        assert result.status == "completed"

    asyncio.run(exercise())
    [sent] = bodies
    return sent


@pytest.mark.req("SP-GEVANNI-207")
@pytest.mark.parametrize(("enabled", "duration"), [(False, 6), (True, 10)])
def test_hailuo_sends_explicit_json_types_unchanged(higgs_environment, enabled, duration):
    """The real adapter sends the supplied boolean, integer and text without coercion."""
    parameters = {"prompt": "Draw a boat", "duration": duration, "prompt_optimizer": enabled}
    sent = _submitted_parameters("higgs", Job(app_id=VIDEO, parameters=parameters))
    assert sent == parameters
    assert {key: type(value) for key, value in sent.items()} == {
        "prompt": str,
        "duration": int,
        "prompt_optimizer": bool,
    }


class _VideoSettings(BaseModel):
    model_config = HiggsfieldModel.model_config

    ratio: Annotated[int | float, HiggsfieldNumber(ge=0, le=1)]


class _FutureHiggsfieldModel(HiggsfieldModel):
    app_id = "example/strict-schema"

    frames: int
    settings: _VideoSettings
    labels: list[str]


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-207")
@pytest.mark.parametrize(
    ("override", "location"),
    [
        ({"frames": "6"}, ("frames",)),
        ({"frames": 6.5}, ("frames",)),
        ({"frames": True}, ("frames",)),
        ({"settings": {"ratio": "0.25"}}, ("settings", "ratio")),
        ({"settings": {"ratio": False}}, ("settings", "ratio")),
        ({"settings": {"ratio": 1.1}}, ("settings", "ratio")),
        ({"labels": [123]}, ("labels", 0)),
    ],
)
def test_higgsfield_model_definitions_keep_nested_json_types(override, location):
    """The common definition enforces primitive types in nested objects and lists."""
    values = {"frames": 6, "settings": {"ratio": 0.25}, "labels": ["first"]}
    with pytest.raises(ValueError) as caught:
        _FutureHiggsfieldModel.model_validate(values | override)
    (issue,) = validation_error(caught.value).issues
    assert issue.location == location


@pytest.mark.req("SP-GEVANNI-207")
@pytest.mark.parametrize("ratio", [1, 0.25])
def test_higgsfield_number_fields_preserve_integer_and_fractional_values(ratio):
    """A number field accepts either valid JSON representation and preserves its value."""
    model = _FutureHiggsfieldModel(frames=6, settings={"ratio": ratio}, labels=["first"])
    value = model.model_dump()["settings"]["ratio"]
    assert value == ratio
    assert type(value) is type(ratio)


class _NumberModel(HiggsfieldModel):
    app_id = "example/number-constraints"

    cfg_scale: Annotated[int | float, HiggsfieldNumber(ge=0, le=1, multiple_of=0.01)] = Field(
        default=0.5, json_schema_extra={"ui": {"important": True}}
    )
    weight: Annotated[int | float, HiggsfieldNumber(gt=0, lt=1)] = 0.5


class _NumberProvider(HiggsfieldProvider):
    models = {_NumberModel.app_id: _NumberModel}


@pytest.mark.req("SP-GEVANNI-98")
@pytest.mark.req("SP-GEVANNI-161")
@pytest.mark.req("SP-GEVANNI-207")
def test_higgsfield_number_schema_exposes_bounds_and_step():
    """The REST parameter schema advertises numeric limits, the default and UI metadata."""
    fields = _NumberModel.parameter_schema()["properties"]
    scale = fields["cfg_scale"]
    assert scale["minimum"] == 0
    assert scale["maximum"] == 1
    assert scale["multipleOf"] == 0.01
    assert scale["type"] == "number"
    assert scale["default"] == 0.5
    assert scale["ui"]["important"] is True
    assert fields["weight"]["exclusiveMinimum"] == 0
    assert fields["weight"]["exclusiveMaximum"] == 1
    for field in fields.values():
        assert not {"ge", "le", "gt", "lt", "multiple_of"}.intersection(field)
    defaults = {name: field["default"] for name, field in fields.items()}
    Session(_NumberProvider).validate(Job(app_id=_NumberModel.app_id, parameters=defaults))


@pytest.mark.req("SP-GEVANNI-98")
@pytest.mark.req("SP-GEVANNI-207")
@pytest.mark.parametrize("scale", [0.5, 0.25, 0.33, 1, 0, 1.0])
def test_higgsfield_number_sends_explicit_default_and_valid_steps(higgs_environment, scale):
    """Kling's hundredths, including the default and endpoints, retain their JSON types."""
    parameters = {"cfg_scale": scale}
    sent = _submitted_parameters(
        _NumberProvider, Job(app_id=_NumberModel.app_id, parameters=parameters)
    )
    assert sent == parameters
    assert type(sent["cfg_scale"]) is type(scale)


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-207")
@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("cfg_scale", 0.005),
        ("cfg_scale", 0.333),
        ("cfg_scale", 0.3300000001),
        ("cfg_scale", -0.1),
        ("cfg_scale", 1.5),
        ("cfg_scale", True),
        ("cfg_scale", "0.5"),
        ("weight", 0),
        ("weight", 1),
    ],
)
def test_higgsfield_number_rejects_invalid_steps_bounds_and_types(field, value):
    """Preflight validation returns one issue located at the invalid numeric field."""
    job = Job(app_id=_NumberModel.app_id, parameters={field: value})
    with pytest.raises(JobValidationError) as caught:
        Session(_NumberProvider).validate(job)
    (issue,) = caught.value.issues
    assert issue.location == (field,)


@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.req("SP-GEVANNI-37")
@pytest.mark.req("SP-GEVANNI-137")
@pytest.mark.parametrize(
    ("config", "expected_base", "expected_key"),
    [
        (HiggsfieldConfig(api_key="explicit:key"), BASE, "explicit:key"),
        (HiggsfieldConfig(base_url="https://explicit.test"), "https://explicit.test", KEY),
    ],
)
def test_higgsfield_supplied_settings_override_environment_field_by_field(
    higgs_environment, config, expected_base, expected_key
):
    """The execution and credential discovery paths accept the same partial configuration."""
    assert credentials_configured("higgs", config)
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(401)

    async def exercise():
        async with Session(
            "higgs", config=config, transport=httpx.MockTransport(respond)
        ) as session:
            with pytest.raises(APIError):
                await session.run(Job(app_id=IMAGE, parameters={"prompt": "test"}))

    asyncio.run(exercise())
    [request] = requests
    assert str(request.url) == f"{expected_base}/{IMAGE}"
    assert request.headers["Authorization"] == f"Key {expected_key}"
    assert expected_key not in repr(config)


@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.req("SP-GEVANNI-137")
@pytest.mark.req("SP-GEVANNI-200")
@pytest.mark.parametrize("key", ["only-secret", ":secret", "id:", "id:secrét"])
def test_higgsfield_rejects_unusable_keys_without_exposing_values(monkeypatch, key):
    """Invalid credentials disable the provider and report only the setting and expected format."""
    monkeypatch.setenv("HF_KEY", key)
    assert not credentials_configured("higgs")

    def respond(request):
        pytest.fail("The provider should not receive a request")

    async def exercise():
        async with Session("higgs", transport=httpx.MockTransport(respond)) as session:
            with pytest.raises(GevanniError) as caught:
                await session.run(Job(app_id=IMAGE, parameters={"prompt": "test"}))
        assert "HF_KEY" in str(caught.value)
        assert key not in str(caught.value)

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-208")
@pytest.mark.req("SP-GEVANNI-47")
@pytest.mark.req("SP-GEVANNI-49")
@pytest.mark.parametrize(
    ("reported", "expected"),
    [
        ("queued", "in_progress"),
        ("in_progress", "in_progress"),
        ("failed", "failed"),
        ("nsfw", "rejected"),
        ("canceled", "cancelled"),
        ("completed", "completed"),
    ],
)
def test_higgsfield_fetch_preserves_status_metadata_and_stream_order(
    higgs_environment, reported, expected
):
    """Fetch uses the retained URL, preserves the wire state and returns outputs in order."""
    receipt = accepted()
    ref = InteractionReference(
        REQUEST_ID, model=IMAGE, status_url=receipt["status_url"], cancel_url=receipt["cancel_url"]
    )

    def respond(request):
        if request.url.host == "output.test":
            assert "Authorization" not in request.headers
            return httpx.Response(200, content=request.url.path.encode())
        assert str(request.url) == receipt["status_url"]
        assert request.headers["Authorization"] == f"Key {KEY}"
        return httpx.Response(
            200,
            headers={"X-Correlation-ID": "status-correlation"},
            json={**completed(), "status": reported},
        )

    async def exercise():
        async with Session("higgs", transport=httpx.MockTransport(respond)) as session:
            result = await session.fetch(ref)
            assert (result.status, result.provider_status, result.reference) == (
                expected,
                reported,
                ref,
            )
            assert result.metadata["expires_at"] == EXPIRY
            assert result.metadata["x_correlation_id"] == "status-correlation"
            if reported == "completed":
                assert [item.mime_type for item in result.artifacts[:3]] == [
                    "image/jpeg",
                    "image/png",
                    "video/mp4",
                ]
                output = [await artifact_bytes(item) for item in result.artifacts]
                assert output == [
                    b"/second.jpg",
                    b"/first.png",
                    b"/clip.mp4",
                    b"/sound.mp3",
                    b"/other.wav",
                ]
            else:
                assert result.artifacts == ()

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-208")
@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        pytest.param(
            {
                "audio": {"url": "https://output.test/audio.mp3"},
                "audios": [{"url": "https://output.test/audio.mp3"}],
            },
            [("audio/mpeg", b"https://output.test/audio.mp3")],
            id="repeated-audio",
        ),
        pytest.param(
            {
                "audio": {"url": "http://output.test/track.mp3?token=first"},
                "audios": [
                    {
                        "url": "http://output.test/track.mp3?token=first",
                        "content_type": "audio/mp3",
                    },
                    {"url": "http://output.test/track.mp3?token=second"},
                ],
            },
            [
                ("audio/mpeg", b"http://output.test/track.mp3?token=first"),
                ("audio/mpeg", b"http://output.test/track.mp3?token=second"),
            ],
            id="two-tracks",
        ),
    ],
)
def test_higgsfield_returns_repeated_remote_urls_once(higgs_environment, payload, expected):
    """A repeated audio URL yields one artifact at its first position with its first MIME."""
    receipt = accepted()
    ref = InteractionReference(
        REQUEST_ID, model=IMAGE, status_url=receipt["status_url"], cancel_url=receipt["cancel_url"]
    )

    def respond(request):
        if request.url.host == "output.test":
            return httpx.Response(200, content=str(request.url).encode())
        assert str(request.url) == receipt["status_url"]
        return httpx.Response(
            200, json={"request_id": REQUEST_ID, "status": "completed", **payload}
        )

    async def exercise():
        async with Session("higgs", transport=httpx.MockTransport(respond)) as session:
            result = await session.fetch(ref)
            assert result.status == "completed"
            actual = [
                (artifact.mime_type, await artifact_bytes(artifact))
                for artifact in result.artifacts
            ]
            assert actual == expected

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-208")
@pytest.mark.req("SP-GEVANNI-48")
@pytest.mark.parametrize("processing_started", [False, True])
def test_higgsfield_cancel_confirms_acknowledgement_or_reports_provider_refusal(
    higgs_environment, processing_started
):
    """Cancel posts to the accepted URL and reads the state after an empty acknowledgement."""
    receipt = accepted()
    ref = InteractionReference(
        REQUEST_ID, status_url=receipt["status_url"], cancel_url=receipt["cancel_url"]
    )
    requests = []

    def respond(request):
        requests.append((request.method, str(request.url)))
        if request.method == "POST":
            if processing_started:
                return httpx.Response(400, json={"detail": "Request already started"})
            return httpx.Response(202)
        return httpx.Response(200, json={"request_id": REQUEST_ID, "status": "canceled"})

    async def exercise():
        async with Session("higgs", transport=httpx.MockTransport(respond)) as session:
            if processing_started:
                with pytest.raises(APIError) as caught:
                    await session.cancel(ref)
                assert caught.value.status_code == 400
                assert caught.value.message == "Request already started"
            else:
                result = await session.cancel(ref)
                assert (result.status, result.provider_status) == ("cancelled", "canceled")

    asyncio.run(exercise())
    assert requests == [("POST", ref.cancel_url)] + (
        [] if processing_started else [("GET", ref.status_url)]
    )


@pytest.mark.req("SP-GEVANNI-208")
@pytest.mark.req("SP-GEVANNI-52")
@pytest.mark.parametrize(
    ("status", "detail", "code", "message"),
    [
        (401, "bad credentials", None, "bad credentials"),
        (
            403,
            {"code": "balance", "message": "insufficient balance"},
            "balance",
            "insufficient balance",
        ),
        (
            422,
            [{"type": "missing", "msg": "Required"}, {"msg": "Invalid"}],
            "missing",
            "Required; Invalid",
        ),
    ],
)
def test_higgsfield_errors_retain_detail_without_retrying_permanent_failures(
    higgs_environment, status, detail, code, message
):
    """Auth, billing and validation errors appear as typed, non-retryable API failures."""
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(status, json={"detail": detail}, headers={"X-Request-ID": "http-id"})

    async def exercise():
        async with Session("higgs", transport=httpx.MockTransport(respond)) as session:
            with pytest.raises(APIError) as caught:
                await session.run(Job(app_id=IMAGE, parameters={"prompt": "test"}))
        error = caught.value
        assert (error.status_code, error.code, error.message) == (status, code, message)
        assert error.request_id == "http-id"
        assert not error.retryable
        assert KEY not in str(error)

    asyncio.run(exercise())
    assert len(requests) == 1


@pytest.mark.req("SP-GEVANNI-52")
@pytest.mark.req("SP-GEVANNI-53")
@pytest.mark.req("SP-GEVANNI-208")
@pytest.mark.req("SP-GEVANNI-209")
def test_higgsfield_retries_only_the_generation_post_and_polls_current_state(
    higgs_environment, tmp_path
):
    """Upload runs once, POST replays identical bytes, and status uses the receipt's URL."""
    image = tmp_path / "photo.png"
    image.write_bytes(b"local PNG")
    submitted = []
    status_times = []
    steps = []
    observed = []

    def respond(request):
        steps.append((request.method, request.url.path))
        if request.url.path.endswith("/generate-upload-url"):
            assert request.headers["Authorization"] == f"Key {KEY}"
            assert "Idempotency-Key" not in request.headers
            assert json.loads(request.content) == {"content_type": "image/png"}
            return httpx.Response(
                200,
                json={
                    "upload_url": "https://storage.test/signed",
                    "upload_headers": {"Content-Type": "image/png", "X-Upload": "token"},
                    "public_url": "https://storage.test/public.png",
                },
            )
        if request.url.host == "storage.test":
            assert request.content == b"local PNG"
            assert request.headers["Content-Type"] == "image/png"
            assert request.headers["X-Upload"] == "token"
            assert "Authorization" not in request.headers
            return httpx.Response(200)
        if request.method == "POST":
            assert request.headers["Authorization"] == f"Key {KEY}"
            submitted.append((request.headers["Idempotency-Key"], request.content))
            if len(submitted) == 1:
                return httpx.Response(
                    503,
                    json={"detail": {"code": "admission_control_unavailable", "message": "busy"}},
                )
            return httpx.Response(
                200, headers={"X-Correlation-ID": "accept-correlation"}, json=accepted()
            )
        assert str(request.url) == accepted()["status_url"]
        status_times.append(time.monotonic())
        if len(status_times) == 1:
            return httpx.Response(
                429,
                json={"detail": {"code": "account_queue_full", "message": "queue full"}},
                headers={"Retry-After": "1"},
            )
        return httpx.Response(
            200, json=completed(), headers={"X-Correlation-ID": "complete-correlation"}
        )

    async def exercise():
        async with Session(
            "higgs", poll_interval=0, transport=httpx.MockTransport(respond)
        ) as session:
            job = Job(
                app_id=IMAGE,
                parameters={"prompt": "test", "image_urls": [PUBLIC_IMAGE, str(image)]},
            )
            result = await session.run(job, on_event=observed.append)
        acceptance = next(event.result for event in observed if event.kind == "accepted")
        assert acceptance.reference.request_id == REQUEST_ID
        assert acceptance.reference.status_url == accepted()["status_url"]
        assert acceptance.reference.cancel_url == accepted()["cancel_url"]
        assert acceptance.provider_status == "queued"
        assert acceptance.metadata["x_correlation_id"] == "accept-correlation"
        assert result.metadata["x_correlation_id"] == "complete-correlation"
        assert result.status == "completed"

    asyncio.run(exercise())
    assert steps == [
        ("POST", "/gateway/files/generate-upload-url"),
        ("PUT", "/signed"),
        ("POST", f"/gateway/{IMAGE}"),
        ("POST", f"/gateway/{IMAGE}"),
        ("GET", "/gateway/accepted/status"),
        ("GET", "/gateway/accepted/status"),
    ]
    first, second = submitted
    assert first == second and first[0]
    assert json.loads(first[1]) == {
        "prompt": "test",
        "image_urls": [PUBLIC_IMAGE, "https://storage.test/public.png"],
    }
    assert status_times[1] - status_times[0] >= 1


@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-207")
@pytest.mark.req("SP-GEVANNI-209")
@pytest.mark.parametrize("operation", ["validate", "run"])
@pytest.mark.parametrize(
    "reference",
    [
        "https://images.example:abc/photo.png",
        "https://images.example:65536/photo.png",
        "https://invalid host.example/image.png",
        "https://invalid\thost.example/image.png",
        "https://bad%zz.example/image.png",
        "https://[v1.<>]/image.png",
        "https://images.example/%GG.png",
        "~user-that-does-not-exist-12345/ref.png",
        "loop.png",
        pytest.param("a" * 300 + ".png", id="overlong-filename"),
        pytest.param(Path("loop.png"), id="python-path-loop"),
        "missing.png",
        "bad.bmp",
    ],
)
def test_higgsfield_rejects_invalid_media_before_upload_or_generation(
    higgs_environment, tmp_path, operation, reference
):
    """A bad second image reports its position and a remedy before the first upload."""
    (tmp_path / "a.png").write_bytes(b"valid")
    (tmp_path / "bad.bmp").write_bytes(b"invalid")
    if str(reference) == "loop.png":
        (tmp_path / "loop.png").symlink_to("loop.png")
    job = Job.from_mapping(
        {"app_id": IMAGE, "parameters": {"prompt": "test", "image_urls": ["a.png", reference]}},
        base_dir=tmp_path,
    )

    def respond(request):
        pytest.fail(f"Unexpected provider request: {request.method} {request.url}")

    async def exercise():
        async with Session("higgs", transport=httpx.MockTransport(respond)) as session:
            with pytest.raises(JobValidationError) as caught:
                if operation == "validate":
                    session.validate(job)
                else:
                    await session.run(job)
        (issue,) = caught.value.issues
        assert issue.location == ("image_urls", 1)
        assert "image_urls[1]" in issue.message
        assert "public" in issue.message and "URL" in issue.message
        if reference == "bad.bmp":
            assert "image/bmp" in issue.message
        else:
            assert "path" in issue.message

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-207")
def test_higgsfield_invalid_media_keeps_other_field_errors():
    """A malformed image URL does not hide the wrong prompt type."""
    job = Job(
        app_id=IMAGE,
        parameters={"prompt": 42, "image_urls": ["https://images.example:abc/photo.png"]},
    )
    with pytest.raises(JobValidationError) as caught:
        Session("higgs").validate(job)
    issues = {issue.location: issue.message for issue in caught.value.issues}
    assert "string" in issues[("prompt",)]
    assert "image_urls[0]" in issues[("image_urls", 0)]


@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.req("SP-GEVANNI-23")
@pytest.mark.req("SP-GEVANNI-207")
@pytest.mark.req("SP-GEVANNI-208")
@pytest.mark.req("SP-GEVANNI-209")
def test_gev_higgs_uses_the_backend_for_job_operations(
    higgs_environment, write_job, create_cli, tmp_path
):
    """The installed CLI discovers Higgsfield, uploads a local input and recovers a result."""
    source = tmp_path / "sample.png"
    source.write_bytes(b"PNG bytes")
    job = write_job(IMAGE, {"prompt": "two leaves", "image_urls": [source.name]})
    requests = []

    def respond(request):
        requests.append((request.method, str(request.url)))
        if request.url.host == "storage.test":
            assert request.headers["X-Upload"] == "token"
            assert "Authorization" not in request.headers
            assert request.content == b"PNG bytes"
            return httpx.Response(200)
        if request.url.host == "output.test":
            assert "Authorization" not in request.headers
            return httpx.Response(200, content=b"test bytes")
        assert request.headers["Authorization"] == f"Key {KEY}"
        if request.url.path.endswith("/generate-upload-url"):
            return httpx.Response(
                200,
                json={
                    "upload_url": "https://storage.test/signed",
                    "upload_headers": {"X-Upload": "token"},
                    "public_url": PUBLIC_IMAGE,
                },
            )
        if request.method == "POST":
            assert str(request.url) == f"{BASE}/{IMAGE}"
            assert json.loads(request.content) == {
                "prompt": "two leaves",
                "image_urls": [PUBLIC_IMAGE],
            }
            return httpx.Response(200, json=accepted())
        return httpx.Response(
            200,
            json={
                "request_id": REQUEST_ID,
                "status": "completed",
                "images": [{"url": "https://output.test/result.jpg"}],
            },
        )

    app = create_cli(transport=httpx.MockTransport(respond))
    cli = CliRunner()

    def invoke(*args):
        result = cli.invoke(app, list(args))
        assert result.exit_code == 0, result.output
        assert KEY not in result.output
        return result.stdout

    assert "higgs" in invoke("providers").splitlines()
    assert set(invoke("higgs", "models").splitlines()) == IMAGE_MODELS | {VIDEO} | VIDEO_MODELS
    schema = json.loads(invoke("higgs", "schema", IMAGE))
    assert schema["required"] == ["prompt"]
    assert schema["properties"]["image_urls"]["maxItems"] == 10
    assert schema["properties"]["quality"]["default"] == "medium"
    invoke("higgs", "validate", "--config", str(job))
    assert not requests
    result = json.loads(invoke("higgs", "run", "--config", str(job)))
    job_id = result["id"]
    invoke("higgs", "fetch", "--job-id", job_id)
    reference = InteractionReference(
        REQUEST_ID,
        model=IMAGE,
        status_url=accepted()["status_url"],
        cancel_url=accepted()["cancel_url"],
    )
    invoke("higgs", "retry", "--reference", json.dumps(asdict(reference)), "--out", str(tmp_path))
    assert requests == [
        ("POST", f"{BASE}/files/generate-upload-url"),
        ("PUT", "https://storage.test/signed"),
        ("POST", f"{BASE}/{IMAGE}"),
        ("GET", accepted()["status_url"]),
        ("GET", "https://output.test/result.jpg"),
        ("GET", f"{BASE}/requests/{REQUEST_ID}/status"),
        ("GET", "https://output.test/result.jpg"),
    ]


@pytest.mark.req("SP-GEVANNI-23")
@pytest.mark.req("SP-GEVANNI-208")
def test_gev_higgs_cancels_an_accepted_job_through_the_backend(higgs_environment, create_cli):
    """The CLI cancels an active job with the provider's URL and reports the confirmed state."""
    submitted = Event()
    cancelled = Event()
    requests = []

    def respond(request):
        requests.append((request.method, str(request.url)))
        if request.method == "POST" and request.url.path.endswith(IMAGE):
            submitted.set()
            return httpx.Response(200, json=accepted())
        if request.method == "POST":
            assert str(request.url) == accepted()["cancel_url"]
            cancelled.set()
            return httpx.Response(202)
        assert str(request.url) == accepted()["status_url"]
        return httpx.Response(
            200, json={**accepted(), "status": "canceled" if cancelled.is_set() else "queued"}
        )

    app = create_cli(transport=httpx.MockTransport(respond))
    submission = create_cli.service().client.post(
        "/api/providers/higgs/jobs", json={"app_id": IMAGE, "parameters": {"prompt": "test"}}
    )
    assert submission.status_code == 202
    assert submitted.wait(5)
    result = CliRunner().invoke(app, ["higgs", "cancel", "--job-id", submission.json()["id"]])
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["status"] == "cancelled"
    cancel_index = requests.index(("POST", accepted()["cancel_url"]))
    assert ("GET", accepted()["status_url"]) in requests[cancel_index + 1 :]


@pytest.mark.req("SP-GEVANNI-207")
def test_gev_higgs_lists_the_catalogued_video_workflows(higgs_environment, create_cli):
    """The CLI exposes all video endpoints in this catalog, along with the image endpoints."""
    result = CliRunner().invoke(create_cli(), ["higgs", "models"])
    assert result.exit_code == 0, result.output
    assert set(result.stdout.splitlines()) == VIDEO_MODELS | IMAGE_MODELS


@pytest.mark.req("SP-GEVANNI-161")
@pytest.mark.req("SP-GEVANNI-162")
@pytest.mark.req("SP-GEVANNI-167")
@pytest.mark.parametrize("app_id", sorted(VIDEO_MODELS))
def test_higgsfield_video_schemas_mark_the_prompt_and_seed(app_id):
    """Each video schema highlights its text prompt, if any, and marks a documented seed control."""
    properties = HiggsfieldProvider.models[app_id].parameter_schema()["properties"]
    if "prompt" in properties:
        assert properties["prompt"]["ui"] == {"important": True, "field": "textarea"}
    if "negative_prompt" in properties:
        assert properties["negative_prompt"]["ui"]["field"] == "textarea"
    seed_fields = [name for name, field in properties.items() if field.get("ui", {}).get("seed")]
    assert seed_fields == (["seed"] if "seed" in properties else [])


@pytest.mark.req("SP-GEVANNI-207")
@pytest.mark.req("SP-GEVANNI-161")
@pytest.mark.req("SP-GEVANNI-162")
@pytest.mark.parametrize("app_id", sorted(VIDEO_MODELS))
def test_higgsfield_video_schema_exposes_public_inputs(app_id):
    """Each video workflow advertises its key input and multiline prompt when present."""
    schema = HiggsfieldProvider.model_for(app_id).model_json_schema()
    fields = schema["properties"]
    assert any(field.get("ui", {}).get("important") for field in fields.values())
    if "prompt" in fields:
        assert fields["prompt"]["ui"]["field"] == "textarea"
    if "negative_prompt" in fields:
        assert fields["negative_prompt"]["ui"]["field"] == "textarea"


@pytest.mark.req("SP-GEVANNI-207")
@pytest.mark.parametrize(
    ("app_id", "required", "field", "expected"),
    [
        (VIDEO, {"prompt"}, "duration", {"type": "integer", "enum": [6, 10], "default": 6}),
        (
            "alibaba/happy-horse/reference-to-video",
            {"prompt", "image_urls"},
            "image_urls",
            {"type": "array", "minItems": 1, "maxItems": 9},
        ),
        (
            "alibaba/happy-horse/v1.1/image-to-video",
            {"image_url"},
            "resolution",
            {"enum": ["720p", "1080p"], "default": "1080p"},
        ),
        (
            "wan/v2.6/reference-to-video",
            {"prompt", "video_urls"},
            "duration",
            {"type": "integer", "enum": [5, 10], "default": 5},
        ),
        (
            "wan/v2.7/image-to-video",
            {"image_url"},
            "seed",
            {"type": "integer", "minimum": 1, "maximum": 2147483646},
        ),
        (
            "alibaba/wan-3.0/reference-to-video",
            {"prompt"},
            "image_urls",
            {"type": "array", "maxItems": 10},
        ),
        (
            "alibaba/wan-3.0-prime/text-to-video",
            {"prompt"},
            "duration",
            {"type": "integer", "minimum": 2, "maximum": 30, "default": 5},
        ),
        (
            "lightricks/ltx-2.5/image-to-video/fast",
            {"prompt", "image_url", "duration"},
            "fps",
            {"type": "integer", "enum": [24, 25, 48, 50], "default": 25},
        ),
        (
            "lightricks/ltx-2.5/text-to-video/pro",
            {"prompt", "duration"},
            "duration",
            {"type": "integer", "enum": [6, 8, 10], "default": 6},
        ),
        (
            "minimax/h3/text-to-video",
            {"prompt"},
            "resolution",
            {"type": "string", "const": "2K", "default": "2K"},
        ),
        (
            "pixverse/v6/text-to-video",
            {"prompt"},
            "duration",
            {"type": "number", "minimum": 1, "maximum": 15, "default": 5},
        ),
        (
            "xai/grok-imagine-video/v1.5/reference-to-video",
            {"prompt"},
            "resolution",
            {"enum": ["480p", "720p", "1080p"], "default": "480p"},
        ),
        (
            "alibaba/happy-wan/video-edit",
            {"prompt", "video_url"},
            "duration",
            {"type": "integer", "const": -1, "default": -1},
        ),
        (
            "alibaba/happy-wan-prime/reference-to-video",
            {"prompt"},
            "image_urls",
            {"type": "array", "minItems": 1, "maxItems": 50},
        ),
    ],
)
def test_higgsfield_video_schema_declares_workflow_constraints(app_id, required, field, expected):
    """The schema exposes each workflow's required inputs and documented field constraints."""
    schema = HiggsfieldProvider.models[app_id].parameter_schema()
    assert set(schema["required"]) == required
    definition = schema["properties"][field]
    assert {key: definition[key] for key in expected} == expected
    if "default" not in expected:
        assert "default" not in definition


@pytest.mark.req("SP-GEVANNI-98")
@pytest.mark.req("SP-GEVANNI-207")
@pytest.mark.parametrize("mode", ("image-to-video", "text-to-video"))
@pytest.mark.parametrize("tier", ("fast", "pro"))
def test_ltx_video_uses_the_provider_default_when_duration_is_omitted(
    higgs_environment, mode, tier
):
    """LTX accepts omitted duration and leaves the choice of its default to the API."""
    parameters = {"prompt": "A boat drifts over a still pond."}
    if mode == "image-to-video":
        parameters["image_url"] = PUBLIC_IMAGE
    app_id = f"lightricks/ltx-2.5/{mode}/{tier}"
    assert _submitted_parameters("higgs", Job(app_id=app_id, parameters=parameters)) == parameters
    explicit = parameters | {"duration": 6}
    assert _submitted_parameters("higgs", Job(app_id=app_id, parameters=explicit)) == explicit


@pytest.mark.req("SP-GEVANNI-207")
def test_pixverse_forwards_fractional_duration_and_rejects_a_numeric_string(higgs_environment):
    """PixVerse accepts a JSON number for duration and preserves its fractional part."""
    app_id = "pixverse/v6/text-to-video"
    parameters = {"prompt": "A boat drifts over a still pond.", "duration": 3.25}
    assert _submitted_parameters("higgs", Job(app_id=app_id, parameters=parameters)) == parameters
    with pytest.raises(JobValidationError) as caught:
        Session("higgs").validate(Job(app_id=app_id, parameters=parameters | {"duration": "3.25"}))
    assert [issue.location for issue in caught.value.issues] == [("duration",)]


@pytest.mark.req("SP-GEVANNI-207")
@pytest.mark.parametrize(
    ("app_id", "required", "fields"),
    [
        (
            "kling-video/v2.5-turbo/pro/image-to-video",
            {"prompt", "image_url"},
            {
                "cfg_scale": {
                    "type": "number",
                    "minimum": 0,
                    "maximum": 1,
                    "multipleOf": 0.01,
                    "default": 0.5,
                },
                "duration": {"type": "integer", "enum": [5, 10], "default": 5},
                "image_url": {},
                "negative_prompt": {"type": "string", "default": ""},
                "prompt": {"type": "string"},
            },
        ),
        (
            "kling-video/v4.5-preview/text-to-video",
            {"prompt"},
            {
                "aspect_ratio": {"default": "16:9"},
                "draft": {"type": "boolean", "default": False},
                "duration": {"type": "integer", "minimum": 3, "maximum": 45, "default": 10},
                "prompt": {"type": "string", "minLength": 1, "maxLength": 52000},
                "resolution": {"enum": ["480p", "1080p"], "default": "1080p"},
            },
        ),
        (
            "higgsfield/genjutsu/restyle/v1.0",
            {"preset_id", "video_url"},
            {
                "image_urls": {"maxItems": 5, "default": []},
                "preset_id": {"type": "string", "format": "uuid"},
                "prompt": {"type": "string", "maxLength": 10000, "default": ""},
                "resolution": {"enum": ["480p", "720p", "1080p"], "default": "720p"},
                "video_url": {},
            },
        ),
    ],
)
def test_higgsfield_video_schema_preserves_provider_fields_and_defaults(app_id, required, fields):
    """The public model schema retains provider types, required fields, bounds and defaults."""
    schema = HiggsfieldProvider.model_for(app_id).model_json_schema()
    assert set(schema["required"]) == required
    assert schema["properties"].keys() == fields.keys()
    for name, expected in fields.items():
        assert {key: schema["properties"][name][key] for key in expected} == expected


@pytest.mark.req("SP-GEVANNI-207")
@pytest.mark.req("SP-GEVANNI-209")
@pytest.mark.parametrize("mode", ["motion-transfer", "object-swap"])
@pytest.mark.parametrize("field", ["video_url", "image_urls"])
def test_genjutsu_schema_applies_the_length_limit_only_to_public_urls(mode, field, tmp_path):
    """The REST parameter schema accepts long local spellings that resolve to files."""
    app_id = f"higgsfield/genjutsu/{mode}/v1.0"
    video = tmp_path / "source.mp4"
    video.write_bytes(b"test video")
    image = tmp_path / "reference.png"
    image.write_bytes(b"test image")
    prefix = "./" * 1050
    video_input = prefix + video.name
    image_input = prefix + image.name
    job = Job.from_mapping(
        {"app_id": app_id, "parameters": {"video_url": video_input, "image_urls": [image_input]}},
        base_dir=tmp_path,
    )
    model = HiggsfieldProvider.validate(job)
    assert model.video_url == video.resolve()
    assert model.image_urls == [image.resolve()]

    properties = HiggsfieldProvider.model_for(app_id).parameter_schema()["properties"]
    media = properties[field]
    if field == "image_urls":
        media = media["items"]
    branches = {choice.get("format"): choice for choice in media["anyOf"]}
    assert len(video_input) > 2083 and len(image_input) > 2083
    assert "maxLength" not in media
    assert "maxLength" not in branches["path"]
    assert branches["uri"]["maxLength"] == 2083
    assert media["minLength"] == 1


ADS = "higgsfield/ads-studio/v1.0"
IDEOGRAM = "ideogram/v4.0"
MARKETING = "marketing-studio/image"
QWEN_T2I = "alibaba/qwen-image-3/text-to-image"
QWEN_EDIT = "alibaba/qwen-image-3/edit"
RECRAFT = "recraft/v4.1"
SOUL = "higgsfield-ai/soul"
Z_IMAGE = "z-image/turbo"

IMAGE_MODELS = {
    ADS,
    IMAGE,
    IDEOGRAM,
    MARKETING,
    f"{MARKETING}/flare",
    f"{MARKETING}/sunburst",
    QWEN_T2I,
    QWEN_EDIT,
    f"{RECRAFT}/text-to-image",
    f"{RECRAFT}/pro/text-to-image",
    f"{RECRAFT}/utility/text-to-image",
    f"{RECRAFT}/utility/pro/text-to-image",
    f"{SOUL}/standard",
    f"{SOUL}/v2/standard",
    f"{SOUL}/cinema",
    Z_IMAGE,
    "meta/muse-image-2.0/text-to-image",
    "meta/muse-image-2.0/edit",
}

_MARKETING_DEFAULTS = {
    "quality": "high",
    "moderation": "auto",
    "resolution": "2k",
    "aspect_ratio": "auto",
    "enhance_prompt": False,
}
_QWEN_DEFAULTS = {
    "resolution": "1k",
    "aspect_ratio": "1:1",
    "prompt_extend": True,
    "enable_thinking": True,
    "prompt_extend_mode": "direct",
}
_RECRAFT_DEFAULTS = {"resolution": "1k", "aspect_ratio": "1:1", "output_format": "jpg"}
_SOUL_DEFAULTS = {
    "aspect_ratio": "4:3",
    "resolution": "720p",
    "enhance_prompt": False,
    "custom_reference_id": None,
    "custom_reference_strength": 1.0,
    "batch_size": 1,
}

_IMAGE_SCHEMAS = [
    (
        ADS,
        {"prompt"},
        set(),
        {
            "niche": "",
            "language": "",
            "batch_size": 1,
            "image_urls": [],
            "aspect_ratio": "1:1",
            "target_audience": "",
        },
    ),
    (
        IMAGE,
        {"prompt"},
        {"image_urls"},
        {
            "quality": "medium",
            "resolution": "1k",
            "aspect_ratio": "auto",
        },
    ),
    (
        IDEOGRAM,
        {"prompt"},
        {"image_url", "image_weight"},
        {
            "aspect_ratio": "1:1",
            "rendering_speed": "DEFAULT",
        },
    ),
    *(
        (app_id, {"prompt"}, {"preset_id", "image_urls"}, _MARKETING_DEFAULTS)
        for app_id in (MARKETING, f"{MARKETING}/flare", f"{MARKETING}/sunburst")
    ),
    (QWEN_T2I, {"prompt"}, {"seed", "negative_prompt"}, _QWEN_DEFAULTS),
    (QWEN_EDIT, {"prompt", "image_urls"}, {"seed", "negative_prompt"}, _QWEN_DEFAULTS),
    *(
        (
            f"{RECRAFT}/{variant}text-to-image",
            {"prompt"},
            {"colors", "background_color"},
            _RECRAFT_DEFAULTS | {"resolution": resolution},
        )
        for variant, resolution in (
            ("", "1k"),
            ("pro/", "2k"),
            ("utility/", "1k"),
            ("utility/pro/", "2k"),
        )
    ),
    (
        f"{SOUL}/standard",
        {"prompt"},
        set(),
        _SOUL_DEFAULTS
        | {
            "style_id": "464ea177-8d40-4940-8d9d-b438bab269c7",
            "style_strength": 1.0,
            "seed": None,
            "image_reference_url": None,
        },
    ),
    (
        f"{SOUL}/v2/standard",
        {"prompt"},
        {"seed"},
        _SOUL_DEFAULTS
        | {
            "enhance_prompt": True,
            "style_id": "3db34ab5-3439-4317-9e03-08dc30852e69",
            "style_strength": 1.0,
        },
    ),
    (f"{SOUL}/cinema", {"prompt"}, {"seed"}, _SOUL_DEFAULTS | {"aspect_ratio": "1:1"}),
    (
        Z_IMAGE,
        {"prompt"},
        {"seed"},
        {
            "resolution": "1k",
            "aspect_ratio": "1:1",
            "prompt_extend": False,
        },
    ),
]


@pytest.mark.req("SP-GEVANNI-98")
@pytest.mark.req("SP-GEVANNI-161")
@pytest.mark.req("SP-GEVANNI-162")
@pytest.mark.req("SP-GEVANNI-167")
@pytest.mark.req("SP-GEVANNI-207")
@pytest.mark.parametrize(
    ("app_id", "required", "without_defaults", "defaults"),
    [pytest.param(*case, id=case[0]) for case in _IMAGE_SCHEMAS],
)
def test_higgsfield_image_parameters_publish_catalog_fields_and_defaults(
    app_id, required, without_defaults, defaults
):
    """Each image model advertises its input fields, usable defaults and input widgets."""
    schema = HiggsfieldProvider.model_for(app_id).parameter_schema()
    properties = schema["properties"]
    assert set(schema["required"]) == required
    assert set(properties) == required | without_defaults | defaults.keys()
    assert {
        key: value["default"] for key, value in properties.items() if "default" in value
    } == defaults
    expected = {"important": True, "field": "textarea"}
    assert properties["prompt"]["ui"] == expected
    for field in {"negative_prompt", "target_audience"} & properties.keys():
        assert properties[field]["ui"]["field"] == "textarea"
    assert {name for name, field in properties.items() if field.get("ui", {}).get("seed")} == (
        {"seed"} if "seed" in properties else set()
    )

    minimum = {"prompt": "A blue ceramic teapot."}
    if app_id == QWEN_EDIT:
        minimum["image_urls"] = [PUBLIC_IMAGE]
    if app_id == QWEN_T2I:
        minimum["prompt_extend"] = True
    with_defaults = [defaults, *({key: value} for key, value in defaults.items())]
    for subset in with_defaults:
        job = Job(app_id=app_id, parameters=minimum | subset)
        Session("higgs").validate(job)


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-207")
@pytest.mark.parametrize(
    ("app_id", "parameters", "location"),
    [
        (ADS, {"prompt": " "}, ("prompt",)),
        (ADS, {"prompt": "x" * 8001}, ("prompt",)),
        (ADS, {"batch_size": 0}, ("batch_size",)),
        (ADS, {"batch_size": 9}, ("batch_size",)),
        (ADS, {"niche": "x" * 1001}, ("niche",)),
        (ADS, {"language": "x" * 81}, ("language",)),
        (ADS, {"target_audience": "x" * 2001}, ("target_audience",)),
        (ADS, {"image_urls": [PUBLIC_IMAGE] * 11}, ("image_urls",)),
        (ADS, {"image_urls": ["http://example.com/" + "p" * 8192]}, ("image_urls", 0)),
        (IMAGE, {"image_urls": [PUBLIC_IMAGE] * 11}, ("image_urls",)),
        (IDEOGRAM, {"prompt": "x"}, ("prompt",)),
        (IDEOGRAM, {"prompt": "x" * 2049}, ("prompt",)),
        (IDEOGRAM, {"image_weight": 0, "image_url": PUBLIC_IMAGE}, ("image_weight",)),
        (IDEOGRAM, {"image_weight": 101, "image_url": PUBLIC_IMAGE}, ("image_weight",)),
        (IDEOGRAM, {"rendering_speed": "quality"}, ("rendering_speed",)),
        (MARKETING, {"prompt": "x" * 5001}, ("prompt",)),
        (MARKETING, {"quality": "max"}, ("quality",)),
        (MARKETING, {"preset_id": "not-a-uuid"}, ("preset_id",)),
        (MARKETING, {"image_urls": [PUBLIC_IMAGE] * 17}, ("image_urls",)),
        (QWEN_T2I, {"prompt": " \t"}, ("prompt",)),
        (QWEN_T2I, {"seed": -1}, ("seed",)),
        (QWEN_EDIT, {"image_urls": []}, ("image_urls",)),
        (QWEN_EDIT, {"image_urls": [PUBLIC_IMAGE] * 4}, ("image_urls",)),
        (
            QWEN_EDIT,
            {"image_urls": [PUBLIC_IMAGE], "prompt_extend_mode": "agent"},
            ("prompt_extend_mode",),
        ),
        (f"{RECRAFT}/text-to-image", {"prompt": "x" * 10001}, ("prompt",)),
        (f"{RECRAFT}/text-to-image", {"resolution": "2k"}, ("resolution",)),
        (f"{RECRAFT}/pro/text-to-image", {"resolution": "1k"}, ("resolution",)),
        (f"{RECRAFT}/utility/text-to-image", {"resolution": "2k"}, ("resolution",)),
        (f"{RECRAFT}/utility/pro/text-to-image", {"resolution": "1k"}, ("resolution",)),
        (f"{RECRAFT}/text-to-image", {"colors": [{"rgb": [0, 256, 0]}]}, ("colors", 0, "rgb", 1)),
        (f"{RECRAFT}/text-to-image", {"colors": [{"rgb": [0, 10.0, 0]}]}, ("colors", 0, "rgb", 1)),
        (
            f"{RECRAFT}/text-to-image",
            {"background_color": {"rgb": [0, 255]}},
            ("background_color", "rgb"),
        ),
        (f"{SOUL}/standard", {"batch_size": 4.0}, ("batch_size",)),
        (f"{SOUL}/standard", {"batch_size": 2}, ("batch_size",)),
        (f"{SOUL}/standard", {"style_strength": 1.1}, ("style_strength",)),
        (
            f"{SOUL}/standard",
            {"image_reference_url": "http://example.com/" + "p" * 2083},
            ("image_reference_url",),
        ),
        (f"{SOUL}/v2/standard", {"seed": 0}, ("seed",)),
        (f"{SOUL}/cinema", {"seed": None}, ("seed",)),
        (f"{SOUL}/cinema", {"style_id": "464ea177-8d40-4940-8d9d-b438bab269c7"}, ("style_id",)),
        (Z_IMAGE, {"seed": 2147483648}, ("seed",)),
        (Z_IMAGE, {"prompt": " \t "}, ("prompt",)),
    ],
)
def test_higgsfield_image_fields_reject_invalid_values(app_id, parameters, location):
    """Invalid types, choices, bounds and absent inputs report the parameter's location."""
    job = Job(app_id=app_id, parameters={"prompt": "A teapot."} | parameters)
    with pytest.raises(JobValidationError) as caught:
        Session("higgs").validate(job)
    assert [issue.location for issue in caught.value.issues] == [location]


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-187")
@pytest.mark.req("SP-GEVANNI-207")
@pytest.mark.req("SP-GEVANNI-209")
@pytest.mark.parametrize("app_id", [MARKETING, f"{MARKETING}/flare", f"{MARKETING}/sunburst"])
def test_higgsfield_marketing_accepts_stored_jpeg_as_image_jpg(tmp_path, app_id):
    """Marketing Studio accepts a JPEG reference stored with the image/jpg MIME type."""
    source = tmp_path / "cached-input"
    source.touch()
    descriptor = {
        "digest": "sha256:" + "a" * 64,
        "filename": "source.jpg",
        "mime_type": "image/jpg",
    }
    job = Job(
        app_id=app_id,
        parameters={"prompt": "Design a poster.", "image_urls": [PUBLIC_IMAGE, descriptor]},
    )

    def resolve_input(value):
        return InputFile(source, value["filename"], value["mime_type"])

    parameters = HiggsfieldProvider.validate(job, input_resolver=resolve_input)
    assert parameters.image_urls[1].descriptor == descriptor
    assert parameters.image_urls[1].mime_type == "image/jpg"


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-187")
@pytest.mark.parametrize("app_id", [MARKETING, f"{MARKETING}/flare", f"{MARKETING}/sunburst"])
@pytest.mark.parametrize("use_descriptor", [False, True], ids=["local-path", "stored-input"])
def test_higgsfield_marketing_rejects_unsupported_local_images_before_requests(
    higgs_environment, tmp_path, app_id, use_descriptor
):
    """Marketing Studio accepts JPEG, PNG and WebP references and refuses a local GIF."""
    gif = tmp_path / "source.gif"
    gif.write_bytes(
        bytes.fromhex(
            "47494638396101000100800000000000ffffff21f90401000000002c00000000010001000002024401003b"
        )
    )
    remote = "https://images.example/source.gif"
    inputs = [remote]
    for extension in ("jpg", "png", "webp"):
        source = tmp_path / f"source.{extension}"
        source.touch()
        inputs.append(source.name)
    payload = {"app_id": app_id, "parameters": {"prompt": "Design a poster.", "image_urls": inputs}}
    descriptor = {"digest": "sha256:" + "a" * 64, "filename": "source", "mime_type": "image/gif"}
    bad_input = descriptor if use_descriptor else gif.name
    valid_job = Job.from_mapping(payload, base_dir=tmp_path)
    bad_job = Job.from_mapping(
        payload | {"parameters": payload["parameters"] | {"image_urls": [*inputs, bad_input]}},
        base_dir=tmp_path,
    )

    def resolve_input(_descriptor):
        return InputFile(gif, "source", "image/gif")

    def respond(request):
        pytest.fail(f"Unexpected provider request: {request.method} {request.url}")

    async def exercise():
        async with Session(
            "higgs", input_resolver=resolve_input, transport=httpx.MockTransport(respond)
        ) as session:
            session.validate(valid_job)
            with pytest.raises(JobValidationError) as validated:
                session.validate(bad_job)
            with pytest.raises(JobValidationError) as sent:
                await session.run(bad_job)
        (issue,) = validated.value.issues
        assert sent.value.issues == (issue,)
        assert issue.location == ("image_urls", 4)
        assert "image_urls[4]" in issue.message
        assert "image/gif" in issue.message
        assert all(kind in issue.message for kind in ("JPEG", "PNG", "WebP"))

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-187")
@pytest.mark.req("SP-GEVANNI-207")
@pytest.mark.req("SP-GEVANNI-209")
@pytest.mark.parametrize(
    ("app_id", "field", "url_constraints"),
    [
        (ADS, "image_urls", {"pattern": "^https?://", "minLength": 1, "maxLength": 8192}),
        (f"{SOUL}/standard", "image_reference_url", {"minLength": 1, "maxLength": 2083}),
    ],
)
def test_higgsfield_parameter_schema_applies_url_limits_only_to_the_remote_reference(
    tmp_path, app_id, field, url_constraints
):
    """A local path passes validation and the REST schema without the remote URL rules."""

    def branches(schema):
        if "anyOf" not in schema:
            yield schema
            return
        assert {"pattern", "minLength", "maxLength"}.isdisjoint(schema)
        for branch in schema["anyOf"]:
            yield from branches(branch)

    path = tmp_path / "source.png"
    path.touch()
    local = "./" * 1050 + path.name
    reference = [local] if field == "image_urls" else local
    model = HiggsfieldProvider.model_for(app_id)
    job = Job.from_mapping(
        {"app_id": app_id, "parameters": {"prompt": "A poster.", field: reference}},
        base_dir=tmp_path,
    )
    Session("higgs").validate(job)
    location = (field, 0) if field == "image_urls" else (field,)
    assert model.inputs_requiring_upload(job.parameters) == (location,)

    schema = model.parameter_schema()["properties"][field]
    if field == "image_urls":
        schema = schema["items"]
    options = list(branches(schema))
    assert {"type": "string", "format": "path"} in options
    assert {"type": "string", "format": "uri"} | url_constraints in options
    assert any(
        {"digest", "filename", "mime_type"} == branch.get("properties", {}).keys()
        for branch in options
    )
    assert ({"type": "null"} in options) == (field == "image_reference_url")
