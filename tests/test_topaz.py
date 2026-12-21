import asyncio
import json
from dataclasses import asdict
from email.parser import BytesParser
from email.policy import default

import httpx
import pytest
from task_support import artifact_bytes, run_task

from gevanni.core import (
    AcceptedInteractionError,
    APIError,
    InteractionReference,
    JobValidationError,
    Session,
    TopazConfig,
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
            result = await session.fetch(InteractionReference("image-1", model="topaz/bloom-2"))
            return result, await artifact_bytes(result.artifacts[0])

    result, data = asyncio.run(exercise())
    assert result.status == "completed"
    [artifact] = result.artifacts
    assert (artifact.mime_type, data) == ("image/webp", b"webp-output")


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


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("app_id", ["topaz/bloom-creative", "topaz/bloom-realism"])
@pytest.mark.parametrize(
    ("field", "value", "correction"),
    [
        ("source_url", "https:/images.test/photo.png", "Write a valid URL in source_url"),
        ("source_path", "missing.png", "Correct the file path in source_path"),
    ],
)
def test_bloom_variants_reject_invalid_sources_before_sending(
    tmp_path, config, app_id, field, value, correction
):
    """Bloom Creative and Realism locate an unusable source and send no provider request."""
    job = Job.from_mapping({"app_id": app_id, "parameters": {field: value}}, base_dir=tmp_path)

    def respond(request):
        pytest.fail(f"Unexpected provider request: {request.method} {request.url}")

    async def exercise():
        async with Session(
            "topaz", config=config, transport=httpx.MockTransport(respond)
        ) as session:
            with pytest.raises(JobValidationError) as caught:
                await session.run(job)
            return caught.value.issues

    (issue,) = asyncio.run(exercise())
    assert issue.location == (field,)
    assert correction in issue.message
    with pytest.raises(JobValidationError) as validated:
        Session("topaz").validate(job)
    assert validated.value.issues == (issue,)


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("app_id", ["topaz/bloom-creative", "topaz/bloom-realism"])
@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("source_url", "https://images.test/photo.png"),
        ("source_path", "input.png"),
        ("source_id", "existing-source"),
    ],
)
def test_bloom_variants_accept_each_valid_image_source(tmp_path, app_id, field, value):
    """Bloom Creative and Realism accept a public URL, a local file, or a Topaz source ID."""
    source = tmp_path / "input.png"
    source.write_bytes(b"source-png")
    job = Job.from_mapping({"app_id": app_id, "parameters": {field: value}}, base_dir=tmp_path)

    model = TopazProvider.validate(job)

    expected = str(source.resolve()) if field == "source_path" else value
    assert getattr(model, field) == expected


@pytest.mark.req("SP-GEVANNI-2")
@pytest.mark.req("SP-GEVANNI-26")
@pytest.mark.req("SP-GEVANNI-49")
@pytest.mark.req("SP-GEVANNI-53")
@pytest.mark.req("SP-GEVANNI-61")
def test_bloom_multipart_poll_download_and_saved_output_use_shared_execution(tmp_path, config):
    """Bloom omits an unwritten seed and saves signed output without an API key on S3."""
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
            assert "seed" not in parts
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
            assert await artifact_bytes(result.artifacts[0]) == b"enhanced-image"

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
            assert await artifact_bytes(result.artifacts[0]) == b"enhanced-video"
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
        assert error.message == "synthetic-key failure; noise (body): out of range"

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.req("SP-GEVANNI-52")
@pytest.mark.parametrize(
    ("status", "retryable"), [(400, False), (401, False), (429, True), (503, True)]
)
@pytest.mark.parametrize(
    "invalid_value",
    [{"value": "bad"}, ["bad"], 42, True, None, ""],
    ids=["object", "array", "number", "boolean", "null", "empty"],
)
def test_topaz_error_omits_unusable_details(config, status, retryable, invalid_value):
    """Unusable error details leave the HTTP status and retry decision intact."""
    bodies = iter(
        [
            {"errorCode": "REJECTED", "message": "Request rejected", "requestId": "body-id"},
            {
                "errorCode": invalid_value,
                "message": invalid_value,
                "requestId": invalid_value,
                "errors": [dict.fromkeys(("path", "location", "msg"), invalid_value)],
            },
        ]
    )

    def respond(request):
        assert request.method == "POST"
        return httpx.Response(status, json=next(bodies), headers={"X-Request-ID": ""})

    async def exercise():
        async with Session(
            TopazProvider, config=config, transport=httpx.MockTransport(respond)
        ) as session:
            job = Job(app_id="topaz/bloom-2", parameters={"source_id": "source"})
            for expected in [("REJECTED", "Request rejected", "body-id"), (None, None, None)]:
                with pytest.raises(APIError) as caught:
                    await run_task(session, job)
                error = caught.value
                assert (error.status_code, error.retryable) == (status, retryable)
                assert (error.code, error.message, error.request_id) == expected

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.req("SP-GEVANNI-52")
def test_topaz_error_keeps_text_from_partially_usable_details(config):
    """Text fields survive a malformed detail, and the header supplies the request ID."""

    def respond(request):
        return httpx.Response(
            400,
            json={
                "errorCode": "INVALID_INPUT",
                "message": "Invalid parameters",
                "requestId": "body-id",
                "errors": [
                    {"path": ["noise"], "location": "body", "msg": "out of range"},
                    None,
                    {"path": "strength", "location": "body", "msg": "required"},
                ],
            },
            headers={"X-Request-ID": "header-id"},
        )

    async def exercise():
        async with Session(
            TopazProvider, config=config, transport=httpx.MockTransport(respond)
        ) as session:
            with pytest.raises(APIError) as caught:
                await run_task(
                    session, Job(app_id="topaz/bloom-2", parameters={"source_id": "source"})
                )
        assert caught.value.request_id == "header-id"
        assert caught.value.message == (
            "Invalid parameters;  (body): out of range; strength (body): required"
        )

    asyncio.run(exercise())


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
            assert await artifact_bytes(result.artifacts[0]) == b"video"

    asyncio.run(exercise())
    assert paths == ["/video/video-1/status", "/video/video-1", "/id"]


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
            assert await artifact_bytes(result.artifacts[0]) == b"result"
        assert result.metadata["estimates"] == {"cost": [1, 2]}

    asyncio.run(exercise())
    assert methods == (["POST", "GET", "GET"] if external else ["POST", "PUT", "GET", "GET"])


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


EXTERNAL_DESTINATIONS = {
    "presigned_url": (
        {"presigned_url": "https://storage.test/output.mp4?signature=private-signature"},
        "https://storage.test/output.mp4",
    ),
    "assume_role": (
        {
            "bucket_name": "outputs",
            "key": "output.mp4",
            "aws_credentials": {"role_arn": "private-role", "external_id": "private-identity"},
        },
        "s3://outputs/output.mp4",
    ),
}


@pytest.mark.req("SP-GEVANNI-67")
@pytest.mark.req("SP-GEVANNI-200")
@pytest.mark.parametrize("source_kind", ["dict", "mapping", "validated"])
def test_topaz_observer_receives_independent_job_copies_without_signed_urls(
    renamed_topaz_provider, source_kind
):
    """Observers receive the retained role information and cannot modify execution values."""
    from collections import UserDict

    from gevanni.core import Job as CoreJob

    registered = renamed_topaz_provider
    signed = "HTTPS://Storage.test:443/%e5%9b%b3.mp4?signature=a%2B%2fb&name=x+y"
    source = {"presigned_url": signed}
    identity = {"role_arn": "arn:example", "external_id": "a", "duration": 60}
    job = CoreJob(
        app_id="topaz/proteus/express",
        parameters={
            "source_external": UserDict(source) if source_kind == "mapping" else source,
            "destination_external": {
                "bucket_name": "outputs",
                "key": "actual.mp4",
                "aws_credentials": identity,
            },
            "source_container": "mp4",
            "output_width": 64,
            "output_height": 48,
        },
    )
    if source_kind == "validated":
        job.parameters["source_external"] = registered.validate(job).source_external
    phases = []

    def respond(request):
        assert request.headers["X-API-Key"] == "a"
        if request.method == "POST":
            sent = json.loads(request.content)
            assert sent["source"]["external"]["presignedUrl"] == signed
            assert sent["destination"]["external"]["awsCredentials"]["externalId"] == "a"
            return httpx.Response(200, json={"requestId": "accepted", "status": "processing"})
        assert request.url.path == "/video/accepted/status"
        return httpx.Response(200, json={"status": "complete", "credits": 12})

    def observe(event):
        parameters = event.job.parameters
        assert signed not in json.dumps(parameters)
        assert parameters["source_external"] == {}
        assert parameters["destination_external"]["aws_credentials"] == identity
        assert event.result.reference.request_id == "accepted"
        parameters["destination_external"]["aws_credentials"]["external_id"] = "observer edit"
        event.result.metadata["credits"] = 99
        phases.append(event.kind)

    async def exercise():
        async with Session(
            "topaz" if source_kind == "dict" else registered,
            config=TopazConfig(api_key="a", base_url="https://topaz.test"),
            transport=httpx.MockTransport(respond),
            poll_interval=0,
        ) as session:
            result = await session.run(job, on_event=observe)
        assert result.request_id == "accepted"
        assert result.metadata["credits"] == 12
        assert result.receipt.destination == "s3://outputs/actual.mp4"

    asyncio.run(exercise())
    assert phases == ["accepted", "submitted", "finished"]
    if source_kind == "validated":
        assert job.parameters["source_external"].presigned_url == signed
    else:
        assert job.parameters["source_external"] == {"presigned_url": signed}
    assert job.parameters["destination_external"]["aws_credentials"] == identity


@pytest.mark.req("SP-GEVANNI-47")
@pytest.mark.req("SP-GEVANNI-50")
@pytest.mark.parametrize("access_mode", EXTERNAL_DESTINATIONS)
def test_retained_video_parameters_identify_the_public_destination(access_mode):
    """Retained parameters identify the external destination without opening the source video."""
    external, destination = EXTERNAL_DESTINATIONS[access_mode]
    model = TopazProvider.model_for("topaz/proteus")
    parameters = model.model_construct(source_path="removed.mp4", destination_external=external)
    assert parameters.external_destination() == destination
