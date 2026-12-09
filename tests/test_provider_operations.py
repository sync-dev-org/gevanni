"""Provider accessory operations use the core session without an HTTP service."""

import asyncio
import json
from urllib.parse import parse_qs

import httpx
import pytest
from test_topaz import video_parameters

from gevanni.core import APIError, FalConfig, Job, JobValidationError, Session, TopazConfig


@pytest.mark.req("SP-GEVANNI-125")
@pytest.mark.req("SP-GEVANNI-37")
@pytest.mark.parametrize("operation", ["image", "video", "credits"])
def test_topaz_accessory_operations_use_explicit_session_settings(tmp_path, operation):
    """Core reads image dimensions, sends video estimates and preserves account values."""
    source = tmp_path / "input.ppm"
    source.write_bytes(b"P6\n3 2\n255\n" + bytes([20, 30, 40]) * 6)
    if operation == "image":
        pytest.importorskip("cv2")
    job = Job.from_mapping(
        {
            "app_id": "topaz/bloom-2" if operation == "image" else "topaz/proteus",
            "parameters": {"source_path": str(source)}
            if operation == "image"
            else video_parameters(source),
        },
        base_dir=tmp_path,
    )
    payload = {"balance": 12, "extra": [1, 2]} if operation == "credits" else {"cost": [1, 2]}
    requests = []

    def respond(request):
        requests.append(request)
        assert request.url.host == "topaz.test"
        assert request.headers["X-API-Key"] == "session-key"
        if operation == "image":
            assert request.url.path == "/image/v1/estimate-gen"
            fields = parse_qs(request.content.decode())
            assert (fields["input_width"], fields["input_height"]) == (["3"], ["2"])
        elif operation == "video":
            assert request.url.path == "/video/"
            assert json.loads(request.content)["source"]["size"] == source.stat().st_size
        else:
            assert request.url.path == "/account/v1/credits/balance"
        return httpx.Response(200, json=payload)

    async def exercise():
        async with Session(
            "topaz",
            config=TopazConfig(api_key="session-key", base_url="https://topaz.test"),
            transport=httpx.MockTransport(respond),
        ) as session:
            result = (
                await session.credits() if operation == "credits" else await session.estimate(job)
            )
            assert result == payload
            assert session.secrets == {"session-key"}

    asyncio.run(exercise())
    assert len(requests) == 1


@pytest.mark.req("SP-GEVANNI-125")
@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.req("SP-GEVANNI-61")
def test_estimate_rejects_express_video_before_resolving_credentials(tmp_path, monkeypatch):
    """An invalid accessory request reports validation before authentication or HTTP."""
    monkeypatch.delenv("TOPAZ_API_KEY", raising=False)
    source = tmp_path / "input.mp4"
    source.write_bytes(b"video")
    job = Job.from_mapping(
        {"app_id": "topaz/proteus/express", "parameters": video_parameters(source)},
        base_dir=tmp_path,
    )
    calls = []

    async def exercise():
        async with Session(
            "topaz", transport=httpx.MockTransport(lambda r: calls.append(r))
        ) as session:
            with pytest.raises(JobValidationError) as raised:
                await session.estimate(job)
            assert "Express video estimates" in raised.value.issues[0].message

    asyncio.run(exercise())
    assert calls == []


@pytest.mark.req("SP-GEVANNI-125")
@pytest.mark.req("SP-GEVANNI-39")
def test_credits_converts_http_failure_and_redacts_session_credentials():
    """Accessory failures retain provider status and fields while excluding explicit keys."""

    def respond(request):
        return httpx.Response(401, json={"errorCode": "DENIED", "message": "Bad session-secret"})

    async def exercise():
        async with Session(
            "topaz",
            config=TopazConfig(api_key="session-secret"),
            transport=httpx.MockTransport(respond),
        ) as session:
            with pytest.raises(APIError) as raised:
                await session.credits()
            assert raised.value.status_code == 401
            assert raised.value.code == "DENIED"
            assert raised.value.message == "Bad [REDACTED]"

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-125")
@pytest.mark.req("SP-GEVANNI-37")
def test_fal_upload_uses_session_authentication_and_retains_refreshed_token(tmp_path):
    """Core uploads caller-supplied bytes and tracks the CDN token for safe failures."""
    source = tmp_path / "input.png"
    source.write_bytes(b"image")
    calls = []

    def respond(request):
        calls.append(request)
        if request.url.path == "/storage/auth/token":
            assert request.headers["Authorization"] == "Key session-key"
            return httpx.Response(
                200,
                json={
                    "token": "cdn-token",
                    "token_type": "Bearer",
                    "base_url": "https://cdn.test",
                    "expires_at": "9999-01-01T00:00:00+00:00",
                },
            )
        assert request.content == b"image"
        assert request.headers["X-Fal-File-Name"] == "input.png"
        assert request.headers["Authorization"] == "Bearer cdn-token"
        return httpx.Response(200, json={"access_url": "https://cdn.test/input.png"})

    async def exercise():
        async with Session(
            "fal",
            config=FalConfig(api_key="session-key", base_url="https://fal.test"),
            transport=httpx.MockTransport(respond),
        ) as session:
            assert await session.upload_file(source) == "https://cdn.test/input.png"
            assert {"session-key", "cdn-token"} <= session.secrets

    asyncio.run(exercise())
    assert len(calls) == 2
