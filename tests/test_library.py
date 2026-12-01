import asyncio
import base64
import json
import os
import subprocess
import sys
import threading
import time
from datetime import UTC, datetime, timedelta

import google.auth
import httpx
import pytest
from google.auth.credentials import Credentials


class LocalCredentials(Credentials):
    def __init__(self, token="synthetic-initial-token", *, expired=False):
        super().__init__()
        self.token = token
        self.expiry = datetime.now(UTC).replace(tzinfo=None) + timedelta(hours=-1 if expired else 1)
        self.refreshes = 0
        self.refresh_entered = threading.Event()
        self.fail_refresh = False

    def refresh(self, request):
        self.refreshes += 1
        # A second caller would enter refresh while this external operation is pending.
        self.refresh_entered.wait(0.05)
        self.refresh_entered.set()
        previous = self.token
        self.token = "synthetic-refreshed-token"
        if self.fail_refresh:
            raise RuntimeError(f"refresh failed: {previous}, {self.token}")
        self.expiry = datetime.now(UTC).replace(tzinfo=None) + timedelta(hours=1)


@pytest.fixture
def credentials(monkeypatch):
    value = LocalCredentials()
    calls = []

    def default(**kwargs):
        calls.append(kwargs)
        return value, "unused-adc-project"

    monkeypatch.setattr(google.auth, "default", default)
    for name in (
        "GEMINI_API_KEY",
        "GOOGLE_GEMINI_BASE_URL",
        "GOOGLE_CLOUD_PROJECT",
        "GOOGLE_CLOUD_LOCATION",
        "GOOGLE_VERTEX_BASE_URL",
    ):
        monkeypatch.delenv(name, raising=False)
    return value, calls


def image_response(request_id="image-001", data=b"generated image", status="completed"):
    return {
        "id": request_id,
        "status": status,
        "steps": [
            {
                "type": "model_output",
                "content": [
                    {
                        "type": "image",
                        "mime_type": "image/png",
                        "data": base64.b64encode(data).decode(),
                    }
                ],
            }
        ],
    }


def music_stream():
    events = [
        {"event_type": "content.start", "index": 0, "content": {"type": "text"}},
        {"event_type": "content.delta", "index": 0, "delta": {"text": "A song\n"}},
        {"event_type": "content.start", "index": 1, "content": {"type": "audio"}},
        {
            "event_type": "content.delta",
            "index": 1,
            "delta": {"mime_type": "audio/mpeg", "data": base64.b64encode(b"MP3").decode()},
        },
        {"event_type": "interaction.complete", "interaction": {"status": "completed"}},
    ]
    return "".join(f"data: {json.dumps(event)}\n\n" for event in events)


@pytest.mark.req("SP-GEVANNI-35")
@pytest.mark.parametrize("provider", ["gemini", "vertex-ai"])
def test_validation_uses_no_authentication_connection_or_storage(tmp_path, credentials, provider):
    """Jobs can be validated inside a session without configuring credentials or an endpoint."""
    from gevanni.core import Job, JobValidationError, Session, ValidationResult

    def respond(request):
        raise AssertionError("Validation must not connect")

    async def exercise():
        async with Session(provider, transport=httpx.MockTransport(respond)) as session:
            job = Job.from_mapping(
                {"app_id": "gemini-nano-banana-2.1", "parameters": {"prompt": "A robot"}},
                base_dir=tmp_path,
            )
            result = session.validate(job)
            assert isinstance(result, ValidationResult)
            assert (result.app_id, result.status, result.request_id) == (job.app_id, "valid", None)
            with pytest.raises(JobValidationError) as caught:
                session.validate(job.model_copy(update={"parameters": {"image_size": "8K"}}))
            assert {issue.location[0] for issue in caught.value.issues} >= {"prompt", "image_size"}

    asyncio.run(exercise())
    assert credentials[1] == []
    assert list(tmp_path.iterdir()) == []


@pytest.mark.req("SP-GEVANNI-35")
@pytest.mark.req("SP-GEVANNI-36")
@pytest.mark.parametrize("provider", ["gemini", "vertex-ai"])
def test_generation_poll_fetch_and_cancel_return_typed_results(tmp_path, credentials, provider):
    """Both APIs poll generation and support retrieval and cancellation through one session."""
    from gevanni.core import GeminiConfig, VertexAIConfig
    from gevanni.server import Job, Output, Result, Session

    requests = []

    def respond(request):
        requests.append(request)
        if request.url.path.endswith("/cancel"):
            payload = {"id": "video-001", "status": "cancelled"}
        elif request.method == "POST":
            payload = {"id": "video-001", "status": "in_progress"}
        else:
            payload = image_response("video-001")
        return httpx.Response(200, json=payload)

    reference = tmp_path / "reference.png"
    reference.write_bytes(b"reference")
    job = Job.from_mapping(
        {
            "app_id": "gemini-omni-1.2-flash",
            "parameters": {"prompt": "A camera move", "images": ["reference.png"]},
        },
        base_dir=tmp_path,
    )
    config = (
        GeminiConfig(api_key="synthetic-key", base_url="https://gemini.test")
        if provider == "gemini"
        else VertexAIConfig(
            project="project", credentials=credentials[0], base_url="https://vertex.test"
        )
    )

    async def exercise():
        async with Session(
            provider, config=config, transport=httpx.MockTransport(respond), poll_interval=0
        ) as session:
            generated = await session.run(job)
            assert isinstance(generated, Result)
            assert (generated.request_id, generated.status, generated.take) == (
                "video-001",
                "completed",
                None,
            )
            assert generated.artifacts[0].data == b"generated image"
            reference.unlink()
            retrieved = await session.fetch(
                "video-001", output=Output(output_dir=tmp_path / "output", slug="robot", version=2)
            )
            assert retrieved.take == 1
            assert retrieved.artifacts[0].file_path == tmp_path / "output/v2-1/robot_v2-1-1.png"
            assert retrieved.artifacts[0].file_path.read_bytes() == b"generated image"
            cancelled = await session.cancel("video-001")
            assert (cancelled.request_id, cancelled.status, cancelled.artifacts) == (
                "video-001",
                "cancelled",
                (),
            )

    asyncio.run(exercise())
    assert [request.method for request in requests] == ["POST", "GET", "GET", "POST"]
    assert credentials[1] == []


@pytest.mark.req("SP-GEVANNI-35")
@pytest.mark.req("SP-GEVANNI-36")
@pytest.mark.parametrize("kind", ["synchronous", "stream", "music", "url"])
def test_generation_returns_ordered_bytes_without_destination_or_take(tmp_path, credentials, kind):
    """Synchronous, streamed, music and downloaded output preserve bytes and MIME without files."""
    from gevanni.core import GeminiConfig, Job, Session, VertexAIConfig

    requests = []

    def respond(request):
        requests.append(request)
        if kind == "url" and request.url.host == "cdn.test":
            assert "authorization" not in request.headers
            return httpx.Response(200, content=b"downloaded image")
        if kind == "stream":
            return httpx.Response(
                200, text=music_stream(), headers={"content-type": "text/event-stream"}
            )
        if kind == "synchronous":
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {
                                        "inlineData": {
                                            "mimeType": "image/png",
                                            "data": base64.b64encode(b"PNG").decode(),
                                        }
                                    }
                                ]
                            }
                        }
                    ]
                },
            )
        if kind == "url":
            # A provider can return a remote artifact to the shared download path.
            return httpx.Response(200, json={"asset": "https://cdn.test/image"})
        payload = image_response()
        payload["model"] = "lyria-3.5"
        payload["steps"][0]["content"] = [
            {"type": "text", "text": "A song\n"},
            {"type": "audio", "mime_type": "audio/mpeg", "data": base64.b64encode(b"MP3").decode()},
        ]
        return httpx.Response(200, json=payload)

    provider = "gemini" if kind == "music" else "vertex-ai"
    config = (
        GeminiConfig(api_key="synthetic-key", base_url="https://gemini.test")
        if provider == "gemini"
        else VertexAIConfig(
            project="project", credentials=credentials[0], base_url="https://vertex.test"
        )
    )
    if kind == "url":
        from gevanni.core import Media
        from gevanni.core.providers.base import Interaction
        from gevanni.core.providers.gemini import GeminiProvider

        class DownloadProvider(GeminiProvider):
            @classmethod
            def connection(cls):
                return "https://provider.test/", {}

            async def create(self, job, parameters):
                response = await self.client.request("POST", "generate")
                return Interaction(
                    "remote-001", "completed", (Media("image/png", url=response.json()["asset"]),)
                )

        provider, config = DownloadProvider, None
    app_id = (
        "lyria-3-pro-preview"
        if kind == "stream"
        else ("lyria-3.5" if kind == "music" else "gemini-nano-banana-2.1")
    )
    job = Job.from_mapping(
        {"app_id": app_id, "parameters": {"prompt": "Generate"}}, base_dir=tmp_path
    )

    async def exercise():
        async with Session(
            provider, config=config, transport=httpx.MockTransport(respond)
        ) as session:
            result = await session.run(job)
        assert result.status == "completed"
        assert result.request_id == (
            "image-001" if kind == "music" else "remote-001" if kind == "url" else None
        )
        assert not hasattr(result, "take")
        assert all(not hasattr(item, "file_path") for item in result.artifacts)
        assert [(item.mime_type, item.data) for item in result.artifacts] == (
            [("text/plain", b"A song\n"), ("audio/mpeg", b"MP3")]
            if kind in {"stream", "music"}
            else [("image/png", b"downloaded image" if kind == "url" else b"PNG")]
        )

    asyncio.run(exercise())
    assert list(tmp_path.iterdir()) == []
    assert sum(request.method == "POST" for request in requests) == 1


@pytest.mark.req("SP-GEVANNI-36")
def test_concurrent_requests_keep_distinct_ids_and_save_distinct_takes(tmp_path):
    """Concurrent generations save every output under a different take and submit only once each."""
    from gevanni.core import GeminiConfig
    from gevanni.server import Job, Output, Session

    async def exercise():
        both_submitted = asyncio.Event()
        calls = []

        async def respond(request):
            calls.append(request)
            number = len(calls)
            if number == 2:
                both_submitted.set()
            await asyncio.wait_for(both_submitted.wait(), 1)
            return httpx.Response(
                200, json=image_response(f"id-{number}", f"image {number}".encode())
            )

        job = Job(app_id="gemini-nano-banana-2.1", parameters={"prompt": "A robot"})
        output = Output(output_dir=tmp_path / "output", slug="robot", version=3)
        async with Session(
            "gemini",
            config=GeminiConfig(api_key="synthetic-key"),
            transport=httpx.MockTransport(respond),
        ) as session:
            results = await asyncio.gather(
                session.run(job, output=output), session.run(job, output=output)
            )
        assert {result.request_id for result in results} == {"id-1", "id-2"}
        assert {result.take for result in results} == {1, 2}
        assert {result.artifacts[0].file_path.read_bytes() for result in results} == {
            b"image 1",
            b"image 2",
        }
        assert {result.artifacts[0].file_path.name for result in results} == {
            "robot_v3-1-1.png",
            "robot_v3-2-1.png",
        }
        assert len(calls) == 2

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-37")
def test_explicit_settings_override_environment_per_field_and_sessions_do_not_mix(monkeypatch):
    """Explicit fields override environment values; omitted fields fall back independently."""
    from gevanni.core import GeminiConfig, Session, VertexAIConfig

    monkeypatch.setenv("GEMINI_API_KEY", "environment-key")
    monkeypatch.setenv("GOOGLE_GEMINI_BASE_URL", "https://environment.test/prefix")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "environment-project")
    monkeypatch.setenv("GOOGLE_CLOUD_LOCATION", "environment-location")
    monkeypatch.setenv("GOOGLE_VERTEX_BASE_URL", "https://environment-vertex.test/prefix")
    original = dict(os.environ)
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json={"id": "id", "status": "cancelled"})

    async def exercise():
        async with (
            Session(
                "gemini",
                config=GeminiConfig(api_key="explicit-key"),
                transport=httpx.MockTransport(respond),
            ) as first,
            Session(
                "gemini",
                config=GeminiConfig(base_url="https://explicit.test"),
                transport=httpx.MockTransport(respond),
            ) as second,
        ):
            await asyncio.gather(first.cancel("id"), second.cancel("id"))
        async with (
            Session(
                "vertex-ai",
                config=VertexAIConfig(
                    project="explicit-project", credentials=LocalCredentials("explicit-token")
                ),
                transport=httpx.MockTransport(respond),
            ) as first,
            Session(
                "vertex-ai",
                config=VertexAIConfig(
                    location="global",
                    base_url="https://explicit-vertex.test",
                    credentials=LocalCredentials("other-token"),
                ),
                transport=httpx.MockTransport(respond),
            ) as second,
        ):
            await asyncio.gather(first.cancel("id"), second.cancel("id"))

    asyncio.run(exercise())
    observed = {str(request.url): request for request in requests}
    assert (
        observed["https://environment.test/prefix/v1beta/interactions/id/cancel"].headers[
            "x-goog-api-key"
        ]
        == "explicit-key"
    )
    assert (
        observed["https://explicit.test/v1beta/interactions/id/cancel"].headers["x-goog-api-key"]
        == "environment-key"
    )
    assert (
        observed[
            "https://environment-vertex.test/prefix/v1/projects/explicit-project/locations/environment-location/interactions/id/cancel"
        ].headers["authorization"]
        == "Bearer explicit-token"
    )
    assert (
        observed[
            "https://explicit-vertex.test/v1/projects/environment-project/locations/global/interactions/id/cancel"
        ].headers["authorization"]
        == "Bearer other-token"
    )
    assert dict(os.environ) == original


@pytest.mark.req("SP-GEVANNI-37")
def test_concurrent_requests_initialize_and_refresh_credentials_once(monkeypatch):
    """Credential initialization and refresh are serialized while HTTP requests can overlap."""
    from gevanni.core import Session, VertexAIConfig

    credentials = LocalCredentials(expired=True)
    initialized = []

    def default(**kwargs):
        initialized.append(kwargs)
        time.sleep(0.02)
        return credentials, "unused"

    monkeypatch.setattr(google.auth, "default", default)

    async def exercise():
        both_requests = asyncio.Event()
        requests = []

        async def respond(request):
            requests.append(request)
            if len(requests) == 2:
                both_requests.set()
            await asyncio.wait_for(both_requests.wait(), 1)
            assert request.headers["authorization"] == "Bearer synthetic-refreshed-token"
            return httpx.Response(
                200, json={"id": request.url.path.split("/")[-2], "status": "cancelled"}
            )

        async with Session(
            "vertex-ai",
            config=VertexAIConfig(project="project"),
            transport=httpx.MockTransport(respond),
        ) as session:
            results = await asyncio.gather(session.cancel("one"), session.cancel("two"))
        assert {result.request_id for result in results} == {"one", "two"}

    asyncio.run(exercise())
    assert initialized == [{"scopes": ["https://www.googleapis.com/auth/cloud-platform"]}]
    assert credentials.refreshes == 1


@pytest.mark.req("SP-GEVANNI-38")
def test_json_and_mapping_use_the_same_validation_and_relative_inputs(tmp_path):
    """JSON and mapping jobs send identical requests using the supplied base directory."""
    from gevanni.core import GeminiConfig, Job, JobValidationError, Session

    (tmp_path / "reference.png").write_bytes(b"reference")
    path = tmp_path / "job.json"
    path.write_text(
        json.dumps(
            {
                "app_id": "gemini-nano-banana-2.1",
                "parameters": {"prompt": "A robot", "images": ["reference.png"]},
            }
        )
    )
    payload = {
        "app_id": "gemini-nano-banana-2.1",
        "parameters": {"prompt": "A robot", "images": ["reference.png"]},
    }
    requests = []

    def respond(request):
        requests.append(json.loads(request.content))
        return httpx.Response(200, json=image_response())

    async def exercise():
        async with Session(
            "gemini",
            config=GeminiConfig(api_key="synthetic-key"),
            transport=httpx.MockTransport(respond),
        ) as session:
            for job in (Job.from_json(path), Job.from_mapping(payload, base_dir=tmp_path)):
                await session.run(job)
            for parameters in ({"prompt": "", "images": ["missing.png"]}, {"unexpected": True}):
                payload["parameters"] = parameters

                with path.open("w") as file:
                    json.dump(payload, file, indent=2)
                errors = []
                for job in (Job.from_json(path), Job.from_mapping(payload, base_dir=tmp_path)):
                    with pytest.raises(JobValidationError) as caught:
                        session.validate(job)
                    errors.append(caught.value.issues)
                assert errors[0] == errors[1]

    asyncio.run(exercise())
    assert requests[0] == requests[1]
    assert requests[0]["input"][0]["content"][1]["data"] == base64.b64encode(b"reference").decode()


@pytest.mark.req("SP-GEVANNI-38")
@pytest.mark.req("SP-GEVANNI-39")
def test_job_schema_errors_are_typed_and_cli_jobs_split_into_generation_and_output(
    tmp_path, write_job
):
    """CLI jobs yield separate generation and output values with the same schema validation."""
    from gevanni.core import JobValidationError
    from gevanni.server import Job, Output

    path = write_job()
    job = Job.from_json(path)
    output = Output.from_json(path)
    assert job.app_id == "gemini-nano-banana-2.1"
    assert job.parameters == {"prompt": "A friendly robot"}
    assert not hasattr(job, "output_dir")
    assert output.output_dir == tmp_path / "output"
    assert (output.slug, output.version) == ("robot", 1)
    with pytest.raises(JobValidationError) as direct:
        Job(app_id="", parameters={})
    assert direct.value.issues[0].location == ("app_id",)
    for payload in (
        {"app_id": "model", "parameters": []},
        {"app_id": "model", "parameters": {}, "output_dir": "out", "slug": "../escape"},
        {"app_id": "model", "parameters": {}, "unknown": True},
    ):
        with path.open("w") as file:
            json.dump(payload, file, indent=2)
        with pytest.raises(JobValidationError) as mapping:
            Job.from_mapping(payload, base_dir=tmp_path)
        with pytest.raises(JobValidationError) as json_error:
            Job.from_json(path)
        assert mapping.value.issues == json_error.value.issues


@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.parametrize("accepted", [False, True])
def test_http_failures_expose_structured_safe_details(accepted):
    """HTTP errors retain structured details and the last accepted state after polling."""
    from gevanni.core import AcceptedInteractionError, APIError, GeminiConfig, Job, Session

    key = "synthetic-private-key"
    requests = []

    def respond(request):
        requests.append(request)
        if accepted and request.method == "POST":
            return httpx.Response(200, json={"id": "accepted-id", "status": "in_progress"})
        return httpx.Response(
            401, json={"error": {"code": f"BAD_{key}", "message": f"Invalid {key}"}}
        )

    async def exercise():
        async with Session(
            "gemini",
            config=GeminiConfig(api_key=key),
            transport=httpx.MockTransport(respond),
            poll_interval=0,
        ) as session:
            with pytest.raises(AcceptedInteractionError if accepted else APIError) as caught:
                await session.run(
                    Job(app_id="gemini-omni-1.2-flash", parameters={"prompt": "Move"})
                )
        error = caught.value
        if accepted:
            assert (error.request_id, error.status) == ("accepted-id", "in_progress")
            assert error.result.artifacts == ()
            assert key not in str(error)
            error = error.cause
        assert isinstance(error, APIError)
        assert (error.status_code, error.code, error.message) == (
            401,
            "BAD_[REDACTED]",
            "Invalid [REDACTED]",
        )
        assert key not in str(error)

    asyncio.run(exercise())
    assert sum(request.method == "POST" for request in requests) == 1


@pytest.mark.req("SP-GEVANNI-39")
def test_null_id_storage_failure_and_refresh_failure_are_safe(tmp_path):
    """Processing failures retain nullable IDs and state while hiding all known tokens."""
    from gevanni.core import AcceptedInteractionError, GevanniError, VertexAIConfig
    from gevanni.server import Job, Output, Session

    credentials = LocalCredentials(expired=True)
    credentials.fail_refresh = True

    def respond(request):
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "inlineData": {
                                        "mimeType": "image/png",
                                        "data": base64.b64encode(b"PNG").decode(),
                                    }
                                }
                            ]
                        }
                    }
                ]
            },
        )

    async def exercise():
        async with Session(
            "vertex-ai",
            config=VertexAIConfig(project="project", credentials=credentials),
            transport=httpx.MockTransport(respond),
        ) as session:
            with pytest.raises(GevanniError) as caught:
                await session.cancel("id")
            assert "synthetic-initial-token" not in str(caught.value)
            assert "synthetic-refreshed-token" not in str(caught.value)
            assert "[REDACTED]" in str(caught.value)
        credentials.fail_refresh = False
        credentials.expiry = datetime.now(UTC).replace(tzinfo=None) + timedelta(hours=1)
        blocked = tmp_path / "output"
        blocked.write_bytes(b"blocked")
        async with Session(
            "vertex-ai",
            config=VertexAIConfig(project="project", credentials=credentials),
            transport=httpx.MockTransport(respond),
        ) as session:
            with pytest.raises(AcceptedInteractionError) as caught:
                await session.run(
                    Job(app_id="gemini-nano-banana-2.1", parameters={"prompt": "A robot"}),
                    output=Output(output_dir=blocked, slug="robot"),
                )
            assert (caught.value.request_id, caught.value.status) == (None, "completed")
            assert caught.value.result.artifacts == ()
            assert caught.value.cause is not None

    asyncio.run(exercise())
    assert (tmp_path / "output").read_bytes() == b"blocked"


@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.parametrize("status", ["failed", "cancelled", "incomplete"])
def test_provider_terminal_states_are_results(status):
    """Provider terminal failures remain result states rather than processing exceptions."""
    from gevanni.core import GeminiConfig, Job, Session

    async def exercise():
        transport = httpx.MockTransport(
            lambda request: httpx.Response(200, json=image_response(status=status))
        )
        async with Session(
            "gemini", config=GeminiConfig(api_key="synthetic-key"), transport=transport
        ) as session:
            result = await session.run(
                Job(app_id="gemini-nano-banana-2.1", parameters={"prompt": "A robot"})
            )
            assert (result.status, result.request_id, result.artifacts) == (
                status,
                "image-001",
                (),
            )

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-35")
def test_session_closes_transport_after_await_and_after_failure():
    """The public session works within an existing loop and releases its transport on exit."""
    from gevanni.core import APIError, GeminiConfig, Session

    class Transport(httpx.MockTransport):
        closed = False

        async def aclose(self):
            self.closed = True
            await super().aclose()

    async def exercise():
        transport = Transport(lambda request: httpx.Response(401))
        with pytest.raises(APIError):
            async with Session(
                "gemini", config=GeminiConfig(api_key="synthetic-key"), transport=transport
            ) as session:
                await session.cancel("id")
        assert transport.closed

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-34")
@pytest.mark.req("SP-GEVANNI-35")
def test_import_in_fresh_process_does_not_load_cli_authenticate_or_connect():
    """Importing the library neither imports the CLI nor starts authentication or networking."""
    script = """
import sys
def deny(event, args):
    if event.startswith("socket.") or event == "subprocess.Popen":
        raise AssertionError("Unexpected external work during import: " + event)
sys.addaudithook(deny)
import google.auth
def no_auth(*args, **kwargs):
    raise AssertionError("Unexpected ADC during import")
google.auth.default = no_auth
assert "typer" not in sys.modules
import gevanni.core as gevanni
assert "typer" not in sys.modules
assert "gevanni.cli" not in sys.modules
assert gevanni.Session
"""
    result = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr
