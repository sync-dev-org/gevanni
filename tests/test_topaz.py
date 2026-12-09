import asyncio
import json
from dataclasses import asdict
from email.parser import BytesParser
from email.policy import default

import httpx
import pytest
from task_support import run_task
from typer.testing import CliRunner

from gevanni.core import (
    AcceptedInteractionError,
    APIError,
    InteractionReference,
    Session,
    TopazConfig,
    default_registry,
)
from gevanni.core.providers.topaz import TopazProvider
from gevanni.server import Job


def video_parameters(path, **updates):
    return {
        "source_path": str(path),
        "source_container": "mp4",
        "source_size": path.stat().st_size,
        "frame_count": 24,
        "frame_rate": 24,
        "duration": 1,
        "input_width": 32,
        "input_height": 24,
        "output_width": 64,
        "output_height": 48,
        **updates,
    }


@pytest.fixture
def config():
    return TopazConfig(api_key="synthetic-key", base_url="https://topaz.test/")


@pytest.mark.req("SP-GEVANNI-61")
@pytest.mark.req("SP-GEVANNI-51")
@pytest.mark.parametrize("format_source", ["url", "output_format"])
def test_image_download_mime_is_portable_for_urls_and_format_hints(
    config, host_mime_types, format_source
):
    """Topaz output URLs and format hints identify WebP bytes independently of host associations."""

    def respond(request):
        if request.url.path == "/image/v1/status/image-1":
            return httpx.Response(
                200,
                json={
                    "status": "Completed",
                    **({"output_format": "webp"} if format_source == "output_format" else {}),
                },
            )
        if request.url.path == "/image/v1/download/image-1":
            name = "output.webp" if format_source == "url" else "opaque"
            return httpx.Response(
                200, json={"download_url": f"https://storage.test/{name}?signed=1"}
            )
        assert request.url.host == "storage.test"
        return httpx.Response(200, content=b"webp-output")

    async def exercise():
        async with Session(
            "topaz", config=config, transport=httpx.MockTransport(respond)
        ) as session:
            return await session.fetch(InteractionReference("image-1", model="topaz/bloom-2"))

    result = asyncio.run(exercise())
    assert result.status == "completed"
    [artifact] = result.artifacts
    assert (artifact.mime_type, artifact.data) == ("image/webp", b"webp-output")


@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.req("SP-GEVANNI-37")
def test_topaz_config_uses_one_origin_and_preserves_explicit_values(monkeypatch):
    """A single configured origin covers image, video and account and explicit values win."""
    monkeypatch.setenv("TOPAZ_API_KEY", "environment-key")
    monkeypatch.setenv("TOPAZ_BASE_URL", "https://environment.test/prefix")
    resolved = TopazProvider.resolve_config()
    assert resolved.api_key == "environment-key"
    assert resolved.base_url.rstrip("/") == "https://environment.test/prefix"
    explicit = TopazProvider.resolve_config(TopazConfig("explicit-key", "https://explicit.test"))
    assert explicit.api_key == "explicit-key"
    assert explicit.base_url.rstrip("/") == "https://explicit.test"
    assert "explicit-key" not in repr(explicit)


@pytest.mark.req("SP-GEVANNI-2")
@pytest.mark.req("SP-GEVANNI-26")
@pytest.mark.req("SP-GEVANNI-49")
@pytest.mark.req("SP-GEVANNI-53")
def test_bloom_multipart_poll_download_and_saved_output_use_shared_execution(tmp_path, config):
    """Bloom uploads multipart fields, polls, and saves signed output without an API key on S3."""
    source = tmp_path / "input.png"
    source.write_bytes(b"source-png")
    requests = []
    statuses = iter(["Processing", "Completed"])

    def respond(request):
        requests.append(request)
        if request.url.host == "storage.test":
            assert "X-API-Key" not in request.headers
            return httpx.Response(200, content=b"enhanced-image")
        assert request.headers["X-API-Key"] == "synthetic-key"
        if request.url.path == "/image/v1/enhance-gen/async":
            multipart = BytesParser(policy=default).parsebytes(
                b"Content-Type: "
                + request.headers["Content-Type"].encode()
                + b"\r\n\r\n"
                + request.content
            )
            parts = {
                item.get_param("name", header="Content-Disposition"): item.get_payload(decode=True)
                for item in multipart.iter_parts()
            }
            assert parts["image"] == b"source-png"
            assert parts["seed"] == b"2"
            assert parts["model"] == b"Bloom 2"
            return httpx.Response(
                200, json={"process_id": "image-1", "source_id": "source-1", "eta": 7}
            )
        if request.url.path == "/image/v1/status/image-1":
            return httpx.Response(200, json={"status": next(statuses), "output_format": "png"})
        assert request.url.path == "/image/v1/download/image-1"
        return httpx.Response(
            200,
            json={
                "download_url": "https://storage.test/opaque?signature=secret",
                "expiry": 9999999999,
            },
        )

    async def exercise():
        async with Session(
            "topaz", config=config, transport=httpx.MockTransport(respond), poll_interval=0
        ) as session:
            result = await run_task(
                session,
                Job(
                    app_id="topaz/bloom-2",
                    parameters={"source_path": str(source), "output_format": "png"},
                ),
            )
        assert (result.status, result.provider_status) == ("completed", "Completed")
        assert result.reference.model == "topaz/bloom-2"
        assert result.metadata["source_id"] == "source-1"
        assert result.metadata["eta"] == 7
        assert result.metadata["download_expires_at"] == 9999999999
        assert result.artifacts[0].data == b"enhanced-image"

    asyncio.run(exercise())
    assert [request.method for request in requests] == ["POST", "GET", "GET", "GET", "GET"]


@pytest.mark.req("SP-GEVANNI-2")
@pytest.mark.req("SP-GEVANNI-47")
@pytest.mark.req("SP-GEVANNI-53")
def test_proteus_multipart_upload_etags_poll_and_download(tmp_path, config):
    """Video uploads every part with its returned headers and completes the accepted ID."""
    source = tmp_path / "input.mp4"
    source.write_bytes(b"1234567")
    requests, parts = ([], [])

    def respond(request):
        requests.append(request)
        if request.url.host == "storage.test":
            assert "X-API-Key" not in request.headers
            if request.method == "GET":
                return httpx.Response(200, content=b"enhanced-video")
            parts.append(request.content)
            assert request.headers["content-type"] == "video/mp4"
            if request.url.path == "/part1":
                assert request.headers["X-Upload-Token"] == "returned-token"
            return httpx.Response(200, headers={"ETag": f'"etag-{len(parts)}"'})
        assert request.headers["X-API-Key"] == "synthetic-key"
        if request.url.path == "/video/":
            assert request.method == "POST"
            assert json.loads(request.content)["filters"] == [{"model": "prob-4"}]
            return httpx.Response(200, json={"requestId": "video-1", "estimates": {"cost": [1, 2]}})
        if request.url.path.endswith("/accept"):
            assert request.method == "PATCH"
            return httpx.Response(
                200,
                json={
                    "urls": [
                        {
                            "url": "https://storage.test/part1",
                            "headers": {"X-Upload-Token": "returned-token"},
                        },
                        "https://storage.test/part2",
                    ]
                },
            )
        if request.url.path.endswith("/complete-upload/"):
            assert json.loads(request.content) == {
                "uploadResults": [
                    {"partNum": 1, "eTag": "etag-1"},
                    {"partNum": 2, "eTag": "etag-2"},
                ]
            }
            return httpx.Response(204)
        assert request.url.path == "/video/video-1/status"
        return httpx.Response(
            200,
            json={
                "status": "complete",
                "download": {"url": "https://storage.test/result.mp4", "expiresAt": 9999999999999},
            },
        )

    async def exercise():
        async with Session(
            TopazProvider, config=config, transport=httpx.MockTransport(respond), poll_interval=0
        ) as session:
            result = await run_task(
                session, Job(app_id="topaz/proteus", parameters=video_parameters(source))
            )
        assert result.artifacts[0].data == b"enhanced-video"
        assert result.provider_status == "complete"
        assert result.metadata["estimates"] == {"cost": [1, 2]}
        assert result.metadata["download_expires_at"] == 9999999999999
        assert result.reference.model == "topaz/proteus"

    asyncio.run(exercise())
    assert parts == [b"1234", b"567"]
    assert [r.method for r in requests] == ["POST", "PATCH", "PUT", "PUT", "PATCH", "GET", "GET"]


@pytest.mark.req("SP-GEVANNI-47")
@pytest.mark.parametrize("failure", ["create", "accept", "upload", "etag", "complete"])
def test_video_failures_preserve_acceptance_and_last_known_state(tmp_path, config, failure):
    """Only failures after an accepted ID retain its route and the last known provider state."""
    source = tmp_path / "input.mp4"
    source.write_bytes(b"video")
    requests = []

    def respond(request):
        requests.append(request)
        stage = (
            "create"
            if request.method == "POST"
            else "accept"
            if request.url.path.endswith("/accept")
            else "upload"
            if request.method == "PUT"
            else "complete"
        )
        if stage == failure:
            return httpx.Response(400, json={"errorCode": "INVALID_INPUT", "message": "bad"})
        if stage == "create":
            return httpx.Response(200, json={"requestId": "accepted-video"})
        if stage == "accept":
            return httpx.Response(200, json={"urls": ["https://storage.test/upload"]})
        if stage == "upload":
            return httpx.Response(200, headers={} if failure == "etag" else {"ETag": '"part"'})
        raise AssertionError("A failed submission must not be polled")

    async def exercise():
        async with Session(
            TopazProvider, config=config, transport=httpx.MockTransport(respond)
        ) as session:
            if failure == "create":
                with pytest.raises(APIError):
                    await run_task(
                        session, Job(app_id="topaz/proteus", parameters=video_parameters(source))
                    )
            else:
                with pytest.raises(AcceptedInteractionError) as caught:
                    await run_task(
                        session, Job(app_id="topaz/proteus", parameters=video_parameters(source))
                    )
                error = caught.value
                assert error.request_id == "accepted-video"
                assert error.reference.model == "topaz/proteus"
                assert error.status == "in_progress"
                assert error.result.provider_status == (
                    "requested" if failure == "accept" else "accepted"
                )
                assert not isinstance(error.cause, AcceptedInteractionError)

    asyncio.run(exercise())
    assert not any(request.url.path.endswith("/status") for request in requests)


@pytest.mark.req("SP-GEVANNI-50")
@pytest.mark.req("SP-GEVANNI-49")
@pytest.mark.parametrize("stored", [False])
def test_external_receipt_survives_a_reference_only_fetch_in_another_session(
    tmp_path, config, stored
):
    """External video completion and later recovery return a public receipt without downloading."""
    source = tmp_path / "input.mp4"
    source.write_bytes(b"video")
    signed = "https://storage.test/final.mp4?X-Amz-Signature=private-signature"
    parameters = video_parameters(source, destination_external={"presigned_url": signed})
    requests = []

    def respond(request):
        requests.append(request)
        assert request.url.host == "topaz.test", "External output must never be downloaded"
        if request.method == "POST":
            assert json.loads(request.content)["destination"]["external"]["presignedUrl"] == signed
            return httpx.Response(200, json={"requestId": "external-video"})
        if request.url.path.endswith("/accept"):
            return httpx.Response(200, json={"urls": ["https://topaz.test/upload"]})
        if request.method == "PUT":
            assert "X-API-Key" not in request.headers
            return httpx.Response(200, headers={"ETag": "part"})
        if request.url.path.endswith("/complete-upload/"):
            return httpx.Response(204)
        return httpx.Response(200, json={"status": "complete", "download": {"url": signed}})

    async def exercise():
        async with Session(
            TopazProvider, config=config, transport=httpx.MockTransport(respond), poll_interval=0
        ) as first:
            generated = await first.run(Job(app_id="topaz/proteus", parameters=parameters))
        assert generated.receipt.destination == "https://storage.test/final.mp4"
        assert generated.reference.external_destination == generated.receipt.destination
        assert generated.receipt.metadata == {
            "kind": "external",
            "provider": "s3",
            "access_mode": "presigned_url",
        }
        assert not generated.artifacts
        async with Session(
            TopazProvider, config=config, transport=httpx.MockTransport(respond)
        ) as second:
            fetched = await second.fetch(InteractionReference(**asdict(generated.reference)))
        assert fetched.status == "completed"
        assert fetched.receipt.destination == generated.receipt.destination
        assert "private-signature" not in repr(fetched)

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-46")
@pytest.mark.parametrize(
    "model,raw,expected",
    [
        ("topaz/bloom-2", "Processing", "in_progress"),
        ("topaz/bloom-2", "Failed", "failed"),
        ("topaz/bloom-2", "Cancelled", "cancelled"),
        ("topaz/proteus", "processing", "in_progress"),
        ("topaz/proteus", "failed", "failed"),
        ("topaz/proteus", "canceled", "cancelled"),
    ],
)
def test_topaz_fetch_routes_by_reference_model_and_retains_provider_state(
    config, model, raw, expected
):
    """A retained model distinguishes image and video IDs and preserves provider state spellings."""

    def respond(request):
        prefix = "/image/v1/status/" if model == "topaz/bloom-2" else "/video/"
        assert request.url.path.startswith(prefix)
        return httpx.Response(200, json={"status": raw})

    async def exercise():
        async with Session(
            TopazProvider, config=config, transport=httpx.MockTransport(respond)
        ) as session:
            result = await session.fetch(InteractionReference("id", model=model))
        assert (result.status, result.provider_status) == (expected, raw)

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-48")
@pytest.mark.parametrize(
    "model,raw", [("topaz/bloom-2", "Processing"), ("topaz/proteus", "canceling")]
)
def test_cancel_acknowledgement_requires_a_confirmed_provider_state(config, model, raw):
    """Acknowledging a cancellation does not report cancelled while status remains in progress."""
    methods = []

    def respond(request):
        methods.append(request.method)
        return (
            httpx.Response(204)
            if request.method == "DELETE"
            else httpx.Response(200, json={"status": raw})
        )

    async def exercise():
        async with Session(
            TopazProvider, config=config, transport=httpx.MockTransport(respond)
        ) as session:
            result = await session.cancel(InteractionReference("id", model=model))
        assert result.status == "in_progress"
        assert result.provider_status == raw

    asyncio.run(exercise())
    assert methods == ["DELETE", "GET"]


@pytest.mark.req("SP-GEVANNI-52")
@pytest.mark.req("SP-GEVANNI-53")
@pytest.mark.parametrize(
    "status,code,retryable",
    [
        (429, "RATE_LIMIT", True),
        (503, "SERVER_ERROR", True),
        (429, "INSUFFICIENT_CREDITS", False),
        (503, "INVALID_INPUT", False),
        (401, "UNAUTHORIZED", False),
    ],
)
def test_topaz_error_body_retains_details_and_distinguishes_recoverable_errors(
    config, status, code, retryable
):
    """Topaz error codes, field failures and request IDs use the same parser as retry decisions."""

    def respond(request):
        return httpx.Response(
            status,
            json={
                "errorCode": code,
                "message": "synthetic-key failure",
                "errors": [{"path": "noise", "location": "body", "msg": "out of range"}],
            },
            headers={"X-Request-ID": "provider-id"},
        )

    async def exercise():
        async with Session(
            TopazProvider, config=config, transport=httpx.MockTransport(respond)
        ) as session:
            with pytest.raises(APIError) as caught:
                await run_task(
                    session, Job(app_id="topaz/bloom-2", parameters={"source_id": "source"})
                )
        error = caught.value
        assert (error.code, error.retryable, error.request_id) == (code, retryable, "provider-id")
        assert "noise" in error.message and "out of range" in error.message
        assert "synthetic-key" not in error.message

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.req("SP-GEVANNI-23")
@pytest.mark.req("SP-GEVANNI-26")
@pytest.mark.req("SP-GEVANNI-106")
@pytest.mark.parametrize("stored", [False])
def test_registration_adds_estimate_and_credits_commands_with_the_shared_transport(
    tmp_path, monkeypatch, stored, create_cli
):
    """Topaz estimate and credits commands share configured authentication and return API values."""
    monkeypatch.setenv("TOPAZ_API_KEY", "synthetic-key")
    monkeypatch.setenv("TOPAZ_BASE_URL", "https://topaz.test")
    source = tmp_path / "input.mp4"
    source.write_bytes(b"video")
    parameters = video_parameters(source)
    job = tmp_path / "job.json"
    job.write_text(
        json.dumps({"app_id": "topaz/proteus", "parameters": parameters}, indent=2),
        encoding="utf-8",
    )
    requests = []

    def respond(request):
        requests.append(request)
        assert request.headers["X-API-Key"] == "synthetic-key"
        return httpx.Response(
            200,
            json={"balance": 12} if request.method == "GET" else {"estimates": {"cost": [1, 2]}},
        )

    assert "topaz" in {provider.name for provider in default_registry().all()}
    app = create_cli(transport=httpx.MockTransport(respond))
    runner = CliRunner()
    estimate = runner.invoke(app, ["topaz", "estimate", "-c", str(job)])
    assert estimate.exit_code == 0, estimate.output
    assert json.loads(estimate.stdout)["estimates"] == {"cost": [1, 2]}
    credits = runner.invoke(app, ["topaz", "credits"])
    assert credits.exit_code == 0, credits.output
    assert json.loads(credits.stdout) == {"balance": 12}
    assert [r.url.path for r in requests] == ["/video/", "/account/v1/credits/balance"]


@pytest.mark.req("SP-GEVANNI-51")
def test_video_with_an_opaque_download_url_uses_the_recorded_output_container(tmp_path, config):
    """An opaque video download is saved using the container in the request's destination record."""
    paths = []

    def respond(request):
        paths.append(request.url.path)
        if request.url.host == "storage.test":
            return httpx.Response(200, content=b"video")
        if request.url.path.endswith("/status"):
            return httpx.Response(
                200, json={"status": "complete", "download": {"url": "https://storage.test/id"}}
            )
        assert request.url.path == "/video/video-1"
        return httpx.Response(200, json={"destination": {"container": "mov"}})

    async def exercise():
        async with Session(
            TopazProvider, config=config, transport=httpx.MockTransport(respond)
        ) as session:
            result = await session.fetch(InteractionReference("video-1", model="topaz/proteus"))
        assert result.artifacts[0].data == b"video"

    asyncio.run(exercise())
    assert paths == ["/video/video-1/status", "/video/video-1", "/id"]


@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.req("SP-GEVANNI-23")
def test_image_estimate_reads_local_dimensions_and_sends_form_fields(
    tmp_path, monkeypatch, create_cli
):
    """Image estimates read a real local image and send dimensions with the model's form fields."""
    from urllib.parse import parse_qs

    pytest.importorskip("cv2")
    monkeypatch.setenv("TOPAZ_API_KEY", "synthetic-key")
    monkeypatch.setenv("TOPAZ_BASE_URL", "https://topaz.test")
    source = tmp_path / "input.ppm"
    source.write_bytes(b"P6\n3 2\n255\n" + bytes([20, 30, 40]) * 6)
    job = tmp_path / "job.json"
    job.write_text(
        json.dumps(
            {"app_id": "topaz/bloom-2", "parameters": {"source_path": "input.ppm"}}, indent=2
        ),
        encoding="utf-8",
    )

    def respond(request):
        assert request.url.path == "/image/v1/estimate-gen"
        form = parse_qs(request.content.decode())
        assert (form["input_width"], form["input_height"]) == (["3"], ["2"])
        assert form["seed"] == ["2"]
        return httpx.Response(200, json={"credits": 2, "duration": 3})

    app = create_cli(transport=httpx.MockTransport(respond))
    result = CliRunner().invoke(app, ["topaz", "estimate", "-c", str(job)])
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout) == {"credits": 2, "duration": 3}


@pytest.mark.req("SP-GEVANNI-2")
@pytest.mark.req("SP-GEVANNI-61")
@pytest.mark.parametrize("external", [False, True])
def test_express_video_uses_returned_uploads_or_external_input_without_accept(
    tmp_path, config, external
):
    """Express video uses local uploads or external storage without accept or complete calls."""
    source = tmp_path / "input.mp4"
    source.write_bytes(b"video")
    parameters = {
        "source_container": "mp4",
        "output_width": 64,
        "output_height": 48,
    }
    if external:
        parameters["source_external"] = {
            "presigned_url": "https://storage.test/source?signature=secret"
        }
    else:
        parameters["source_path"] = str(source)
    methods = []

    def respond(request):
        methods.append(request.method)
        assert not request.url.path.endswith(("/accept", "/complete-upload/"))
        if request.method == "POST":
            assert request.url.path == "/video/express"
            payload = json.loads(request.content)
            assert payload["source"]["container"] == "mp4"
            if external:
                assert payload["source"]["external"]["presignedUrl"].endswith("signature=secret")
            else:
                assert payload["source"] == {"container": "mp4"}
            return httpx.Response(
                200,
                json={
                    "requestId": "express",
                    **({} if external else {"uploadUrls": ["https://storage.test/upload"]}),
                },
            )
        if request.method == "PUT":
            assert "X-API-Key" not in request.headers
            assert request.content == b"video"
            return httpx.Response(200, headers={"ETag": "part"})
        if request.url.host == "storage.test":
            return httpx.Response(200, content=b"result")
        return httpx.Response(
            200,
            json={
                "status": "complete",
                "download": {"url": "https://storage.test/result.mp4"},
                "estimates": {"cost": [1, 2]},
            },
        )

    async def exercise():
        async with Session(
            TopazProvider, config=config, transport=httpx.MockTransport(respond), poll_interval=0
        ) as session:
            result = await run_task(
                session, Job(app_id="topaz/proteus/express", parameters=parameters)
            )
        assert result.artifacts[0].data == b"result"
        assert result.metadata["estimates"] == {"cost": [1, 2]}

    asyncio.run(exercise())
    assert methods == (["POST", "GET", "GET"] if external else ["POST", "PUT", "GET", "GET"])


@pytest.mark.req("SP-GEVANNI-47")
@pytest.mark.req("SP-GEVANNI-50")
@pytest.mark.parametrize("access_mode", ["presigned_url", "assume_role"])
def test_cli_fetch_restores_external_delivery_without_local_video_or_opencv(
    tmp_path, monkeypatch, access_mode, create_cli
):
    """Fetch recovers external receipts from JSON after source removal without decoding video."""
    import builtins

    monkeypatch.setenv("TOPAZ_API_KEY", "synthetic-key")
    monkeypatch.setenv("TOPAZ_BASE_URL", "https://topaz.test")
    original_import = builtins.__import__

    def without_cv2(name, *args, **kwargs):
        if name == "cv2":
            raise ModuleNotFoundError("No module named 'cv2'", name="cv2")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", without_cv2)
    external = (
        {"presigned_url": "https://storage.test/output.mp4?signature=private-signature"}
        if access_mode == "presigned_url"
        else {
            "bucket_name": "outputs",
            "key": "output.mp4",
            "aws_credentials": {"role_arn": "private-role", "external_id": "private-identity"},
        }
    )
    destination = (
        "https://storage.test/output.mp4"
        if access_mode == "presigned_url"
        else "s3://outputs/output.mp4"
    )
    job = tmp_path / "job.json"
    job.write_text(
        json.dumps(
            {
                "app_id": "topaz/proteus",
                "parameters": {
                    "source_path": "removed.mp4",
                    "output_width": 64,
                    "output_height": 48,
                    "destination_external": external,
                },
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    requests = []

    def respond(request):
        requests.append(request)
        assert request.method == "GET"
        assert request.url == "https://topaz.test/video/accepted-video/status"
        assert request.headers["X-API-Key"] == "synthetic-key"
        return httpx.Response(200, json={"status": "complete"})

    result = CliRunner().invoke(
        create_cli(transport=httpx.MockTransport(respond)),
        ["topaz", "fetch", "--job-id", create_cli.recover("topaz", job, "accepted-video")],
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    task = payload["tasks"][0]
    assert (task["status"], task["provider_result"]["request_id"]) == (
        "completed",
        "accepted-video",
    )
    receipt = task["artifacts"][0]["receipt"]
    assert receipt["destination"] == destination
    assert receipt["metadata"]["access_mode"] == access_mode
    assert "digest" not in task["artifacts"][0]
    for secret in ("private-signature", "private-role", "private-identity", "synthetic-key"):
        assert secret not in result.output
    assert len(requests) == 1
    assert not (tmp_path / "removed.mp4").exists()


@pytest.mark.req("SP-GEVANNI-49")
@pytest.mark.parametrize("operation", ["run", "fetch"])
def test_image_credits_survive_generation_and_later_fetch(config, operation):
    """Consumed image credits remain in result metadata for generation and recovery."""

    def respond(request):
        if request.method == "POST":
            return httpx.Response(200, json={"process_id": "image-1"})
        if request.url.path.endswith("/status/image-1"):
            return httpx.Response(
                200,
                json={
                    "status": "Completed",
                    "output_format": "png",
                    "credits": 7,
                    "private_field": "never-export-this",
                },
            )
        if request.url.path.endswith("/download/image-1"):
            return httpx.Response(200, json={"download_url": "https://storage.test/image.png"})
        assert request.url.host == "storage.test"
        return httpx.Response(200, content=b"image")

    async def exercise():
        async with Session(
            TopazProvider, config=config, transport=httpx.MockTransport(respond), poll_interval=0
        ) as session:
            if operation == "run":
                result = await run_task(
                    session, Job(app_id="topaz/bloom-2", parameters={"source_id": "source"})
                )
            else:
                result = await session.fetch(InteractionReference("image-1", model="topaz/bloom-2"))
        assert result.status == "completed"
        assert result.metadata["credits"] == 7
        assert "private_field" not in result.metadata
        assert "never-export-this" not in repr(result)

    asyncio.run(exercise())
