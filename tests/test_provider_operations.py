"""Provider accessory operations use the core session without an HTTP service."""

import asyncio
import json
from email.parser import BytesParser
from email.policy import default
from urllib.parse import parse_qs

import httpx
import pytest
from test_topaz import video_parameters

from gevanni.core import APIError, FalConfig, Job, JobValidationError, Session, TopazConfig


@pytest.mark.req("SP-GEVANNI-125")
@pytest.mark.req("SP-GEVANNI-37")
@pytest.mark.parametrize(
    ("operation", "app_id", "path"),
    [
        ("image", "topaz/bloom-2", "/image/v1/estimate-gen"),
        ("video", "topaz/proteus", "/video/"),
        ("credits", "topaz/proteus", "/account/v1/credits/balance"),
    ],
)
def test_topaz_accessory_operations_use_explicit_session_settings(
    tmp_path, operation, app_id, path
):
    """Core reads image dimensions, sends video estimates and preserves account values."""
    source = tmp_path / "input.ppm"
    source.write_bytes(b"P6\n3 2\n255\n" + bytes([20, 30, 40]) * 6)
    if operation == "image":
        pytest.importorskip("cv2")
    job = Job.from_mapping(
        {
            "app_id": app_id,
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
        assert request.url.path == path
        assert request.headers["X-API-Key"] == "session-key"
        if operation == "image":
            fields = parse_qs(request.content.decode())
            assert (fields["input_width"], fields["input_height"]) == (["3"], ["2"])
        elif operation == "video":
            assert json.loads(request.content)["source"]["size"] == source.stat().st_size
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

    asyncio.run(exercise())
    assert len(requests) == 1


@pytest.mark.req("SP-GEVANNI-223")
@pytest.mark.parametrize(
    ("app_id", "path", "model", "estimates"),
    [
        ("topaz/standard-2", "/image/v1/estimate", b"Standard V2", {"credits": 1, "duration": 5}),
        ("topaz/wonder-4", "/image/v1/estimate-gen", b"Wonder 4", {"credits": 2, "duration": 12}),
    ],
)
def test_topaz_upscalers_send_multipart_estimates(tmp_path, app_id, path, model, estimates):
    """On 2026-12-21 both endpoints accepted multipart forms with 512x512 input.

    Standard V2 with 512x512 output returned HTTP 200, credits=1 and duration=5.
    For 3072x3072 output, estimate-gen returned HTTP 200, credits=2 and duration=12
    for Wonder 4, matching the URL-encoded request. The same multipart form with
    Wonder returned HTTP 200, credits=3 and duration=28.
    """
    pytest.importorskip("cv2")
    source = tmp_path / "input.ppm"
    source.write_bytes(b"P6\n3 2\n255\n" + bytes([20, 30, 40]) * 6)
    job = Job(
        app_id=app_id,
        parameters={"source_path": str(source), "output_width": 6, "output_height": 4},
    )

    def respond(request):
        assert request.method == "POST"
        assert request.url.path == path
        content_type = request.headers["content-type"]
        assert content_type.startswith("multipart/form-data; boundary=")
        body = BytesParser(policy=default).parsebytes(
            f"Content-Type: {content_type}\r\n\r\n".encode() + request.content
        )
        assert all(part.get_filename() is None for part in body.iter_parts())
        fields = {
            part.get_param("name", header="content-disposition"): part.get_payload(decode=True)
            for part in body.iter_parts()
        }
        assert fields == {
            "model": model,
            "input_width": b"3",
            "input_height": b"2",
            "output_width": b"6",
            "output_height": b"4",
            "output_format": b"jpeg",
            "crop_to_fill": b"false",
        }
        return httpx.Response(200, json=estimates)

    async def exercise():
        async with Session(
            "topaz",
            config=TopazConfig(api_key="session-key", base_url="https://topaz.test"),
            transport=httpx.MockTransport(respond),
        ) as session:
            assert await session.estimate(job) == estimates

    asyncio.run(exercise())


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
def test_credits_preserves_provider_error_details():
    """A credits failure retains the provider status, code and message."""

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
            assert raised.value.message == "Bad session-secret"

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-125")
@pytest.mark.req("SP-GEVANNI-37")
def test_fal_upload_uses_session_authentication_and_cdn_token(tmp_path):
    """Core uses the configured key to obtain the CDN token and sends it on upload."""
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

    asyncio.run(exercise())
    assert len(calls) == 2
