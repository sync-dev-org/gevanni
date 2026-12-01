import asyncio
import base64
import json
from dataclasses import asdict, replace

import httpx
import pytest
from typer.testing import CliRunner

from gevanni.core import GeminiConfig
from gevanni.core.models import Model
from gevanni.core.providers.base import Interaction, Provider
from gevanni.server import Job, Output, Session
from gevanni.server.media import Media


class TestModel(Model):
    __test__ = False
    app_id = "test-model"


class ContractProvider(Provider):
    """A test-only API with synchronous, queued and external-output responses."""

    name = "contract"
    models = {TestModel.app_id: TestModel}
    status_map = {
        "queued": "in_progress",
        "canceled": "cancelled",
        "nsfw": "rejected",
        **{
            status: status
            for status in (
                "in_progress",
                "completed",
                "failed",
                "cancelled",
                "incomplete",
                "requires_action",
                "requires_continuation",
                "rejected",
            )
        },
    }

    @staticmethod
    def parse_error(status_code, body, headers):
        from gevanni.core.errors import HTTPErrorDetails

        detail = body.get("error", {}) if isinstance(body, dict) else {}
        return HTTPErrorDetails(
            code=detail.get("code"),
            message=detail.get("message"),
            retryable=status_code == 429 or 500 <= status_code < 600,
        )

    @classmethod
    def connection(cls):
        return "https://provider.test/", {"authorization": "synthetic-private-key"}

    @classmethod
    def interpret(cls, payload, reference=None):
        from gevanni.core import ExternalReceipt, InteractionReference

        request_id = payload.get("id")
        reference = reference or InteractionReference(
            request_id,
            model=TestModel.app_id,
            status_url=payload.get("status_url"),
            cancel_url=payload.get("cancel_url"),
            can_fetch=payload.get("can_fetch", True),
            can_cancel=payload.get("can_cancel", True),
        )
        status = payload["status"]
        interaction = Interaction(
            request_id,
            cls.normalize_status(status),
            media=tuple(
                Media(
                    item.get("mime_type"),
                    data=base64.b64decode(item["data"]) if "data" in item else None,
                    url=item.get("url"),
                    extension_hint=item.get("extension"),
                )
                for item in payload.get("media", [])
            ),
            reference=reference,
            provider_status=status,
            metadata=payload.get("metadata", {}),
            receipt=ExternalReceipt(**payload["receipt"]) if "receipt" in payload else None,
        )
        return replace(interaction, value=payload["value"]) if "value" in payload else interaction

    async def create(self, job, parameters):
        from gevanni.core import AcceptedInteractionError

        response = await self.client.request("POST", "create", json={"model": job.app_id})
        payload = response.json()
        interaction = self.interpret(payload)
        if "upload_url" in payload:
            try:
                await self.client.request("POST", payload["upload_url"], json={"part": 1})
            except Exception as error:
                raise AcceptedInteractionError(
                    interaction.request_id,
                    interaction.status,
                    error,
                    reference=interaction.reference,
                    provider_status=interaction.provider_status,
                    metadata=interaction.metadata,
                ) from None
        return interaction

    async def fetch(self, request):
        reference = self.resolve_reference(request)
        response = await self.client.request(
            "GET", reference.status_url or f"{reference.model}/get"
        )
        return self.interpret(response.json(), reference)

    async def cancel(self, request):
        reference = self.resolve_reference(request)
        response = await self.client.request(
            "POST", reference.cancel_url or f"{reference.model}/cancel"
        )
        return self.interpret(response.json(), reference) if response.content else None


def completed(**values):
    return {
        "id": "accepted-1",
        "status": "completed",
        "media": [{"mime_type": "image/png", "data": base64.b64encode(b"image").decode()}],
        **values,
    }


@pytest.mark.req("SP-GEVANNI-46")
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("queued", "in_progress"),
        ("canceled", "cancelled"),
        ("nsfw", "rejected"),
        ("incomplete", "incomplete"),
        ("requires_action", "requires_action"),
        ("requires_continuation", "requires_continuation"),
        ("rejected", "rejected"),
    ],
)
def test_provider_status_is_retained_and_only_in_progress_is_polled(raw, expected):
    """Provider spellings remain available and only queued generation triggers a poll."""
    from gevanni.core import InteractionReference

    requests = []

    def respond(request):
        requests.append(request)
        status = "failed" if len(requests) == 2 else raw
        return httpx.Response(200, json={"id": "accepted-1", "status": status})

    async def exercise():
        async with Session(
            ContractProvider,
            transport=httpx.MockTransport(respond),
            poll_interval=0,
        ) as session:
            fetched = await session.fetch(
                InteractionReference("accepted-1", model=TestModel.app_id)
            )
            assert (fetched.status, fetched.provider_status) == (expected, raw)
        requests.clear()
        async with Session(
            ContractProvider,
            transport=httpx.MockTransport(respond),
            poll_interval=0,
        ) as session:
            result = await session.run(Job(app_id=TestModel.app_id, parameters={}))
        assert result.status == ("failed" if raw == "queued" else expected)
        assert len(requests) == (2 if raw == "queued" else 1)

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-47")
def test_reference_retains_model_and_urls_across_polls_and_other_sessions():
    """A retained reference routes later fetch and cancellation to the accepted URLs."""
    from gevanni.core import InteractionReference

    requests = []
    reference = InteractionReference(
        "accepted-1",
        TestModel.app_id,
        "https://provider.test/status/opaque",
        "https://provider.test/stop/opaque",
    )

    def respond(request):
        requests.append(request)
        if request.url.path == "/create":
            return httpx.Response(
                200, json={"id": "accepted-1", "status": "queued", **asdict(reference)}
            )
        if request.url.path == "/stop/opaque":
            return httpx.Response(200, json={"id": "accepted-1", "status": "canceled"})
        assert request.url.path == "/status/opaque"
        return httpx.Response(200, json=completed())

    async def exercise():
        async with Session(
            ContractProvider, transport=httpx.MockTransport(respond), poll_interval=0
        ) as first:
            result = await first.run(Job(app_id=TestModel.app_id, parameters={}))
        assert result.reference == reference
        assert result.artifacts[0].data == b"image"
        assert all(
            isinstance(value, str | bool) or value is None
            for value in asdict(result.reference).values()
        )
        async with Session(ContractProvider, transport=httpx.MockTransport(respond)) as second:
            fetched = await second.fetch(InteractionReference(**asdict(result.reference)))
            cancelled = await second.cancel(fetched.reference)
        assert fetched.reference == reference
        assert (cancelled.status, cancelled.provider_status, cancelled.reference) == (
            "cancelled",
            "canceled",
            reference,
        )

    asyncio.run(exercise())
    assert [request.url.path for request in requests] == [
        "/create",
        "/status/opaque",
        "/status/opaque",
        "/stop/opaque",
    ]


@pytest.mark.req("SP-GEVANNI-47")
@pytest.mark.parametrize("accepted", [False, True])
def test_submission_failure_preserves_acceptance_only_after_an_id_is_obtained(accepted):
    """An upload failure retains its accepted reference, state and HTTP cause without nesting."""
    from gevanni.core import AcceptedInteractionError, APIError

    requests = []

    def respond(request):
        requests.append(request)
        if request.url.path == "/create" and accepted:
            return httpx.Response(
                200,
                json={
                    "id": "accepted-1",
                    "status": "queued",
                    "upload_url": "upload",
                    "status_url": "status/accepted-1",
                    "cancel_url": "cancel/accepted-1",
                    "metadata": {"seed": 42},
                },
            )
        return httpx.Response(
            400, json={"error": {"code": "UPLOAD", "message": "synthetic-private-key"}}
        )

    async def exercise():
        async with Session(ContractProvider, transport=httpx.MockTransport(respond)) as session:
            with pytest.raises(AcceptedInteractionError if accepted else APIError) as caught:
                await session.run(Job(app_id=TestModel.app_id, parameters={}))
        error = caught.value
        if accepted:
            assert (error.request_id, error.status) == ("accepted-1", "in_progress")
            assert error.reference.model == TestModel.app_id
            assert error.reference.status_url == "status/accepted-1"
            assert error.result.reference == error.reference
            assert error.result.metadata == {"seed": 42}
            assert error.result.provider_status == "queued"
            error = error.cause
        assert isinstance(error, APIError)
        assert (error.status_code, error.code, error.message) == (400, "UPLOAD", "[REDACTED]")

    asyncio.run(exercise())
    assert len(requests) == (2 if accepted else 1)


@pytest.mark.req("SP-GEVANNI-47")
def test_provider_requires_reference_for_bare_id_but_cli_uses_job_model(tmp_path, create_cli):
    """Model-dependent operations reject bare IDs and accept the CLI job's model."""
    from gevanni.core import InteractionReferenceRequiredError
    from gevanni.core.providers import ProviderRegistry

    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(
            200,
            json=completed()
            if request.method == "GET"
            else {"id": "accepted-1", "status": "cancelled"},
        )

    async def exercise():
        async with Session(ContractProvider, transport=httpx.MockTransport(respond)) as session:
            for operation in (session.fetch, session.cancel):
                with pytest.raises(InteractionReferenceRequiredError) as caught:
                    await operation("accepted-1")
                assert caught.value.request_id == "accepted-1"
        assert requests == []

    asyncio.run(exercise())
    path = tmp_path / "job.json"
    path.write_text(
        '{\n  "app_id": "test-model",\n  "output_dir": "output",\n  "slug": "output"\n}\n'
    )
    registry = ProviderRegistry()
    registry.register(ContractProvider)
    app = create_cli(registry=registry, transport=httpx.MockTransport(respond))
    for operation in ("fetch", "cancel"):
        result = CliRunner().invoke(
            app,
            ["contract", operation, "--job-id", create_cli.recover("contract", path, "accepted-1")],
        )
        assert result.exit_code == 0, result.output
    assert [request.url.path for request in requests] == ["/test-model/get", "/test-model/cancel"]


@pytest.mark.req("SP-GEVANNI-48")
def test_synchronous_reference_disallows_both_operations_without_connecting():
    """Synchronous completion returns bytes once and its reference rejects fetch and cancel."""
    from gevanni.core import OperationNotSupportedError

    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json=completed(id=None))

    async def exercise():
        async with Session(ContractProvider, transport=httpx.MockTransport(respond)) as session:
            result = await session.run(Job(app_id=TestModel.app_id, parameters={}))
            assert result.request_id is None
            assert result.reference.model == TestModel.app_id
            assert not result.reference.can_fetch and not result.reference.can_cancel
            assert result.artifacts[0].data == b"image"
        async with Session(ContractProvider, transport=httpx.MockTransport(respond)) as session:
            for name in ("fetch", "cancel"):
                with pytest.raises(OperationNotSupportedError) as caught:
                    await getattr(session, name)(result.reference)
                assert caught.value.operation == name
                assert caught.value.reference == result.reference

    asyncio.run(exercise())
    assert [request.method for request in requests] == ["POST"]


@pytest.mark.req("SP-GEVANNI-48")
@pytest.mark.parametrize("confirmed", ["queued", "canceled"])
def test_cancel_acknowledgement_requires_a_status_fetch(confirmed):
    """An empty cancellation acknowledgement returns only the state confirmed by fetching."""
    from gevanni.core import InteractionReference

    requests = []

    def respond(request):
        requests.append(request)
        return (
            httpx.Response(202)
            if request.method == "POST"
            else httpx.Response(200, json={"id": "accepted-1", "status": confirmed})
        )

    async def exercise():
        async with Session(ContractProvider, transport=httpx.MockTransport(respond)) as session:
            result = await session.cancel(InteractionReference("accepted-1", TestModel.app_id))
        assert (result.status, result.provider_status) == (
            "in_progress" if confirmed == "queued" else "cancelled",
            confirmed,
        )

    asyncio.run(exercise())
    assert [request.method for request in requests] == ["POST", "GET"]


@pytest.mark.req("SP-GEVANNI-48")
def test_result_capabilities_apply_to_the_generation_not_the_provider():
    """Two accepted generations from one provider can expose different cancellation operations."""
    from gevanni.core import InteractionReference, OperationNotSupportedError

    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(400, json={"error": {"code": "STARTED"}})

    async def exercise():
        from gevanni.core import APIError

        async with Session(ContractProvider, transport=httpx.MockTransport(respond)) as session:
            unsupported = InteractionReference("one", TestModel.app_id, can_cancel=False)
            with pytest.raises(OperationNotSupportedError):
                await session.cancel(unsupported)
            assert requests == []
            with pytest.raises(APIError) as caught:
                await session.cancel(InteractionReference("two", TestModel.app_id))
            assert caught.value.code == "STARTED"

    asyncio.run(exercise())
    assert len(requests) == 1


@pytest.mark.req("SP-GEVANNI-49")
@pytest.mark.parametrize("fail_poll", [False, True])
def test_metadata_and_references_are_retained_and_redacted_recursively(fail_poll):
    """Seed, expiry and request metadata survive polling while all returned strings hide secrets."""
    from gevanni.core import AcceptedInteractionError

    def respond(request):
        if request.url.path == "/create":
            return httpx.Response(
                200,
                json={
                    "id": "accepted-1",
                    "status": "queued",
                    "status_url": "https://provider.test/synthetic-private-key/status",
                    "metadata": {
                        "seed": 42,
                        "request_id": "provider-1",
                        "expires_at": "2030-01-01",
                        "nested": [{"synthetic-private-key": "prefix:synthetic-private-key"}],
                    },
                },
            )
        if fail_poll:
            return httpx.Response(400, json={"error": {"message": "synthetic-private-key"}})
        return httpx.Response(200, json=completed(metadata={"usage": {"tokens": 5}}))

    async def exercise():
        async with Session(
            ContractProvider, transport=httpx.MockTransport(respond), poll_interval=0
        ) as session:
            if fail_poll:
                with pytest.raises(AcceptedInteractionError) as caught:
                    await session.run(Job(app_id=TestModel.app_id, parameters={}))
                result = caught.value.result
            else:
                result = await session.run(Job(app_id=TestModel.app_id, parameters={}))
        assert result.metadata["seed"] == 42
        assert result.metadata["expires_at"] == "2030-01-01"
        assert result.metadata["request_id"] == "provider-1"
        assert result.metadata["nested"] == [{"[REDACTED]": "prefix:[REDACTED]"}]
        assert result.reference.status_url == "https://provider.test/[REDACTED]/status"
        if not fail_poll:
            assert result.metadata["usage"] == {"tokens": 5}
        assert "synthetic-private-key" not in repr(result)

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-50")
@pytest.mark.parametrize("stored", [False, True])
def test_external_receipt_is_returned_or_saved_without_media(tmp_path, stored):
    """External completion returns a typed receipt or saves it as evidence in a new take."""
    from gevanni.core import ExternalReceipt

    def respond(request):
        assert request.url.path == "/create"
        return httpx.Response(
            200,
            json=completed(
                media=[],
                receipt={
                    "destination": "s3://bucket/output",
                    "metadata": {"etag": "etag-1", "credential": "synthetic-private-key"},
                },
                metadata={"seed": 42},
            ),
        )

    async def exercise():
        async with Session(ContractProvider, transport=httpx.MockTransport(respond)) as session:
            output = (
                Output(output_dir=tmp_path / "out", slug="result", version=2) if stored else None
            )
            results = [
                await session.run(Job(app_id=TestModel.app_id, parameters={}), output=output)
                for _ in range(2)
            ]
        for index, result in enumerate(results, 1):
            assert (result.status, result.artifacts) == ("completed", ())
            assert isinstance(result.receipt, ExternalReceipt)
            assert result.receipt.destination == "s3://bucket/output"
            assert result.receipt.metadata == {"etag": "etag-1", "credential": "[REDACTED]"}
            assert result.metadata["seed"] == 42
            assert result.take == (index if stored else None)
            if stored:
                path = tmp_path / f"out/v2-{index}/result_v2-{index}.external.json"
                assert result.receipt.file_path == path
                payload = json.loads(path.read_text())
                assert payload["destination"] == result.receipt.destination
                assert payload["metadata"] == result.receipt.metadata
                assert payload["request_id"] == "accepted-1"
                assert payload["status"] == "completed"
                assert "synthetic-private-key" not in path.read_text()
            else:
                assert result.receipt.file_path is None
        if not stored:
            assert list(tmp_path.iterdir()) == []

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-75")
def test_completed_without_media_or_receipt_is_an_accepted_failure():
    """Completion without files, values or external delivery retains its accepted reference."""
    from gevanni.core import AcceptedInteractionError

    async def exercise():
        async with Session(
            ContractProvider,
            transport=httpx.MockTransport(
                lambda request: httpx.Response(200, json=completed(media=[]))
            ),
        ) as session:
            with pytest.raises(AcceptedInteractionError) as caught:
                await session.run(Job(app_id=TestModel.app_id, parameters={}))
        assert (caught.value.request_id, caught.value.status) == ("accepted-1", "completed")
        assert caught.value.reference.model == TestModel.app_id

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-75")
@pytest.mark.req("SP-GEVANNI-36")
@pytest.mark.req("SP-GEVANNI-45")
@pytest.mark.parametrize("stored", [False, True])
@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (
            {
                "text": "日本語\ntranscript",
                "words": [{"start": 0, "end": 1.25}],
                "synthetic-private-key": "prefix:synthetic-private-key",
                "empty": None,
            },
            {
                "text": "日本語\ntranscript",
                "words": [{"start": 0, "end": 1.25}],
                "[REDACTED]": "prefix:[REDACTED]",
                "empty": None,
            },
        ),
        ("日本語\nanswer synthetic-private-key", "日本語\nanswer [REDACTED]"),
        *[(value, value) for value in (False, 0, "", [], {}, None)],
    ],
)
def test_value_only_completion_returns_lossless_redacted_json(tmp_path, stored, value, expected):
    """Any present JSON value becomes one artifact, preserving structure and hiding secrets."""

    async def exercise():
        async with Session(
            ContractProvider,
            transport=httpx.MockTransport(
                lambda request: httpx.Response(200, json=completed(media=[], value=value))
            ),
        ) as session:
            output = (
                Output(output_dir=tmp_path / "G-0001_demo/out", slug="result") if stored else None
            )
            result = await session.run(Job(app_id=TestModel.app_id, parameters={}), output=output)
        assert result.status == "completed"
        assert len(result.artifacts) == 1
        artifact = result.artifacts[0]
        assert artifact.mime_type == "application/json"
        if stored:
            assert artifact.data is None
            assert artifact.file_path == tmp_path / "G-0001_demo/out/v1-1/G-0001_demo_v1-1-1.json"
            content = artifact.file_path.read_bytes()
            assert result.take == 1
        else:
            content = artifact.data
            assert artifact.file_path is None
            assert result.take is None
            assert list(tmp_path.iterdir()) == []
        assert json.loads(content) == expected
        assert b"synthetic-private-key" not in content

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-75")
@pytest.mark.parametrize("kind", ["file", "receipt", "unfinished"])
def test_values_do_not_replace_files_receipts_or_unfinished_states(kind):
    """A value is materialized only for a completion without files or external delivery."""
    payload = completed(value={"text": "incidental metadata"})
    if kind == "receipt":
        payload.update(media=[], receipt={"destination": "s3://bucket/output"})
    elif kind == "unfinished":
        payload.update(media=[], status="requires_action")

    async def exercise():
        async with Session(
            ContractProvider,
            transport=httpx.MockTransport(lambda request: httpx.Response(200, json=payload)),
        ) as session:
            result = await session.run(Job(app_id=TestModel.app_id, parameters={}))
        if kind == "file":
            assert [(item.mime_type, item.data) for item in result.artifacts] == [
                ("image/png", b"image")
            ]
        else:
            assert result.artifacts == ()
            assert (
                result.receipt is not None
                if kind == "receipt"
                else result.status == "requires_action"
            )

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-51")
@pytest.mark.parametrize(
    ("mime", "hint", "suffix"),
    [
        (None, "glb", ".glb"),
        ("application/x-unknown", ".zip", ".zip"),
        ("image/png", ".zip", ".png"),
    ],
)
def test_provider_extension_falls_back_only_for_unknown_mime(tmp_path, mime, hint, suffix):
    """Storage falls back to a provider extension while recognized MIME still takes precedence."""
    from gevanni.server.media import save_media

    async def download(url):
        raise AssertionError("Inline media should not download")

    paths = asyncio.run(
        save_media(
            Output(output_dir=tmp_path, slug="asset"),
            [Media(mime, data=b"asset", extension_hint=hint)],
            take=1,
            download=download,
        )
    )
    assert paths == [tmp_path / f"v1-1/asset_v1-1-1{suffix}"]
    assert paths[0].read_bytes() == b"asset"


@pytest.mark.req("SP-GEVANNI-49")
@pytest.mark.parametrize("api", ["gemini", "vertex-content", "vertex-predict", "vertex-stream"])
def test_google_results_preserve_response_metadata_without_media_payloads(api):
    """Google response metadata survives each generation API without retaining encoded media."""
    import json

    from google.auth.credentials import AnonymousCredentials

    from gevanni.core import VertexAIConfig

    metadata = {"request_id": "provider-2", "usage": {"tokens": 5}}
    if api == "gemini":
        metadata.update(object="interaction", created="2030-01-01", updated="2030-01-02")
        payload = {
            "id": "accepted-1",
            "status": "completed",
            **metadata,
            "steps": [
                {
                    "type": "model_output",
                    "content": [{"type": "image", "mime_type": "image/png", "data": "aW1hZ2U="}],
                }
            ],
        }
    elif api == "vertex-content":
        metadata["responseId"] = "response-2"
        payload = {
            **metadata,
            "candidates": [
                {
                    "content": {
                        "parts": [{"inlineData": {"mimeType": "image/png", "data": "aW1hZ2U="}}]
                    }
                }
            ],
        }
    elif api == "vertex-predict":
        metadata.update(deployedModelId="deployment-2", model="lyria-002", modelDisplayName="Lyria")
        payload = {**metadata, "predictions": [{"bytesBase64Encoded": "YXVkaW8="}]}
    else:
        events = [
            {
                "event_type": "content.start",
                "index": 0,
                "content": {"type": "audio", "mime_type": "audio/mpeg"},
            },
            {"event_type": "content.delta", "index": 0, "delta": {"data": "YXVkaW8="}},
            {
                "event_type": "interaction.complete",
                "interaction": {"status": "completed", "id": "", **metadata},
            },
        ]

    def respond(request):
        if api == "vertex-stream":
            return httpx.Response(
                200, text="".join(f"data: {json.dumps(event)}\n\n" for event in events)
            )
        return httpx.Response(200, json=payload)

    async def exercise():
        provider = "gemini" if api == "gemini" else "vertex-ai"
        config = (
            GeminiConfig(api_key="synthetic-key")
            if api == "gemini"
            else VertexAIConfig(
                project="test", location="global", credentials=AnonymousCredentials()
            )
        )
        model = {"vertex-predict": "lyria-002", "vertex-stream": "lyria-3-pro-preview"}.get(
            api, "gemini-nano-banana-2.1"
        )
        async with Session(
            provider, config=config, transport=httpx.MockTransport(respond)
        ) as session:
            result = await session.run(Job(app_id=model, parameters={"prompt": "Create"}))
        assert {key: result.metadata[key] for key in metadata} == metadata
        assert result.reference.model == model
        assert result.artifacts[0].data in (b"audio", b"image")

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-50")
@pytest.mark.req("SP-GEVANNI-36")
@pytest.mark.parametrize("stored", [False, True])
def test_external_receipts_skip_media_and_reserve_distinct_takes(tmp_path, stored):
    """External delivery skips downloads and concurrent receipt files reserve distinct takes."""

    async def exercise():
        submitted = asyncio.Event()
        submissions = []

        async def respond(request):
            if request.url.path == "/create":
                submissions.append(request)
                if len(submissions) == 2:
                    submitted.set()
                await asyncio.wait_for(submitted.wait(), 1)
                return httpx.Response(
                    200,
                    json=completed(
                        media=[{"mime_type": "image/png", "url": "https://cdn.test/image"}],
                        receipt={
                            "destination": "s3://bucket/output",
                            "metadata": {"etag": "etag-1"},
                        },
                    ),
                )
            raise AssertionError("External delivery must not download media")

        output = Output(output_dir=tmp_path, slug="result") if stored else None
        async with Session(ContractProvider, transport=httpx.MockTransport(respond)) as session:
            results = await asyncio.gather(
                *(
                    session.run(Job(app_id=TestModel.app_id, parameters={}), output=output)
                    for _ in range(2)
                )
            )
        assert {result.take for result in results} == ({1, 2} if stored else {None})
        for result in results:
            assert result.artifacts == ()
            if stored:
                directory = tmp_path / f"v1-{result.take}"
                assert (
                    result.receipt.file_path == directory / f"result_v1-{result.take}.external.json"
                )
                assert [path.suffix for path in directory.iterdir()] == [".json"]
            else:
                assert result.receipt.file_path is None
                assert list(tmp_path.iterdir()) == []

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-49")
@pytest.mark.req("SP-GEVANNI-50")
def test_cli_returns_receipts_and_preserves_the_output_without_result_metadata(
    tmp_path, create_cli
):
    """The CLI adds an external receipt and keeps result metadata in the library only."""
    from gevanni.core.providers import ProviderRegistry

    registry = ProviderRegistry()
    registry.register(ContractProvider)
    path = tmp_path / "job.json"
    path.write_text(
        json.dumps(
            {"app_id": "test-model", "parameters": {}, "output_dir": "out", "slug": "result"}
        )
    )
    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            200,
            json=completed(
                media=[],
                metadata={"seed": 42, "credential": "synthetic-private-key"},
                receipt={"destination": "s3://bucket/output", "metadata": {"etag": "etag-1"}},
            ),
        )
    )
    result = CliRunner().invoke(
        create_cli(registry=registry, transport=transport),
        ["contract", "run", "-c", str(path)],
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["status"] == "completed"
    assert "metadata" not in payload
    assert payload["takes"][0]["batches"] == []
    assert payload["receipt"] == {
        "destination": "s3://bucket/output",
        "metadata": {"etag": "etag-1"},
        "file_path": (tmp_path / "out/v1-1/result_v1-1.external.json")
        .relative_to(tmp_path)
        .as_posix(),
    }
    assert "synthetic-private-key" not in result.stdout


@pytest.mark.req("SP-GEVANNI-47")
@pytest.mark.req("SP-GEVANNI-35")
@pytest.mark.parametrize("provider", ["gemini", "vertex-ai"])
@pytest.mark.parametrize("operation", ["fetch", "cancel"])
def test_google_operations_ignore_reference_urls_and_keep_credentials_on_configured_host(
    provider, operation
):
    """Google operations use their configured routes even when references name another host."""
    from google.oauth2.credentials import Credentials

    from gevanni.core import InteractionReference, VertexAIConfig

    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json={"id": "accepted-1", "status": "cancelled"})

    async def exercise():
        config = (
            GeminiConfig(api_key="synthetic-key", base_url="https://configured.test/prefix/")
            if provider == "gemini"
            else VertexAIConfig(
                project="test-project",
                location="global",
                base_url="https://configured.test/prefix/",
                credentials=Credentials(token="synthetic-adc-token"),
            )
        )
        reference = InteractionReference(
            "accepted-1",
            model="gemini-omni-1.2-flash",
            status_url="https://untrusted.test/status",
            cancel_url="https://untrusted.test/cancel",
        )
        async with Session(
            provider, config=config, transport=httpx.MockTransport(respond)
        ) as session:
            result = await getattr(session, operation)(reference)
        assert result.request_id == "accepted-1"

    asyncio.run(exercise())
    assert len(requests) == 1
    request = requests[0]
    route = (
        "v1beta/interactions"
        if provider == "gemini"
        else "v1/projects/test-project/locations/global/interactions"
    )
    suffix = "/cancel" if operation == "cancel" else ""
    assert str(request.url) == f"https://configured.test/prefix/{route}/accepted-1{suffix}"
    assert request.method == ("POST" if operation == "cancel" else "GET")
    if provider == "gemini":
        assert request.headers["x-goog-api-key"] == "synthetic-key"
        assert "authorization" not in request.headers
    else:
        assert request.headers["authorization"] == "Bearer synthetic-adc-token"
        assert "x-goog-api-key" not in request.headers


@pytest.mark.req("SP-GEVANNI-47")
@pytest.mark.req("SP-GEVANNI-35")
@pytest.mark.parametrize("provider", ["gemini", "vertex-ai"])
def test_google_responses_do_not_add_urls_to_references(provider):
    """Google response URL fields do not become routing values, regardless of their types."""
    from google.oauth2.credentials import Credentials

    from gevanni.core import VertexAIConfig

    def respond(request):
        return httpx.Response(
            200,
            json={
                "id": "accepted-1",
                "status": "failed",
                "status_url": {"url": "https://untrusted.test/status"},
                "cancel_url": [42],
            },
        )

    async def exercise():
        config = (
            GeminiConfig(api_key="synthetic-key", base_url="https://configured.test/")
            if provider == "gemini"
            else VertexAIConfig(
                project="test-project",
                credentials=Credentials(token="synthetic-adc-token"),
                base_url="https://configured.test/",
            )
        )
        async with Session(
            provider, config=config, transport=httpx.MockTransport(respond)
        ) as session:
            result = await session.fetch("accepted-1")
        assert result.reference.status_url is None
        assert result.reference.cancel_url is None

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-47")
@pytest.mark.req("SP-GEVANNI-35")
@pytest.mark.parametrize("operation", ["fetch", "cancel"])
def test_empty_reference_id_is_rejected_before_http_just_like_a_bare_id(operation):
    """Both forms of an empty ID raise the same ValueError before sending a request."""
    from gevanni.core import InteractionReference
    from gevanni.core.http import RestClient
    from gevanni.core.providers.gemini import GeminiProvider
    from gevanni.core.runner import Runner

    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json={"id": "", "status": "cancelled"})

    async def exercise():
        async with RestClient(
            "https://configured.test/", transport=httpx.MockTransport(respond)
        ) as client:
            runner = Runner(GeminiProvider(client, config=GeminiConfig(api_key="synthetic-key")))
            errors = []
            for request in ("", InteractionReference("")):
                with pytest.raises(ValueError) as caught:
                    if operation == "fetch":
                        await runner.fetch(request)
                    else:
                        await runner.cancel(request)
                errors.append(str(caught.value))
            assert errors == ["The interaction ID must not be empty"] * 2

    asyncio.run(exercise())
    assert requests == []


@pytest.mark.req("SP-GEVANNI-47")
@pytest.mark.req("SP-GEVANNI-35")
@pytest.mark.parametrize("operation", ["run", "fetch", "cancel"])
def test_result_keeps_the_accepted_id_when_the_provider_response_id_changes(operation):
    """Results and their references use the accepted ID even when a later response differs."""
    from gevanni.core import InteractionReference

    def respond(request):
        if request.url.path == "/create":
            return httpx.Response(200, json={"id": "accepted-1", "status": "queued"})
        if request.method == "POST":
            return httpx.Response(200, json={"id": "different-id", "status": "cancelled"})
        return httpx.Response(200, json=completed(id="different-id"))

    async def exercise():
        async with Session(
            ContractProvider, transport=httpx.MockTransport(respond), poll_interval=0
        ) as session:
            if operation == "run":
                result = await session.run(Job(app_id=TestModel.app_id, parameters={}))
            else:
                result = await getattr(session, operation)(
                    InteractionReference("accepted-1", TestModel.app_id)
                )
        assert result.request_id == result.reference.request_id == "accepted-1"

    asyncio.run(exercise())
