"""Exercise provider operations through an embedded app and a standard HTTP server."""

import asyncio
import hashlib
import json
from contextlib import asynccontextmanager, contextmanager
from dataclasses import asdict
from io import BytesIO

import httpx
import pytest
from test_server_job_service import (
    EDIT_MODEL,
    MODEL,
    UPLOAD_CONFIG,
    discard,
    fal_response,
    upload_token,
)
from test_server_job_service import http_boundary as http_boundary

from gevanni.core import ExternalReceipt, InteractionReference, TopazConfig
from gevanni.server import (
    ArtifactFile,
    JobService,
    ProviderResult,
    RecoveryResult,
    ResultAcknowledgement,
    ResultArtifactInfo,
    create_app,
    create_standard_app,
)

pytest.importorskip("fastapi")

FAL = "/api/providers/fal"
TOPAZ = "/api/providers/topaz"
SECRET = "synthetic-upstream-provider-key"


def provider_result(payload):
    reference = payload["reference"]
    receipt = payload["receipt"]
    return ProviderResult(
        **(
            payload
            | {
                "reference": InteractionReference(**reference) if reference is not None else None,
                "receipt": ExternalReceipt(**receipt) if receipt is not None else None,
            }
        )
    )


class ForwardingOperations:
    def __init__(self, upstream, root):
        self.upstream = upstream
        self.root = root
        self.calls = []
        self.origins = []
        self.receiving = asyncio.Event()
        self.store = asyncio.Event()

    async def forward(self, principal, method, path, **kwargs):
        self.calls.append((principal, method, path))
        response = await self.upstream.request(method, path, **kwargs)
        if response.is_error:
            from gevanni.server import RestOperationError

            raise RestOperationError(response.status_code, response.json()["error"])
        return response.json()

    async def provider_credentials(self, *, principal):
        data = await self.forward(principal, "GET", "/api/providers")
        return {name: item["configured"] for name, item in data["credentials"].items()}

    async def fal_upload(self, chunks, *, filename, mime_type, principal):
        data = b"".join([chunk async for chunk in chunks])
        return await self.forward(
            principal, "POST", f"{FAL}/uploads", files={"file": (filename, data, mime_type)}
        )

    async def topaz_estimate(self, payload, *, principal):
        return await self.forward(principal, "POST", f"{TOPAZ}/jobs/estimate", json=payload)

    async def topaz_credits(self, *, principal):
        return await self.forward(principal, "GET", f"{TOPAZ}/credits")

    def prepare_inputs(self, payload, *, principal):
        pytest.fail("The embedded app tried to resolve an upstream input")

    async def cancel_request(self, provider, reference, *, principal):
        data = await self.forward(
            principal,
            "POST",
            f"/api/providers/{provider}/cancel",
            json={"reference": asdict(reference)},
        )
        return provider_result(data["result"])

    async def recover_result(self, provider, reference, *, principal, origin):
        payload = {"reference": asdict(reference)}
        if origin is not None:
            payload["origin"] = asdict(origin.identity) | {
                "record": origin.record,
                "client_metadata": origin.client_metadata,
            }
        data = await self.forward(
            principal, "POST", f"/api/providers/{provider}/recover", json=payload
        )
        result = provider_result(data["result"])
        if result.status != "completed":
            return RecoveryResult(result)
        if origin is not None:
            self.receiving.set()
            await self.store.wait()
        refs = []
        artifacts = []
        for item in data["artifacts"]:
            downloaded = await self.upstream.get(item["url"])
            downloaded.raise_for_status()
            key = f"embedded-{item['number']}"
            (self.root / key).write_bytes(downloaded.content)
            refs.append(f"/api/artifacts/{key}")
            artifacts.append(
                ResultArtifactInfo(item["number"], item["mime_type"], item["extension_hint"])
            )
        self.origins.append(origin)
        return RecoveryResult(result, ResultAcknowledgement(tuple(refs), tuple(artifacts)))

    @contextmanager
    def open_artifact(self, artifact_url, *, principal):
        yield ArtifactFile(self.root / artifact_url.rsplit("/", 1)[-1])


@pytest.fixture
def embed(tmp_path, monkeypatch):
    """Keep provider configuration on the upstream side of the REST boundary."""
    monkeypatch.delenv("FAL_KEY", raising=False)
    monkeypatch.delenv("TOPAZ_API_KEY", raising=False)

    @asynccontextmanager
    async def connect(*, authorize=lambda *_: True, config=None, **standard_options):
        def standard_config(request):
            if request.provider == "fal":
                return UPLOAD_CONFIG
            if request.provider == "topaz":
                return TopazConfig(api_key=SECRET, base_url="https://provider.test")
            return None

        local_checks = []

        def embedded_config(request):
            local_checks.append(request)
            raise AssertionError("The embedded app tried to resolve provider settings")

        async def unexpected_delivery(delivery):
            pytest.fail("The embedded job service received the recovered result directly")

        upstream_app = create_standard_app(
            tmp_path / "upstream", provider_config=config or standard_config, **standard_options
        )
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=upstream_app), base_url="http://upstream.test"
        ) as upstream:
            operations = ForwardingOperations(upstream, tmp_path)
            app = create_app(
                job_service=JobService(
                    result_sink=unexpected_delivery, provider_config=embedded_config
                ),
                operations=operations,
                authenticate=lambda _: "owner",
                authorize=authorize,
            )
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://embedded.test"
            ) as client:
                yield upstream, client, operations
        assert local_checks == []

    return connect


@pytest.mark.req("SP-GEVANNI-137")
@pytest.mark.req("SP-GEVANNI-174")
@pytest.mark.req("SP-GEVANNI-194")
@pytest.mark.req("SP-GEVANNI-195")
def test_provider_list_uses_one_upstream_lookup(embed, http_boundary):
    """Listing providers reports the upstream credential flags without resolving local settings."""
    http_boundary(lambda _: pytest.fail("Credential presence must not contact a provider"))

    async def exercise():
        async with embed() as (upstream, client, operations):
            standard = await upstream.get("/api/providers")
            response = await client.get("/api/providers")
            assert response.status_code == 200, response.text
            assert response.json() == standard.json()
            assert response.json()["credentials"]["fal"] == {"configured": True}
            assert operations.calls == [("owner", "GET", "/api/providers")]

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-174")
@pytest.mark.req("SP-GEVANNI-195")
@pytest.mark.req("SP-GEVANNI-187")
@pytest.mark.parametrize(
    ("method", "path", "kwargs", "status", "expected"),
    [
        ("GET", f"{TOPAZ}/credits", {}, 200, {"balance": 31}),
        (
            "POST",
            f"{FAL}/uploads",
            {"files": {"file": ("picture.png", b"upload", "image/png")}},
            201,
            {"url": "https://files.test/picture.png"},
        ),
        (
            "POST",
            f"{FAL}/cancel",
            {"json": {"reference": {"request_id": "r1", "model": MODEL}}},
            200,
            "cancelled",
        ),
    ],
)
def test_provider_operations_forward_the_principal(
    embed, http_boundary, method, path, kwargs, status, expected
):
    """Credits, upload and typed cancellation use the embedded app's forwarding operations."""
    calls = []

    def respond(request):
        calls.append(request)
        if request.url.path == "/storage/auth/token":
            return upload_token()
        if request.url.host == "v3.fal.media":
            assert request.headers["X-Fal-File-Name"] == "picture.png"
            assert request.content == b"upload"
            return httpx.Response(200, json={"access_url": "https://files.test/picture.png"})
        if path.endswith("/credits"):
            assert request.url.path == "/account/v1/credits/balance"
            return httpx.Response(200, json=expected)
        assert request.method in {"GET", "PUT"}
        return fal_response(request)

    http_boundary(respond)

    async def exercise():
        async with embed() as (_, client, operations):
            response = await client.request(method, path, **kwargs)
            assert response.status_code == status, response.text
            body = response.json()
            assert (body["result"]["status"] if path.endswith("/cancel") else body) == expected
            assert operations.calls == [("owner", method, path)]

    asyncio.run(exercise())
    assert calls


def png():
    image = pytest.importorskip("PIL.Image")
    data = BytesIO()
    image.new("RGB", (4, 4)).save(data, format="PNG")
    return data.getvalue()


@pytest.mark.req("SP-GEVANNI-174")
@pytest.mark.req("SP-GEVANNI-187")
@pytest.mark.req("SP-GEVANNI-195")
def test_estimate_authorizes_upstream_inputs_and_uses_standard_validation(embed, http_boundary):
    """Topaz estimates resolve the authorized input upstream and retain standard job validation."""
    path = f"{TOPAZ}/jobs/estimate"
    events = []

    def authorize(principal, target):
        events.append((principal, target.operation, target.input_id))
        return True

    def respond(request):
        assert request.url.path == "/image/v1/estimate-gen"
        assert b"input_width=4" in request.content
        events.append("provider")
        return httpx.Response(200, json={"estimate": 10})

    http_boundary(respond)

    async def exercise():
        async with embed(authorize=authorize) as (upstream, client, operations):
            uploaded = await upstream.post(
                "/api/uploads", files={"file": ("input.png", png(), "image/png")}
            )
            source = uploaded.json()["input"]
            payload = {
                "app_id": "topaz/bloom-2",
                "parameters": {"source_path": source, "output_width": 40},
            }
            estimate = await client.post(path, json=payload)
            assert estimate.status_code == 200, estimate.text
            assert estimate.json() == {"estimate": 10}
            assert events == [
                ("owner", "topaz_estimate", None),
                ("owner", "use_input", source["cache_id"]),
                "provider",
            ]
            payload["parameters"]["output_width"] = -1
            failed = await client.post(path, json=payload)
            assert failed.status_code == 422 and failed.json()["error"]["type"] == "job_validation"
            assert events.count("provider") == 1
            assert operations.calls == [("owner", "POST", path)] * 2

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-176")
@pytest.mark.req("SP-GEVANNI-195")
@pytest.mark.parametrize("state", ["in_progress", "completed", "external"])
def test_recovery_without_origin_preserves_the_result_and_serves_embedded_urls(
    embed, http_boundary, state
):
    """The backend returns pending, cached, or externally delivered results without a new job."""
    provider = "topaz" if state == "external" else "fal"
    path = f"/api/providers/{provider}/recover"

    def respond(request):
        assert request.method == "GET"
        if state == "in_progress":
            return httpx.Response(200, json={"status": "IN_PROGRESS"})
        if state == "external":
            assert request.url.path == "/video/r1/status"
            return httpx.Response(200, json={"status": "complete"})
        return fal_response(request)

    http_boundary(respond)

    async def exercise():
        async with embed() as (_, client, operations):
            reference = {"request_id": "r1", "model": MODEL}
            if state == "external":
                reference |= {"model": "topaz/proteus", "external_destination": "s3://out/file.mp4"}
            response = await client.post(path, json={"reference": reference})
            assert response.status_code == 200, response.text
            payload = response.json()
            assert payload["result"]["status"] == ("completed" if state == "external" else state)
            assert payload["result"]["request_id"] == "r1"
            if state == "completed":
                assert payload["result"]["metadata"]["images"]
                url, *_ = [item["url"] for item in payload["artifacts"]]
                assert url == "/api/artifacts/embedded-1"
                assert (await client.get(url)).content == b"generated"
            else:
                assert payload["artifacts"] == []
            if state == "external":
                assert payload["result"]["receipt"]["destination"] == "s3://out/file.mp4"
            assert operations.calls == [("owner", "POST", path)]

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-176")
@pytest.mark.req("SP-GEVANNI-178")
@pytest.mark.req("SP-GEVANNI-192")
@pytest.mark.req("SP-GEVANNI-196")
@pytest.mark.req("SP-GEVANNI-197")
def test_recovery_with_origin_waits_for_delivery_and_preserves_the_authorized_record(
    embed, http_boundary
):
    """Recovery authorizes the reference, job and input before forwarding the original record."""
    path = f"{FAL}/recover"
    data = png()
    auth = []

    def authorize(principal, target):
        auth.append((principal, target))
        return True

    def respond(request):
        assert request.method == "GET"
        if request.url.host == "files.test":
            return httpx.Response(200, content=data)
        if request.url.path.endswith("/status"):
            return fal_response(request)
        return httpx.Response(200, json={"images": [{"url": "https://files.test/file.png"}]})

    http_boundary(respond)

    async def exercise():
        async with embed(authorize=authorize) as (upstream, client, operations):
            uploaded = await upstream.post(
                "/api/uploads", files={"file": ("source.png", data, "image/png")}
            )
            source = uploaded.json()["input"]
            portable = {k: v for k, v in source.items() if k != "cache_id"}
            record = {
                "app_id": EDIT_MODEL,
                "parameters": {"prompt": "Bird", "seed": 21, "image_urls": [source]},
                "input_files": [{"input": portable, "sha256": hashlib.sha256(data).hexdigest()}],
                "results": [{"submitted_at": "2026-12-14T00:00:00+00:00"}],
            }
            origin = {
                "job_id": "original",
                "task_number": 2,
                "attempt_id": "attempt",
                "record": record,
                "client_metadata": {"destination": "library"},
            }
            async with asyncio.timeout(5), asyncio.TaskGroup() as tasks:
                recovery = tasks.create_task(
                    client.post(
                        path,
                        json={
                            "reference": {"request_id": "r1", "model": EDIT_MODEL},
                            "origin": origin,
                        },
                    )
                )
                ready = tasks.create_task(operations.receiving.wait())
                await asyncio.wait((recovery, ready), return_when=asyncio.FIRST_COMPLETED)
                if recovery.done():
                    ready.cancel()
                else:
                    assert operations.origins == []
                    operations.store.set()
                response = await recovery
            assert response.status_code == 200, response.text
            (received,) = operations.origins
            assert asdict(received.identity) == {
                "job_id": "original",
                "task_number": 2,
                "attempt_id": "attempt",
            }
            assert received.record == record
            assert received.client_metadata == origin["client_metadata"]
            assert [(p, target.operation) for p, target in auth] == [
                ("owner", "recover"),
                ("owner", "recover_job"),
                ("owner", "use_input"),
            ]
            assert auth[0][1].reference.request_id == "r1"
            assert auth[1][1].job_id == "original"
            assert auth[2][1].input_id == source["cache_id"]
            (artifact,) = response.json()["artifacts"]
            downloaded = await client.get(artifact["url"])
            image = pytest.importorskip("PIL.Image")
            with image.open(BytesIO(downloaded.content)) as file:
                embedded = json.loads(file.text["gevanni"])
            assert embedded["parameters"]["image_urls"] == [portable]
            assert "client_metadata" not in embedded

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-196")
@pytest.mark.parametrize("denied", ["recover", "recover_job", "use_input", "cancel_request"])
def test_provider_reference_and_record_authorization_precede_forwarding(
    embed, http_boundary, denied
):
    """The backend forwards neither provider requests nor original records without permission."""
    http_boundary(lambda _: pytest.fail("Denied operation contacted a provider"))

    async def exercise():
        async with embed(authorize=lambda _, target: target.operation != denied) as (
            _,
            client,
            operations,
        ):
            fields = {"reference": {"request_id": "r1", "model": MODEL}}
            if denied == "cancel_request":
                path = f"{FAL}/cancel"
            else:
                path = f"{FAL}/recover"
                fields["origin"] = {
                    "job_id": "original",
                    "task_number": 2,
                    "attempt_id": "attempt",
                    "record": {"parameters": {"image": {"cache_id": "private"}}},
                }
            assert (await client.post(path, json=fields)).status_code == 403
            assert operations.calls == []

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.req("SP-GEVANNI-74")
@pytest.mark.parametrize(
    ("failure", "status", "kind"),
    [
        ("configuration", 503, "configuration"),
        ("provider", 502, "api_error"),
        ("storage", 507, "storage"),
    ],
)
def test_forwarded_error_preserves_upstream_http_status_and_safe_details(
    embed, http_boundary, failure, status, kind
):
    """Upstream configuration, provider and storage failures keep their public distinction."""

    def respond(request):
        if failure == "provider":
            return httpx.Response(
                401, json={"errorCode": "DENIED", "message": f"Rejected {SECRET}"}
            )
        assert failure == "storage"
        return fal_response(request)

    http_boundary(respond)

    def config(request):
        raise RuntimeError(f"Could not load {SECRET}")

    async def exercise():
        options = {"config": config} if failure == "configuration" else {}
        if failure == "storage":
            options["cache_max_bytes"] = 1
        async with embed(**options) as (upstream, client, operations):
            path = f"{TOPAZ}/credits"
            method = "GET"
            kwargs = {}
            if failure == "storage":
                path = f"{FAL}/recover"
                method = "POST"
                kwargs["json"] = {"reference": {"request_id": "r1", "model": MODEL}}
            expected = await upstream.request(method, path, **kwargs)
            assert expected.status_code == status and expected.json()["error"]["type"] == kind
            forwarded = await client.request(method, path, **kwargs)
            assert forwarded.status_code == status, forwarded.text
            assert forwarded.json() == expected.json()
            if failure == "provider":
                assert forwarded.json()["error"]["message"] == f"Rejected {SECRET}"
            else:
                assert SECRET not in forwarded.text
            assert operations.calls == [("owner", method, path)]

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-74")
def test_forwarded_errors_keep_the_upstream_payload(monkeypatch, http_boundary, tmp_path):
    """The embedded routes preserve the error object returned by the upstream server."""
    monkeypatch.setenv("TOPAZ_API_KEY", SECRET)

    def respond(request):
        return httpx.Response(401, json={"message": "Unforwarded provider request"})

    http_boundary(respond)

    async def exercise():
        async def refuse(request):
            return httpx.Response(
                502, json={"error": {"type": "api_error", "message": f"Rejected {SECRET}"}}
            )

        async with httpx.AsyncClient(
            transport=httpx.MockTransport(refuse), base_url="http://upstream.test"
        ) as upstream:
            app = create_app(
                job_service=JobService(
                    result_sink=discard,
                    provider_config=lambda _: TopazConfig(base_url="https://provider.test"),
                ),
                operations=ForwardingOperations(upstream, tmp_path),
                authenticate=lambda _: "owner",
                authorize=lambda *_: True,
            )
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://embedded.test"
            ) as client:
                response = await client.get(f"{TOPAZ}/credits")
                assert response.status_code == 502, response.text
                assert response.json()["error"] == {
                    "type": "api_error",
                    "message": f"Rejected {SECRET}",
                }

    asyncio.run(exercise())
