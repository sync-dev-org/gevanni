import asyncio
import hashlib
import json

import httpx
import pytest
from task_support import artifact_bytes, run_task

from gevanni.core import (
    AcceptedInteractionError,
    APIError,
    FalConfig,
    InteractionReference,
    InteractionReferenceRequiredError,
    JobValidationError,
    Session,
)
from gevanni.core.http import RestClient, RetryPolicy
from gevanni.core.providers.fal import FalProvider
from gevanni.server import Job

TEXT = "alibaba/qwen-image-3/text-to-image"
EDIT = "alibaba/qwen-image-3/edit"
VIDEO = "kling/v4/flash/reference-to-video"


@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.req("SP-GEVANNI-37")
@pytest.mark.parametrize(
    ("run_host", "queue_host", "base_url", "expected"),
    [
        (None, None, None, "https://queue.fal.run/"),
        ("run.test", None, None, "https://queue.run.test/"),
        ("run.test", "queue.test", None, "https://queue.test/"),
        ("run.test", "queue.test", "http://explicit.test/prefix", "http://explicit.test/prefix/"),
    ],
)
def test_settings_follow_queue_host_conventions_and_explicit_precedence(
    monkeypatch, run_host, queue_host, base_url, expected
):
    """Explicit settings win and absent queue hosts follow the API's environment convention."""
    monkeypatch.setenv("FAL_KEY", "environment-key")
    for name, value in (("FAL_RUN_HOST", run_host), ("FAL_QUEUE_RUN_HOST", queue_host)):
        if value is None:
            monkeypatch.delenv(name, raising=False)
        else:
            monkeypatch.setenv(name, value)
    config = FalConfig(api_key="explicit-key", base_url=base_url).resolved()
    assert config.base_url == expected
    assert config.api_key == "explicit-key"
    assert FalConfig().resolved().api_key == "environment-key"
    assert config.upload_base_url == "https://rest.fal.ai/"
    assert "explicit-key" not in repr(config)


@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.parametrize("expiration", [0, -1, True, 1.5])
def test_expiration_requires_positive_whole_seconds(expiration):
    """The provider's object lifetime cannot be zero, negative, boolean or fractional."""
    with pytest.raises(ValueError):
        FalConfig(api_key="test-key", output_expiration_seconds=expiration).resolved()


@pytest.mark.req("SP-GEVANNI-2")
@pytest.mark.req("SP-GEVANNI-26")
@pytest.mark.req("SP-GEVANNI-46")
@pytest.mark.req("SP-GEVANNI-47")
@pytest.mark.req("SP-GEVANNI-49")
@pytest.mark.parametrize(
    ("app_id", "extra", "file_type", "mime", "suffix"),
    [
        (TEXT, {}, "images", "image/png", ".png"),
        (EDIT, {"image_urls": ["https://input.test/reference.png"]}, "images", "image/png", ".png"),
        (VIDEO, {"image_urls": ["https://input.test/reference.png"]}, "video", "video/mp4", ".mp4"),
    ],
)
def test_representative_models_submit_poll_retrieve_and_save(
    tmp_path, app_id, extra, file_type, mime, suffix
):
    """All three models use shared execution and storage with provider-specific queue routing."""
    requests = []
    statuses = iter(["IN_PROGRESS", "COMPLETED"])

    def respond(request):
        requests.append(request)
        if request.url.host == "cdn.test":
            assert "Authorization" not in request.headers
            return httpx.Response(200, content=b"generated media")
        assert request.headers["Authorization"] == "Key test-key"
        if request.method == "POST":
            assert request.url.path == f"/prefix/{app_id}"
            payload = json.loads(request.content)
            assert payload["prompt"] == "Draw"
            assert payload.get("seed") == (17 if app_id != VIDEO else None)
            assert "app_id" not in payload
            return httpx.Response(
                200,
                json={
                    "request_id": "generation-1",
                    "status": "IN_QUEUE",
                    "status_url": "https://queue.test/prefix/accepted/requests/generation-1/status",
                    "cancel_url": "https://queue.test/prefix/accepted/requests/generation-1/cancel",
                    "response_url": "https://queue.test/prefix/accepted/requests/generation-1",
                },
            )
        if request.url.path.endswith("/status"):
            assert request.url.path == "/prefix/accepted/requests/generation-1/status"
            return httpx.Response(
                200,
                json={
                    "status": next(statuses),
                    "request_id": "generation-1",
                    "response_url": "https://queue.test/prefix/accepted/requests/generation-1",
                    "metrics": {"inference_time": 1.2},
                },
            )
        assert request.url.path == "/prefix/accepted/requests/generation-1"
        file = {"url": "https://cdn.test/output" + suffix, "content_type": mime}
        return httpx.Response(
            200,
            json={
                file_type: [file] if file_type == "images" else file,
                "seed": 17,
                "expires_at": "2026-12-01T00:00:00Z",
            },
        )

    async def exercise():
        async with Session(
            "fal",
            config=FalConfig(api_key="test-key", base_url="https://queue.test/prefix"),
            transport=httpx.MockTransport(respond),
            poll_interval=0,
        ) as session:
            parameters = {"prompt": "Draw", **extra}
            if app_id != VIDEO:
                parameters["seed"] = 17
            result = await run_task(session, Job(app_id=app_id, parameters=parameters))
            assert (result.request_id, result.status, result.provider_status) == (
                "generation-1",
                "completed",
                "COMPLETED",
            )
            assert result.reference.model == app_id
            assert result.reference.status_url.endswith("accepted/requests/generation-1/status")
            assert result.metadata["seed"] == 17
            assert result.metadata["expires_at"] == "2026-12-01T00:00:00Z"
            assert result.metadata["metrics"] == {"inference_time": 1.2}
            artifact = result.artifacts[0]
            assert artifact.mime_type == mime
            assert await artifact_bytes(artifact) == b"generated media"

    asyncio.run(exercise())
    assert [r.method for r in requests] == ["POST", "GET", "GET", "GET", "GET"]


@pytest.mark.req("SP-GEVANNI-49")
@pytest.mark.parametrize(
    ("app_id", "parameters", "payload", "expected"),
    [
        pytest.param(
            "sonilo/v1.1/text-to-music",
            {"prompt": "Music", "num_samples": 3},
            {
                "audio": {"url": "https://cdn.test/a.mp3", "content_type": "audio/mpeg"},
                "audios": [
                    {"url": "https://cdn.test/a.mp3", "content_type": "audio/mp3"},
                    {"url": "https://cdn.test/b.mp3", "content_type": "audio/mpeg"},
                    {"url": "https://cdn.test/c.mp3", "content_type": "audio/mpeg"},
                ],
            },
            [
                ("audio/mpeg", b"https://cdn.test/a.mp3"),
                ("audio/mpeg", b"https://cdn.test/b.mp3"),
                ("audio/mpeg", b"https://cdn.test/c.mp3"),
            ],
            marks=pytest.mark.req("SP-GEVANNI-36"),
            id="sonilo",
        ),
        pytest.param(
            "mureka/v9/generate/instrumental",
            {"prompt": "Music"},
            {
                "audio": {"url": "http://cdn.test/track.mp3", "content_type": "audio/mpeg"},
                "wav_audio": {"url": "https://cdn.test/track.wav", "content_type": "audio/wav"},
                "flac_audio": {"url": "https://cdn.test/track.flac", "content_type": "audio/flac"},
                "songs": [
                    {
                        "audio": {"url": "http://cdn.test/track.mp3", "content_type": "audio/mpeg"},
                        "wav_audio": {
                            "url": "https://cdn.test/track.wav",
                            "content_type": "audio/wav",
                        },
                        "flac_audio": {
                            "url": "https://cdn.test/track.flac",
                            "content_type": "audio/flac",
                        },
                    }
                ],
            },
            [
                ("audio/mpeg", b"http://cdn.test/track.mp3"),
                ("audio/wav", b"https://cdn.test/track.wav"),
                ("audio/flac", b"https://cdn.test/track.flac"),
            ],
            marks=pytest.mark.req("SP-GEVANNI-36"),
            id="mureka",
        ),
        pytest.param(
            TEXT,
            {"prompt": "Draw", "num_images": 3},
            {
                "images": [
                    {
                        "url": "https://cdn.test/image.png?token=first",
                        "content_type": "image/png",
                    },
                    {
                        "url": "https://cdn.test/image.png?token=second",
                        "content_type": "image/png",
                    },
                    {"url": "http://cdn.test/image.png?token=first", "content_type": "image/png"},
                ]
            },
            [
                ("image/png", b"https://cdn.test/image.png?token=first"),
                ("image/png", b"https://cdn.test/image.png?token=second"),
                ("image/png", b"http://cdn.test/image.png?token=first"),
            ],
            marks=pytest.mark.req("SP-GEVANNI-192"),
            id="distinct-urls",
        ),
        pytest.param(
            TEXT,
            {"prompt": "Draw", "num_images": 3, "sync_mode": True},
            {
                "images": [
                    {"url": "data:image/png;base64,UE5H"},
                    {"url": "data:image/png;base64,UE5H"},
                    {"url": "data:image/png;base64,b3RoZXI="},
                ]
            },
            [("image/png", b"PNG"), ("image/png", b"PNG"), ("image/png", b"other")],
            marks=pytest.mark.req("SP-GEVANNI-192"),
            id="repeated-inline-data",
        ),
    ],
)
def test_artifacts_preserve_output_order_and_collapse_repeated_remote_urls(
    app_id, parameters, payload, expected
):
    """Repeated remote URLs yield the first file once; distinct and inline outputs retain order."""

    def respond(request):
        if request.url.host == "cdn.test":
            return httpx.Response(200, content=str(request.url).encode())
        assert request.url.host == "queue.test"
        if request.method == "POST":
            return httpx.Response(200, json={"request_id": "generated", "status": "COMPLETED"})
        return httpx.Response(200, json=payload)

    async def exercise():
        async with Session(
            "fal",
            config=FalConfig(api_key="test-key", base_url="https://queue.test"),
            transport=httpx.MockTransport(respond),
        ) as session:
            result = await run_task(session, Job(app_id=app_id, parameters=parameters))
            assert result.status == "completed"
            assert {key: result.metadata[key] for key in payload} == payload
            actual = [
                (artifact.mime_type, await artifact_bytes(artifact))
                for artifact in result.artifacts
            ]
            assert actual == expected

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-47")
@pytest.mark.parametrize("app_id", [TEXT, VIDEO])
def test_fetch_routes_a_model_reference_without_the_endpoint_subpath(app_id):
    """Recovery uses the app's owner and alias rather than the model's endpoint suffix."""
    expected = "/" + "/".join(app_id.split("/")[:2]) + "/requests/stored/status"

    def respond(request):
        assert request.url.path == expected
        return httpx.Response(200, json={"status": "IN_QUEUE", "queue_position": 2})

    async def exercise():
        async with Session(
            "fal", config=FalConfig(api_key="test-key"), transport=httpx.MockTransport(respond)
        ) as session:
            with pytest.raises(InteractionReferenceRequiredError):
                await session.fetch("stored")
            result = await session.fetch(InteractionReference("stored", model=app_id))
            assert result.status == "in_progress"
            assert result.provider_status == "IN_QUEUE"
            assert result.metadata["queue_position"] == 2

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-48")
@pytest.mark.parametrize(
    ("acknowledgement", "confirmed"),
    [("OK", "CANCELLED"), ("CANCELLATION_REQUESTED", "IN_PROGRESS")],
)
def test_cancel_reports_the_observed_state_after_acknowledgement(acknowledgement, confirmed):
    """A cancellation acknowledgement does not imply the generation actually stopped."""
    requests = []

    def respond(request):
        requests.append(request)
        if request.method == "PUT":
            assert request.url.path == "/retained/cancel"
            return httpx.Response(202, json={"status": acknowledgement})
        assert request.url.path == "/retained/status"
        return httpx.Response(200, json={"status": confirmed})

    async def exercise():
        async with Session(
            "fal",
            config=FalConfig(api_key="test-key", base_url="https://queue.test"),
            transport=httpx.MockTransport(respond),
        ) as session:
            result = await session.cancel(
                InteractionReference(
                    "stored",
                    model=TEXT,
                    status_url="https://queue.test/retained/status",
                    cancel_url="https://queue.test/retained/cancel",
                )
            )
            assert result.status == ("cancelled" if confirmed == "CANCELLED" else "in_progress")
            assert result.provider_status == confirmed

    asyncio.run(exercise())
    assert len(requests) == 2


@pytest.mark.req("SP-GEVANNI-47")
@pytest.mark.req("SP-GEVANNI-52")
def test_result_failure_retains_the_accepted_reference_and_completed_state():
    """A failed result retrieval preserves the accepted ID and last observed provider state."""

    def respond(request):
        if request.url.path.endswith("/status"):
            return httpx.Response(
                200, json={"status": "COMPLETED", "metrics": {"inference_time": 3}}
            )
        return httpx.Response(
            422,
            json={"detail": [{"type": "content_policy_violation", "msg": "Declined"}]},
            headers={"X-Fal-Needs-Retry": "false"},
        )

    async def exercise():
        async with Session(
            "fal", config=FalConfig(api_key="test-key"), transport=httpx.MockTransport(respond)
        ) as session:
            with pytest.raises(AcceptedInteractionError) as caught:
                await session.fetch(InteractionReference("stored", model=TEXT))
            error = caught.value
            assert error.request_id == "stored"
            assert error.status == "completed"
            assert error.reference.model == TEXT
            assert error.result.provider_status == "COMPLETED"
            assert error.result.metadata["metrics"] == {"inference_time": 3}
            assert isinstance(error.cause, APIError)
            assert error.cause.code == "content_policy_violation"

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-38")
@pytest.mark.req("SP-GEVANNI-6")
def test_local_nested_inputs_upload_without_authenticating_the_presigned_put(tmp_path):
    """Unavailable CDN tokens fall back to ASCII-named inputs with unauthenticated storage PUTs."""
    path = tmp_path / "日本語.png"
    path.write_bytes(b"PNG")
    requests = []
    ascii_name = "asset-" + hashlib.sha256("日本語".encode()).hexdigest()[:8] + ".png"

    def respond(request):
        requests.append(request)
        if request.url.host == "storage.test":
            if request.url.path == "/prefix/storage/auth/token":
                assert dict(request.url.params) == {"storage_type": "fal-cdn-v3"}
                assert request.headers["Authorization"] == "Key test-key"
                assert json.loads(request.content) == {}
                return httpx.Response(503, json={"detail": "CDN token unavailable"})
            assert request.url.path == "/prefix/storage/upload/initiate"
            assert dict(request.url.params) == {"storage_type": "gcs"}
            assert request.headers["Authorization"] == "Key test-key"
            assert json.loads(request.content) == {
                "file_name": ascii_name,
                "content_type": "image/png",
            }
            assert "X-Fal-Object-Lifecycle-Preference" not in request.headers
            return httpx.Response(
                200,
                json={
                    "upload_url": "https://put.test/input",
                    "file_url": "https://cdn.test/reference.png",
                },
            )
        if request.url.host == "put.test":
            assert request.method == "PUT"
            assert "Authorization" not in request.headers
            assert request.headers["Content-Type"] == "image/png"
            assert request.content == b"PNG"
            return httpx.Response(200)
        assert request.url.host == "queue.test"
        assert json.loads(request.headers["X-Fal-Object-Lifecycle-Preference"]) == {
            "expiration_duration_seconds": 300
        }
        payload = json.loads(request.content)
        assert payload["elements"] == [{"frontal_image_url": "https://cdn.test/reference.png"}]
        return httpx.Response(200, json={"request_id": "new", "status": "IN_QUEUE"})

    async def exercise():
        config = FalConfig(
            api_key="test-key",
            base_url="https://queue.test",
            upload_base_url="https://storage.test/prefix",
            output_expiration_seconds=300,
        )
        async with RestClient(config.base_url, transport=httpx.MockTransport(respond)) as client:
            provider = FalProvider(client, config=config.resolved())
            job = Job.from_mapping(
                {
                    "app_id": VIDEO,
                    "parameters": {
                        "prompt": "Move",
                        "elements": [{"frontal_image_url": path.name}],
                    },
                },
                base_dir=tmp_path,
            )
            interaction = await provider.create(job, provider.validate(job))
            assert interaction.request_id == "new"

    asyncio.run(exercise())
    assert [r.method for r in requests] == ["POST", "POST", "PUT", "POST"]
    assert path.read_bytes() == b"PNG"


@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.req("SP-GEVANNI-26")
@pytest.mark.req("SP-GEVANNI-187")
@pytest.mark.parametrize("symlink", [False, True], ids=["file", "symlink"])
def test_local_job_input_uses_a_cdn_token_and_submits_the_uploaded_url(tmp_path, symlink):
    """The CDN receives the written input name and MIME with the file's bytes and a token."""
    path = tmp_path / "日本語.png"
    if symlink:
        source = tmp_path / "image"
        source.write_bytes(b"PNG")
        path.symlink_to(source.name)
    else:
        path.write_bytes(b"PNG")
    requests = []
    ascii_name = "asset-" + hashlib.sha256("日本語".encode()).hexdigest()[:8] + ".png"

    def respond(request):
        requests.append(request)
        if request.url.host == "storage.test":
            assert request.method == "POST"
            assert request.url.path == "/prefix/storage/auth/token"
            assert dict(request.url.params) == {"storage_type": "fal-cdn-v3"}
            assert request.headers["Authorization"] == "Key test-key"
            assert request.headers["Accept"] == "application/json"
            assert json.loads(request.content) == {}
            return httpx.Response(
                200,
                json={
                    "token": "cdn-token",
                    "token_type": "Bearer",
                    "base_url": "https://multipart.test",
                    "expires_at": "9999-01-01T00:00:00+00:00",
                },
            )
        if request.url.host == "v3.fal.media":
            assert request.url.path == "/files/upload"
            assert request.method == "POST"
            assert request.headers["Authorization"] == "Bearer cdn-token"
            assert "X-Fal-Object-Lifecycle-Preference" not in request.headers
            assert request.content == b"PNG"
            return httpx.Response(200, json={"access_url": "https://cdn.test/reference.png"})
        assert request.url.host == "queue.test"
        assert request.headers["Authorization"] == "Key test-key"
        if request.method == "POST":
            assert json.loads(request.content)["image_urls"] == ["https://cdn.test/reference.png"]
            return httpx.Response(
                200,
                json={
                    "request_id": "created",
                    "status": "COMPLETED",
                    "response_url": "https://queue.test/result",
                },
            )
        return httpx.Response(200, json={"images": [{"url": "data:image/png;base64,UE5H"}]})

    async def exercise():
        async with Session(
            "fal",
            config=FalConfig(
                api_key="test-key",
                base_url="https://queue.test",
                upload_base_url="https://storage.test/prefix",
            ),
            transport=httpx.MockTransport(respond),
        ) as session:
            job = Job.from_mapping(
                {"app_id": EDIT, "parameters": {"prompt": "Edit", "image_urls": [path.name]}},
                base_dir=tmp_path,
            )
            result = await run_task(session, job)
            assert result.status == "completed"
            assert await artifact_bytes(result.artifacts[0]) == b"PNG"

    asyncio.run(exercise())
    assert [request.method for request in requests] == ["POST", "POST", "POST", "GET"]
    upload = requests[1]
    assert (upload.headers["X-Fal-File-Name"], upload.headers["Content-Type"]) == (
        ascii_name,
        "image/png",
    )
    assert path.read_bytes() == b"PNG"


@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.req("SP-GEVANNI-26")
@pytest.mark.parametrize("expired", [False, True])
def test_upload_tokens_are_reused_until_their_expiration(tmp_path, expired):
    """Uploads reuse a valid token and obtain a replacement once its server expiry has passed."""
    path = tmp_path / "sample.png"
    path.write_bytes(b"PNG")
    tokens = []
    uploads = []

    def respond(request):
        if request.url.path == "/storage/auth/token":
            assert request.headers["Authorization"] == "Key test-key"
            token = f"cdn-token-{len(tokens) + 1}"
            tokens.append(token)
            return httpx.Response(
                200,
                json={
                    "token": token,
                    "token_type": "Bearer",
                    "base_url": "https://multipart.test",
                    "expires_at": "2000-01-01T00:00:00+00:00"
                    if expired and len(tokens) == 1
                    else "9999-01-01T00:00:00+00:00",
                },
            )
        assert str(request.url) == "https://v3.fal.media/files/upload"
        assert request.headers["Authorization"] == f"Bearer {tokens[-1]}"
        uploads.append(request.content)
        return httpx.Response(200, json={"access_url": "https://cdn.test/sample.png"})

    async def exercise():
        async with RestClient(
            "https://queue.test", transport=httpx.MockTransport(respond)
        ) as client:
            provider = FalProvider(client, config=FalConfig(api_key="test-key").resolved())
            for _ in range(3):
                assert await provider.upload_file(path) == "https://cdn.test/sample.png"

    asyncio.run(exercise())
    assert len(tokens) == (2 if expired else 1)
    assert uploads == [b"PNG"] * 3


@pytest.mark.req("SP-GEVANNI-26")
def test_concurrent_uploads_share_a_single_valid_token(tmp_path):
    """Concurrent inputs wait for one token acquisition and upload separately."""
    path = tmp_path / "sample.png"
    path.write_bytes(b"PNG")
    tokens = []
    uploads = []

    async def respond(request):
        if request.url.path == "/storage/auth/token":
            tokens.append(request)
            await asyncio.sleep(0)
            return httpx.Response(
                200,
                json={
                    "token": "cdn-token",
                    "token_type": "Bearer",
                    "base_url": "https://multipart.test",
                    "expires_at": "9999-01-01T00:00:00+00:00",
                },
            )
        assert str(request.url) == "https://v3.fal.media/files/upload"
        assert request.headers["Authorization"] == "Bearer cdn-token"
        uploads.append(request.content)
        return httpx.Response(200, json={"access_url": "https://cdn.test/sample.png"})

    async def exercise():
        async with RestClient(
            "https://queue.test", transport=httpx.MockTransport(respond)
        ) as client:
            provider = FalProvider(client, config=FalConfig(api_key="test-key").resolved())
            urls = await asyncio.gather(*(provider.upload_file(path) for _ in range(3)))
            assert urls == ["https://cdn.test/sample.png"] * 3

    asyncio.run(exercise())
    assert len(tokens) == 1
    assert uploads == [b"PNG"] * 3


@pytest.mark.req("SP-GEVANNI-26")
@pytest.mark.req("SP-GEVANNI-53")
@pytest.mark.parametrize("failure", [401, 403, 429, 503, "transport", "payload"])
def test_cdn_failures_fall_back_once_and_retry_only_the_presigned_put(tmp_path, failure):
    """Every primary failure switches storage once; only the identical idempotent PUT is retried."""
    path = tmp_path / "sample.png"
    path.write_bytes(b"PNG")
    requests = []
    puts = []
    sleeps = []

    async def sleep(delay):
        sleeps.append(delay)

    def respond(request):
        requests.append(request)
        if request.url.path == "/storage/auth/token":
            return httpx.Response(
                200,
                json={
                    "token": "cdn-token",
                    "token_type": "Bearer",
                    "base_url": "https://multipart.test",
                    "expires_at": "9999-01-01T00:00:00+00:00",
                },
            )
        if request.url.host == "v3.fal.media":
            assert request.headers["Authorization"] == "Bearer cdn-token"
            assert request.content == b"PNG"
            if failure == "transport":
                raise httpx.ReadError("CDN interrupted", request=request)
            if failure == "payload":
                return httpx.Response(200, json={})
            return httpx.Response(failure, json={"detail": "CDN unavailable"})
        if request.url.host == "rest.fal.ai":
            assert request.url.path == "/storage/upload/initiate"
            assert request.headers["Authorization"] == "Key test-key"
            assert dict(request.url.params) == {"storage_type": "gcs"}
            return httpx.Response(
                200,
                json={"upload_url": "https://put.test/input", "file_url": "https://cdn.test/input"},
            )
        assert str(request.url) == "https://put.test/input"
        assert "Authorization" not in request.headers
        assert request.content == b"PNG"
        puts.append(request)
        return (
            httpx.Response(503, headers={"Retry-After": "2"})
            if len(puts) == 1
            else httpx.Response(200)
        )

    async def exercise():
        async with RestClient(
            "https://queue.test",
            error_parser=FalProvider.parse_error,
            retry_policy=RetryPolicy(delay=0, jitter=0),
            sleep=sleep,
            transport=httpx.MockTransport(respond),
        ) as client:
            provider = FalProvider(client, config=FalConfig(api_key="test-key").resolved())
            assert await provider.upload_file(path) == "https://cdn.test/input"

    asyncio.run(exercise())
    assert [request.method for request in requests] == ["POST", "POST", "POST", "PUT", "PUT"]
    assert sleeps == [2.0]


@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.req("SP-GEVANNI-26")
@pytest.mark.req("SP-GEVANNI-53")
@pytest.mark.parametrize("extra_byte", [0, 1])
def test_files_above_100_mib_use_multipart_parts_etags_and_refreshed_tokens(tmp_path, extra_byte):
    """Only files above 100 MiB use token-authenticated 10 MiB parts and ETags before completion."""
    chunk_size = 10 * 1024 * 1024
    path = tmp_path / "large.bin"
    size = 100 * 1024 * 1024 + extra_byte
    with path.open("wb") as file:
        file.truncate(size)
        for number, start in enumerate(range(0, size, chunk_size), 1):
            file.seek(start)
            file.write(bytes([number]))
    token_count = 0
    routes = []
    parts = []
    put_attempts = []
    sleeps = []

    async def sleep(delay):
        sleeps.append(delay)

    def respond(request):
        nonlocal token_count
        routes.append((request.method, request.url.host, request.url.path))
        if request.url.path == "/storage/auth/token":
            assert request.headers["Authorization"] == "Key test-key"
            token_count += 1
            return httpx.Response(
                200,
                json={
                    "token": f"cdn-token-{token_count}",
                    "token_type": "Bearer",
                    "base_url": "https://multipart.test/prefix",
                    "expires_at": "2000-01-01T00:00:00+00:00"
                    if extra_byte and token_count == 1
                    else "9999-01-01T00:00:00+00:00",
                },
            )
        assert request.headers["Authorization"] == f"Bearer cdn-token-{token_count}"
        if request.url.host == "v3.fal.media":
            assert not extra_byte
            assert request.url.path == "/files/upload"
            assert len(request.content) == size
            assert request.content.count(0) == size - 10
            return httpx.Response(200, json={"access_url": "https://cdn.test/input"})
        if request.url.path == "/prefix/files/upload/multipart":
            assert extra_byte
            assert request.headers["X-Fal-File-Name"] == path.name
            assert request.headers["Content-Type"] == "application/octet-stream"
            assert request.content == b""
            return httpx.Response(
                200, json={"access_url": "https://cdn.test/input", "uploadId": "upload-1"}
            )
        assert request.url.host == "cdn.test"
        if request.url.path.endswith("/complete"):
            assert request.method == "POST"
            assert json.loads(request.content) == {"parts": parts}
            assert [part["partNumber"] for part in parts] == list(range(1, 12))
            return httpx.Response(200)
        number = int(request.url.path.rsplit("/", 1)[1])
        assert request.method == "PUT"
        assert request.url.path == f"/input/multipart/upload-1/{number}"
        assert request.headers["Accept-Encoding"] == "identity"
        assert request.headers["Content-Type"] == "application/octet-stream"
        assert len(request.content) == (chunk_size if number <= 10 else 1)
        assert request.content[0] == number
        assert request.content.count(0) == len(request.content) - 1
        put_attempts.append(number)
        if number == 2 and put_attempts.count(2) == 1:
            return httpx.Response(503, json={"detail": "Busy"}, headers={"Retry-After": "2"})
        etag = f'"etag-{number}"'
        parts.append({"partNumber": number, "etag": etag})
        return httpx.Response(200, headers={"ETag": etag})

    async def exercise():
        async with RestClient(
            "https://queue.test",
            error_parser=FalProvider.parse_error,
            retry_policy=RetryPolicy(delay=0, jitter=0),
            sleep=sleep,
            transport=httpx.MockTransport(respond),
        ) as client:
            provider = FalProvider(client, config=FalConfig(api_key="test-key").resolved())
            assert await provider.upload_file(path) == "https://cdn.test/input"

    asyncio.run(exercise())
    assert path.stat().st_size == size
    assert token_count == (2 if extra_byte else 1)
    assert len(routes) == (16 if extra_byte else 2)
    assert sleeps == ([2.0] if extra_byte else [])


@pytest.mark.req("SP-GEVANNI-26")
@pytest.mark.req("SP-GEVANNI-52")
@pytest.mark.req("SP-GEVANNI-53")
@pytest.mark.parametrize("stage", ["token", "initiate", "part", "complete"])
def test_multipart_failures_do_not_fall_back_or_replay_creation_posts(tmp_path, stage):
    """Multipart failures retain HTTP details and stop without starting a second storage upload."""
    path = tmp_path / "large.bin"
    with path.open("wb") as file:
        file.truncate(100 * 1024 * 1024 + 1)
    stages = []

    def respond(request):
        if request.url.path == "/storage/auth/token":
            current = "token"
            response = httpx.Response(
                200,
                json={
                    "token": "cdn-token",
                    "token_type": "Bearer",
                    "base_url": "https://multipart.test",
                    "expires_at": "9999-01-01T00:00:00+00:00",
                },
            )
        elif request.url.path == "/files/upload/multipart":
            current = "initiate"
            response = httpx.Response(
                200, json={"access_url": "https://cdn.test/input", "uploadId": "upload-1"}
            )
        elif request.method == "PUT":
            current = "part"
            response = httpx.Response(200, headers={"ETag": '"part-etag"'})
        else:
            assert request.url.path == "/input/multipart/upload-1/complete"
            current = "complete"
            response = httpx.Response(200)
        stages.append(current)
        if current == stage:
            return httpx.Response(
                503,
                json={"detail": f"{stage} unavailable", "type": "unavailable"},
                headers={"X-Fal-Request-Id": f"{stage}-request"},
            )
        return response

    async def exercise():
        async with RestClient(
            "https://queue.test",
            error_parser=FalProvider.parse_error,
            retry_policy=RetryPolicy(delay=0, jitter=0),
            transport=httpx.MockTransport(respond),
        ) as client:
            provider = FalProvider(client, config=FalConfig(api_key="test-key").resolved())
            with pytest.raises(httpx.HTTPStatusError) as caught:
                await provider.upload_file(path)
            assert caught.value.response.status_code == 503
            assert caught.value.response.headers["X-Fal-Request-Id"] == f"{stage}-request"
            assert provider.parse_error(503, caught.value.response.json(), {}).code == "unavailable"

    asyncio.run(exercise())
    assert stages.count(stage) == (3 if stage == "part" else 1)
    assert stages[-1] == stage


@pytest.mark.req("SP-GEVANNI-52")
@pytest.mark.req("SP-GEVANNI-53")
@pytest.mark.parametrize(
    ("body", "headers", "status", "code", "message", "retryable"),
    [
        (
            {"detail": "Busy", "error_type": "request_timeout"},
            {"X-Fal-Needs-Retry": "true"},
            504,
            "request_timeout",
            "Busy",
            True,
        ),
        (
            {"detail": [{"type": "image_too_large", "msg": "Too large", "input": "private"}]},
            {"X-Fal-Needs-Retry": "false"},
            500,
            "image_too_large",
            "Too large",
            False,
        ),
        ({"detail": "No credits"}, {}, 403, None, "No credits", False),
        ({"detail": "Too many requests"}, {}, 429, None, "Too many requests", True),
        ({"detail": "No"}, {"X-Fal-Error-Type": "forbidden"}, 403, "forbidden", "No", False),
        ({"detail": "Busy"}, {"X-Fal-Needs-Retry": "1"}, 422, None, "Busy", True),
        ({"detail": "Stopped"}, {"X-Fal-Needs-Retry": "0"}, 503, None, "Stopped", False),
    ],
)
def test_error_parser_returns_provider_details_and_retry_decisions(
    body, headers, status, code, message, retryable
):
    """Structured model and request failures use one interpretation for errors and retries."""
    details = FalProvider.parse_error(
        status, body, httpx.Headers({"X-Fal-Request-Id": "http-1", **headers})
    )
    assert (details.code, details.message, details.request_id, details.retryable) == (
        code,
        message,
        "http-1",
        retryable,
    )
    assert "private" not in (details.message or "")


@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.req("SP-GEVANNI-52")
@pytest.mark.parametrize(
    ("status", "retryable"), [(400, False), (401, False), (429, True), (503, True)]
)
@pytest.mark.parametrize("list_detail", [False, True], ids=["object", "array"])
@pytest.mark.parametrize(
    ("invalid_code", "invalid_message"),
    [({"value": "bad"}, {}), (["bad"], []), (1.5, 42), (True, False), (None, None), ("", "")],
    ids=["object", "array", "number", "boolean", "null", "empty"],
)
def test_generation_error_omits_unusable_provider_details(
    status, retryable, list_detail, invalid_code, invalid_message
):
    """Unusable fal details leave the same HTTP status, retry decision and request ID."""
    valid = {"type": "rejected", "msg": "Request rejected"}
    invalid = {
        "type": invalid_code,
        "code": invalid_code,
        "msg": invalid_message,
        "message": invalid_message,
    }
    bodies = iter(
        [
            {"detail": [valid] if list_detail else valid},
            {"detail": [invalid] if list_detail else invalid, "error_type": invalid_code},
        ]
    )

    def respond(request):
        assert request.method == "POST"
        return httpx.Response(status, json=next(bodies), headers={"X-Fal-Request-ID": "http-1"})

    async def exercise():
        async with Session(
            "fal",
            config=FalConfig(api_key="test-key", base_url="https://queue.test"),
            transport=httpx.MockTransport(respond),
        ) as session:
            for expected in [("rejected", "Request rejected"), (None, None)]:
                with pytest.raises(APIError) as caught:
                    await run_task(session, Job(app_id=TEXT, parameters={"prompt": "Draw"}))
                error = caught.value
                assert (error.status_code, error.retryable, error.request_id) == (
                    status,
                    retryable,
                    "http-1",
                )
                assert (error.code, error.message) == expected

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.req("SP-GEVANNI-52")
@pytest.mark.parametrize(
    ("body", "headers", "code", "message"),
    [
        pytest.param(
            {"error_type": [], "type": "body-type", "detail": {"type": {}, "msg": []}},
            {"X-Fal-Error-Type": "header-type"},
            "header-type",
            None,
            id="header-fallback",
        ),
        pytest.param(
            {
                "error_type": "body-type",
                "detail": {"type": True, "code": 0, "msg": "", "message": "Rejected"},
            },
            {},
            0,
            "Rejected",
            id="detail-fallback",
        ),
        pytest.param(
            {
                "error_type": "body-type",
                "detail": [
                    None,
                    {"type": {}, "msg": ""},
                    {"type": 7, "msg": "First"},
                    {"msg": "Second"},
                ],
            },
            {},
            7,
            "First; Second",
            id="array-fallback",
        ),
        pytest.param(
            {"error_type": 0, "detail": ""},
            {"X-Fal-Error-Type": "header-type"},
            0,
            None,
            id="zero-error-type",
        ),
        pytest.param(
            {"error_type": True, "type": "body-type", "detail": "Rejected"},
            {"X-Fal-Error-Type": ""},
            "body-type",
            "Rejected",
            id="body-type-fallback",
        ),
    ],
)
def test_error_parser_selects_usable_fal_details(body, headers, code, message):
    """The fal parser skips unusable candidates and preserves the types of valid details."""
    details = FalProvider.parse_error(400, body, httpx.Headers(headers))
    assert (details.code, details.message) == (code, message)
    assert type(details.code) is type(code)


@pytest.mark.req("SP-GEVANNI-53")
def test_retryable_status_is_retried_but_creation_is_never_replayed():
    """The shared HTTP client retries declared transient polls and submits each creation once."""
    requests = []
    sleeps = []

    async def sleep(delay):
        sleeps.append(delay)

    def respond(request):
        requests.append(request)
        if request.method == "GET" and len(requests) == 2:
            return httpx.Response(200, json={"status": "IN_QUEUE"})
        return httpx.Response(
            503,
            json={"detail": "Overloaded"},
            headers={"X-Fal-Needs-Retry": "true", "Retry-After": "3"},
        )

    async def exercise():
        async with RestClient(
            "https://queue.test",
            error_parser=FalProvider.parse_error,
            retry_policy=RetryPolicy(delay=0, jitter=0),
            sleep=sleep,
            transport=httpx.MockTransport(respond),
        ) as client:
            provider = FalProvider(client, config=FalConfig(api_key="test-key").resolved())
            result = await provider.fetch(InteractionReference("stored", model=TEXT))
            assert result.status == "in_progress"
            job = Job(app_id=TEXT, parameters={"prompt": "Draw"})
            with pytest.raises(httpx.HTTPStatusError):
                await provider.create(job, provider.validate(job))

    asyncio.run(exercise())
    assert [r.method for r in requests] == ["GET", "GET", "POST"]
    assert sleeps == [3.0]


@pytest.mark.req("SP-GEVANNI-39")
def test_validation_and_api_failures_keep_their_reported_values(monkeypatch):
    """Validation reports the user's filename and typed failures keep the provider's details."""
    key = "synthetic-private-key"
    monkeypatch.setenv("FAL_KEY", key)
    with pytest.raises(JobValidationError) as caught:
        Session("fal").validate(
            Job(app_id=EDIT, parameters={"prompt": "Edit", "image_urls": [f"missing-{key}.png"]})
        )
    assert f"missing-{key}.png" in str(caught.value.issues)

    async def exercise():
        async with Session(
            "fal",
            config=FalConfig(api_key=key),
            transport=httpx.MockTransport(
                lambda request: httpx.Response(
                    400, json={"detail": f"invalid {key}", "error_type": key}
                )
            ),
        ) as session:
            with pytest.raises(APIError) as caught:
                await run_task(session, Job(app_id=TEXT, parameters={"prompt": "Draw"}))
            assert caught.value.code == key
            assert caught.value.message == f"invalid {key}"

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-2")
def test_sync_mode_output_decodes_inline_media_without_a_download():
    """Qwen's synchronous-media option can return data URIs inside the queue result."""
    requests = []

    def respond(request):
        requests.append(request)
        if request.url.path.endswith("/status"):
            return httpx.Response(200, json={"status": "COMPLETED"})
        return httpx.Response(
            200,
            json={"images": [{"url": "data:image/png;base64,UE5H", "content_type": "image/png"}]},
        )

    async def exercise():
        async with Session(
            "fal", config=FalConfig(api_key="test-key"), transport=httpx.MockTransport(respond)
        ) as session:
            result = await session.fetch(InteractionReference("stored", model=TEXT))
            [artifact] = result.artifacts
            assert artifact.mime_type == "image/png"
            assert await artifact_bytes(artifact) == b"PNG"

    asyncio.run(exercise())
    assert len(requests) == 2


@pytest.mark.req("SP-GEVANNI-47")
def test_invalid_acceptance_status_keeps_the_new_request_reference():
    """A response accepted by the queue retains its ID even if its status cannot be interpreted."""

    def respond(request):
        return httpx.Response(
            200,
            json={
                "request_id": "accepted",
                "status": "UNRECOGNIZED",
                "status_url": "https://queue.fal.run/retained/status",
            },
        )

    async def exercise():
        async with Session(
            "fal", config=FalConfig(api_key="test-key"), transport=httpx.MockTransport(respond)
        ) as session:
            with pytest.raises(AcceptedInteractionError) as caught:
                await run_task(session, Job(app_id=TEXT, parameters={"prompt": "Draw"}))
            assert caught.value.request_id == "accepted"
            assert caught.value.reference.model == TEXT
            assert caught.value.reference.status_url == "https://queue.fal.run/retained/status"

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.req("SP-GEVANNI-46")
@pytest.mark.req("SP-GEVANNI-47")
@pytest.mark.req("SP-GEVANNI-48")
@pytest.mark.parametrize("operation", ["cancel", "fetch", "run"])
@pytest.mark.parametrize("cancellation_in_status", [True, False])
def test_queue_client_cancellation_returns_a_cancelled_result(operation, cancellation_in_status):
    """Queue cancellation is confirmed from status or the result while retaining its raw reason."""
    requests = []
    reference = InteractionReference("stored", model=TEXT)

    def respond(request):
        requests.append(request)
        if request.method == "POST":
            return httpx.Response(200, json={"request_id": "stored", "status": "IN_QUEUE"})
        if request.method == "PUT":
            assert request.url.path.endswith("/requests/stored/cancel")
            return httpx.Response(200, json={"status": "OK"})
        if request.url.path.endswith("/status"):
            payload = {"request_id": "stored", "status": "COMPLETED"}
            if cancellation_in_status:
                payload.update(error="Request cancelled", error_type="client_cancelled")
            return httpx.Response(200, json=payload)
        assert request.url.path.endswith("/requests/stored")
        return httpx.Response(
            499, json={"detail": "Request cancelled", "error_type": "client_cancelled"}
        )

    async def exercise():
        async with Session(
            "fal",
            config=FalConfig(api_key="test-key"),
            transport=httpx.MockTransport(respond),
            poll_interval=0,
        ) as session:
            if operation == "run":
                result = await run_task(session, Job(app_id=TEXT, parameters={"prompt": "Draw"}))
            else:
                result = await getattr(session, operation)(reference)
            assert result.status == "cancelled"
            assert result.provider_status == "COMPLETED"
            assert result.metadata["error_type"] == "client_cancelled"
            assert (
                result.metadata.get("error", result.metadata.get("detail")) == "Request cancelled"
            )
            assert result.reference == reference
            assert result.artifacts == ()

    asyncio.run(exercise())
    expected_methods = ["PUT"] if operation == "cancel" else ["POST"] if operation == "run" else []
    expected_methods += ["GET"] if cancellation_in_status else ["GET", "GET"]
    assert [request.method for request in requests] == expected_methods


@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.req("SP-GEVANNI-46")
def test_other_result_errors_with_status_499_remain_accepted_failures():
    """A disconnected client is not reported as a cancelled generation based only on HTTP 499."""

    def respond(request):
        if request.url.path.endswith("/status"):
            return httpx.Response(200, json={"status": "COMPLETED"})
        return httpx.Response(
            499, json={"detail": "Client disconnected", "error_type": "client_disconnected"}
        )

    async def exercise():
        async with Session(
            "fal", config=FalConfig(api_key="test-key"), transport=httpx.MockTransport(respond)
        ) as session:
            with pytest.raises(AcceptedInteractionError) as caught:
                await session.fetch(InteractionReference("stored", model=TEXT))
            assert caught.value.status == "completed"
            assert isinstance(caught.value.cause, APIError)
            assert caught.value.cause.status_code == 499
            assert caught.value.cause.code == "client_disconnected"

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.req("SP-GEVANNI-52")
@pytest.mark.req("SP-GEVANNI-53")
def test_queue_detail_error_type_becomes_the_nonretryable_api_error_code():
    """Invalid credentials retain the queue's error type and are not retried."""
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(401, json={"detail": "Invalid credentials", "type": "rejected_key"})

    async def exercise():
        async with Session(
            "fal", config=FalConfig(api_key="test-key"), transport=httpx.MockTransport(respond)
        ) as session:
            with pytest.raises(APIError) as caught:
                await run_task(session, Job(app_id=TEXT, parameters={"prompt": "Draw"}))
            assert caught.value.status_code == 401
            assert caught.value.code == "rejected_key"
            assert caught.value.message == "Invalid credentials"
            assert caught.value.retryable is False

    asyncio.run(exercise())
    assert len(requests) == 1


@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.req("SP-GEVANNI-46")
@pytest.mark.req("SP-GEVANNI-47")
@pytest.mark.req("SP-GEVANNI-48")
@pytest.mark.parametrize("operation", ["fetch", "cancel"])
@pytest.mark.parametrize(
    "body",
    [
        pytest.param(b"Request cancelled", id="non-json"),
        pytest.param(b'"Request cancelled"', id="json-string"),
        pytest.param(b"", id="empty"),
        pytest.param(b'["Request cancelled"]', id="json-array"),
    ],
)
def test_cancellation_header_preserves_the_result_without_an_object_body(operation, body):
    """A cancellation header confirms cancellation even without a usable JSON error object."""
    requests = []
    reference = InteractionReference(
        "stored",
        model=TEXT,
        status_url="https://queue.test/retained/status",
        cancel_url="https://queue.test/retained/cancel",
    )

    def respond(request):
        requests.append(request)
        if request.method == "PUT":
            assert str(request.url) == reference.cancel_url
            return httpx.Response(200, json={"status": "OK"})
        if request.url.path.endswith("/status"):
            assert str(request.url) == reference.status_url
            return httpx.Response(
                200, json={"status": "COMPLETED", "metrics": {"inference_time": 3}}
            )
        assert str(request.url) == "https://queue.test/retained"
        return httpx.Response(499, content=body, headers={"X-Fal-Error-Type": "client_cancelled"})

    async def exercise():
        async with Session(
            "fal", config=FalConfig(api_key="test-key"), transport=httpx.MockTransport(respond)
        ) as session:
            result = await getattr(session, operation)(reference)
            assert result.status == "cancelled"
            assert result.request_id == "stored"
            assert result.reference == reference
            assert result.provider_status == "COMPLETED"
            assert result.metadata == {
                "metrics": {"inference_time": 3},
                "error_type": "client_cancelled",
            }
            assert result.artifacts == ()

    asyncio.run(exercise())
    expected_methods = (["PUT"] if operation == "cancel" else []) + ["GET", "GET"]
    assert [request.method for request in requests] == expected_methods


@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.req("SP-GEVANNI-47")
@pytest.mark.req("SP-GEVANNI-52")
@pytest.mark.parametrize("operation", ["fetch", "cancel"])
def test_unconfirmed_cancellation_with_invalid_json_retains_the_http_failure(operation):
    """An invalid error body cannot confirm cancellation or discard the accepted reference."""
    reference = InteractionReference("stored", model=TEXT)

    def respond(request):
        if request.method == "PUT":
            return httpx.Response(200, json={"status": "OK"})
        if request.url.path.endswith("/status"):
            return httpx.Response(
                200, json={"status": "COMPLETED", "metrics": {"inference_time": 3}}
            )
        return httpx.Response(499, content=b"Request cancelled")

    async def exercise():
        async with Session(
            "fal", config=FalConfig(api_key="test-key"), transport=httpx.MockTransport(respond)
        ) as session:
            with pytest.raises(AcceptedInteractionError) as caught:
                await getattr(session, operation)(reference)
            error = caught.value
            assert error.request_id == "stored"
            assert error.reference == reference
            assert error.status == "completed"
            assert error.result.provider_status == "COMPLETED"
            assert error.result.metadata == {"metrics": {"inference_time": 3}}
            assert isinstance(error.cause, APIError)
            assert error.cause.status_code == 499
            assert error.cause.code is None

    asyncio.run(exercise())


def failing_upload(tmp_path):
    """Both upload endpoints report a failure while receiving their own authorization."""
    path = tmp_path / "sample.png"
    path.write_bytes(b"PNG")
    requests = []

    def respond(request):
        requests.append(request)
        if request.url.path == "/storage/auth/token":
            return httpx.Response(
                200,
                json={
                    "token": "synthetic-cdn-token",
                    "token_type": "Bearer",
                    "base_url": "https://multipart.test",
                    "expires_at": "9999-01-01T00:00:00+00:00",
                },
            )
        if request.url.host == "v3.fal.media":
            assert request.headers["Authorization"] == "Bearer synthetic-cdn-token"
            return httpx.Response(503, json={"detail": "CDN busy"})
        assert request.url.path == "/storage/upload/initiate"
        assert request.headers["Authorization"] == "Key test-key"
        return httpx.Response(
            400,
            json={"detail": "Invalid storage type", "type": "invalid_storage"},
            headers={"X-Fal-Request-Id": "fallback-request"},
        )

    return path, requests, httpx.MockTransport(respond)


def assert_upload_failures(message, requests):
    assert "Invalid storage type" in message
    assert "test-key" not in message
    assert "synthetic-cdn-token" not in message
    assert [request.method for request in requests] == ["POST", "POST", "POST"]


@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.req("SP-GEVANNI-26")
@pytest.mark.req("SP-GEVANNI-52")
@pytest.mark.req("SP-GEVANNI-53")
def test_library_reports_the_typed_fallback_upload_failure(tmp_path):
    """The library preserves the fallback HTTP error and its request ID."""
    path, requests, transport = failing_upload(tmp_path)

    async def exercise():
        async with Session(
            "fal", config=FalConfig(api_key="test-key"), transport=transport
        ) as session:
            with pytest.raises(APIError) as caught:
                await run_task(
                    session,
                    Job(app_id=EDIT, parameters={"prompt": "Edit", "image_urls": [str(path)]}),
                )
            assert caught.value.status_code == 400
            assert caught.value.code == "invalid_storage"
            assert caught.value.request_id == "fallback-request"
            assert caught.value.retryable is False
            return caught.value.message

    assert_upload_failures(asyncio.run(exercise()), requests)
