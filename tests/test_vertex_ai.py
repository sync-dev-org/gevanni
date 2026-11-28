import base64
import json
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

import google.auth
import httpx
import pytest
from google.auth.credentials import Credentials
from google.auth.exceptions import DefaultCredentialsError, RefreshError
from ruamel.yaml import YAML
from typer.testing import CliRunner


@pytest.fixture
def adc(monkeypatch):
    class TestCredentials(Credentials):
        def __init__(self):
            super().__init__()
            self.token = "synthetic-adc-initial-token"
            self.expiry = datetime.now(UTC).replace(tzinfo=None) + timedelta(hours=1)
            self.refresh_threads = []
            self.refresh_error = None

        def refresh(self, request):
            self.refresh_threads.append(threading.get_ident())
            previous = self.token
            self.token = "synthetic-adc-refreshed-token"
            if self.refresh_error:
                raise RefreshError(f"Refresh failed: {previous}, {self.token}")
            self.expiry = datetime.now(UTC).replace(tzinfo=None) + timedelta(hours=1)

    credentials = TestCredentials()
    calls = []

    def default(**kwargs):
        calls.append((threading.get_ident(), kwargs))
        return credentials, "adc-project-is-not-the-configured-project"

    monkeypatch.setattr(google.auth, "default", default)
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "test-project")
    monkeypatch.delenv("GOOGLE_CLOUD_LOCATION", raising=False)
    monkeypatch.delenv("GOOGLE_VERTEX_BASE_URL", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-gemini-key")
    monkeypatch.delenv("GOOGLE_GEMINI_BASE_URL", raising=False)
    return credentials, calls


@pytest.mark.req("SP-GEVANNI-3")
@pytest.mark.req("SP-GEVANNI-4")
@pytest.mark.req("SP-GEVANNI-5")
@pytest.mark.req("SP-GEVANNI-25")
@pytest.mark.req("SP-GEVANNI-26")
def test_same_video_job_sends_user_input_steps_and_saves_media_for_both_backends(
    tmp_path, write_job, raw_response, adc
):
    """Gemini and Vertex submit the same video input steps and poll with their own credentials."""
    from gevanni.cli import create_app

    (tmp_path / "reference.png").write_bytes(b"reference image")
    (tmp_path / "reference.mp4").write_bytes(b"reference video")
    path = write_job(
        "gemini-omni-1.2-flash",
        {
            "prompt": "A camera move",
            "images": ["reference.png"],
            "videos": ["reference.mp4"],
            "aspect_ratio": "16:9",
            "seed": 42,
            "duration": "6s",
            "resolution": "720p",
        },
    )
    original = path.read_bytes()
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(
            200, json=raw_response("video_create" if request.method == "POST" else "video_get")
        )

    app = create_app(transport=httpx.MockTransport(respond))
    for provider in ("gemini", "vertex-ai"):
        result = CliRunner().invoke(app, [provider, "run", "-c", str(path)])
        assert result.exit_code == 0, result.output
        payload = YAML(typ="safe").load(result.stdout)
        output = Path(payload["takes"][0]["batches"][0]["file_path"])
        assert output.read_bytes() == b"generated video"
        assert payload["status"] == "completed"
        assert payload["request_id"] == payload["takes"][0]["request_id"] == "video-001"
    assert [request.method for request in requests] == ["POST", "GET", "POST", "GET"]
    gemini, gemini_poll, vertex, vertex_poll = requests
    assert json.loads(gemini.content) == json.loads(vertex.content)
    assert json.loads(vertex.content) == {
        "model": "gemini-omni-1.2-flash",
        "input": [
            {
                "type": "user_input",
                "content": [
                    {"type": "text", "text": "A camera move"},
                    {
                        "type": "image",
                        "mime_type": "image/png",
                        "data": base64.b64encode(b"reference image").decode(),
                    },
                    {
                        "type": "video",
                        "mime_type": "video/mp4",
                        "data": base64.b64encode(b"reference video").decode(),
                    },
                ],
            }
        ],
        "response_format": {
            "type": "video",
            "aspect_ratio": "16:9",
            "duration": "6s",
            "resolution": "720p",
        },
        "generation_config": {"seed": 42},
        "background": True,
        "store": True,
    }
    assert gemini.url == "https://generativelanguage.googleapis.com/v1beta/interactions"
    assert vertex.url == (
        "https://aiplatform.googleapis.com/v1/projects/test-project/locations/global/interactions"
    )
    assert gemini.headers["x-goog-api-key"] == "synthetic-gemini-key"
    assert "authorization" not in gemini.headers
    assert vertex.headers["authorization"] == "Bearer synthetic-adc-initial-token"
    assert "x-goog-api-key" not in vertex.headers
    for create, poll in ((gemini, gemini_poll), (vertex, vertex_poll)):
        assert str(poll.url) == f"{create.url}/video-001"
    assert path.read_bytes() == original


@pytest.fixture
def generate_content_response():
    return {
        "responseId": "response-id-is-not-an-interaction-id",
        "candidates": [
            {
                "content": {
                    "parts": [
                        {"text": "Generated images"},
                        {
                            "inlineData": {
                                "mimeType": "image/png",
                                "data": base64.b64encode(b"first image").decode(),
                            }
                        },
                        {
                            "inlineData": {
                                "mimeType": "image/jpeg",
                                "data": base64.b64encode(b"second image").decode(),
                            }
                        },
                    ]
                }
            },
            {
                "content": {
                    "parts": [
                        {
                            "inlineData": {
                                "mimeType": "image/png",
                                "data": base64.b64encode(b"third image").decode(),
                            }
                        },
                    ]
                }
            },
        ],
    }


@pytest.mark.req("SP-GEVANNI-3")
@pytest.mark.req("SP-GEVANNI-4")
@pytest.mark.req("SP-GEVANNI-5")
@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.req("SP-GEVANNI-25")
def test_vertex_image_sends_all_inputs_and_saves_candidates_without_interaction_id(
    tmp_path, write_job, adc, generate_content_response, monkeypatch
):
    """Vertex sends image and video references to generateContent and saves every inline image."""
    from gevanni.cli import create_app

    monkeypatch.setenv("GOOGLE_VERTEX_BASE_URL", "https://vertex.test/prefix")
    monkeypatch.setenv("GOOGLE_CLOUD_LOCATION", "eu")
    adc[0].expiry = datetime.now(UTC).replace(tzinfo=None) - timedelta(seconds=1)
    (tmp_path / "reference.png").write_bytes(b"reference image")
    (tmp_path / "reference.mp4").write_bytes(b"reference video")
    path = write_job(
        parameters={
            "prompt": "A robot",
            "images": ["reference.png"],
            "videos": ["reference.mp4"],
            "aspect_ratio": "16:9",
            "image_size": "2K",
        }
    )
    original = path.read_bytes()
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json=generate_content_response)

    result = CliRunner().invoke(
        create_app(transport=httpx.MockTransport(respond)),
        ["vertex-ai", "run", "-c", str(path)],
    )
    assert result.exit_code == 0, result.output
    assert len(requests) == 1
    request = requests[0]
    assert request.method == "POST"
    assert str(request.url) == (
        "https://vertex.test/prefix/v1/projects/test-project/locations/eu/"
        "publishers/google/models/gemini-nano-banana-2.1:generateContent"
    )
    assert request.headers["authorization"] == "Bearer synthetic-adc-refreshed-token"
    assert "x-goog-api-key" not in request.headers
    assert json.loads(request.content) == {
        "contents": [
            {
                "role": "user",
                "parts": [
                    {"text": "A robot"},
                    {
                        "inlineData": {
                            "mimeType": "image/png",
                            "data": base64.b64encode(b"reference image").decode(),
                        }
                    },
                    {
                        "inlineData": {
                            "mimeType": "video/mp4",
                            "data": base64.b64encode(b"reference video").decode(),
                        }
                    },
                ],
            }
        ],
        "generationConfig": {
            "responseModalities": ["IMAGE"],
            "imageConfig": {"aspectRatio": "16:9", "imageSize": "2K"},
        },
    }
    payload = YAML(typ="safe").load(result.stdout)
    expected = [
        tmp_path / f"output/v1-1/robot_v1-1-{n}.{ext}"
        for n, ext in enumerate(("png", "jpg", "png"), start=1)
    ]
    assert payload == {
        "request_id": None,
        "status": "completed",
        "takes": [
            {
                "take": 1,
                "request_id": None,
                "batches": [
                    {"batch": n, "file_path": str(path)} for n, path in enumerate(expected, start=1)
                ],
            }
        ],
    }
    assert [path.read_bytes() for path in expected] == [
        b"first image",
        b"second image",
        b"third image",
    ]
    assert sorted(expected[0].parent.iterdir()) == sorted(expected)
    assert path.read_bytes() == original


@pytest.mark.req("SP-GEVANNI-3")
@pytest.mark.req("SP-GEVANNI-4")
@pytest.mark.req("SP-GEVANNI-25")
@pytest.mark.parametrize("operation,seed", [("validate", 42), ("run", 0)])
def test_vertex_image_rejects_seed_before_authentication_or_submission(
    write_job, adc, operation, seed
):
    """Vertex image jobs reject unsupported seeds before ADC loading or API access."""
    from gevanni.cli import create_app

    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(500)

    path = write_job(parameters={"prompt": "A robot", "seed": seed})
    result = CliRunner().invoke(
        create_app(transport=httpx.MockTransport(respond)),
        ["vertex-ai", operation, "-c", str(path)],
    )
    assert result.exit_code == 1
    assert "seed" in result.stderr
    assert "not supported" in result.stderr
    assert requests == []
    assert adc[1] == []


@pytest.mark.req("SP-GEVANNI-5")
@pytest.mark.req("SP-GEVANNI-24")
@pytest.mark.req("SP-GEVANNI-26")
def test_vertex_image_saving_failure_returns_null_id_without_resubmission(
    tmp_path, write_job, adc, generate_content_response
):
    """A synchronous image saving failure reports no recovery ID and does not regenerate."""
    from gevanni.cli import create_app

    path = write_job()
    blocked_output = tmp_path / "output"
    blocked_output.write_bytes(b"file blocks the output directory")
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json=generate_content_response)

    result = CliRunner().invoke(
        create_app(transport=httpx.MockTransport(respond)),
        ["vertex-ai", "run", "-c", str(path)],
    )
    assert result.exit_code == 1
    assert YAML(typ="safe").load(result.stdout) == {
        "request_id": None,
        "takes": [],
        "status": "completed",
    }
    assert result.stderr
    assert [request.method for request in requests] == ["POST"]
    assert blocked_output.read_bytes() == b"file blocks the output directory"


@pytest.mark.req("SP-GEVANNI-3")
@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.parametrize("failure", ["http", "transport"])
def test_vertex_image_submission_failure_hides_tokens_without_retrying(write_job, adc, failure):
    """Vertex does not repeat an image generation POST or expose its ADC token on failure."""
    from gevanni.cli import create_app

    requests = []
    token = adc[0].token

    def respond(request):
        requests.append(request)
        if failure == "transport":
            raise httpx.ReadTimeout(f"Lost response for {token}", request=request)
        return httpx.Response(503, json={"error": {"message": f"Unavailable: {token}"}})

    result = CliRunner().invoke(
        create_app(transport=httpx.MockTransport(respond)),
        ["vertex-ai", "run", "-c", str(write_job())],
    )
    assert result.exit_code == 1
    assert len(requests) == 1
    assert requests[0].method == "POST"
    assert requests[0].url.path.endswith("/gemini-nano-banana-2.1:generateContent")
    assert result.stdout == ""
    assert result.stderr
    assert token not in result.stdout + result.stderr


@pytest.mark.req("SP-GEVANNI-5")
@pytest.mark.req("SP-GEVANNI-26")
@pytest.mark.parametrize("operation", ["fetch", "cancel"])
def test_vertex_video_id_remains_available_for_fetch_and_cancel(
    tmp_path, adc, raw_response, operation
):
    """Vertex fetches saved video interactions without inputs and cancels them with just an ID."""
    from gevanni.cli import create_app

    path = tmp_path / "job.yaml"
    path.write_text("app_id: gemini-omni-1.2-flash\noutput_dir: output\nslug: video\n")
    requests = []

    def respond(request):
        requests.append(request)
        payload = (
            raw_response("video_get")
            if operation == "fetch"
            else {"id": "video-001", "status": "cancelled"}
        )
        return httpx.Response(200, json=payload)

    args = ["vertex-ai", operation, "--request-id", "video-001"]
    if operation == "fetch":
        args += ["-c", str(path)]
    result = CliRunner().invoke(create_app(transport=httpx.MockTransport(respond)), args)
    assert result.exit_code == 0, result.output
    assert len(requests) == 1
    suffix = "" if operation == "fetch" else "/cancel"
    assert requests[0].url.path == (
        f"/v1/projects/test-project/locations/global/interactions/video-001{suffix}"
    )
    assert requests[0].method == ("GET" if operation == "fetch" else "POST")
    assert requests[0].headers["authorization"] == "Bearer synthetic-adc-initial-token"
    payload = YAML(typ="safe").load(result.stdout)
    assert payload["request_id"] == "video-001"
    assert payload["status"] == ("completed" if operation == "fetch" else "cancelled")
    if operation == "fetch":
        assert payload["takes"][0]["request_id"] == "video-001"
        assert (
            Path(payload["takes"][0]["batches"][0]["file_path"]).read_bytes() == b"generated video"
        )
    else:
        assert not (tmp_path / "output").exists()


@pytest.mark.req("SP-GEVANNI-23")
@pytest.mark.req("SP-GEVANNI-4")
def test_validate_checks_vertex_job_without_loading_adc(write_job, adc):
    """Vertex validation checks model parameters and local inputs without reading ADC."""
    from gevanni.cli import create_app

    def respond(request):
        raise AssertionError("Validation must not call the API")

    app = create_app(transport=httpx.MockTransport(respond))
    valid = CliRunner().invoke(app, ["vertex-ai", "validate", "-c", str(write_job())])
    assert valid.exit_code == 0, valid.output
    assert "gemini-nano-banana-2.1" in valid.stdout
    path = write_job(parameters={"prompt": "p", "images": ["missing.png"], "image_size": "8K"})
    invalid = CliRunner().invoke(app, ["vertex-ai", "validate", "-c", str(path)])
    assert invalid.exit_code == 1
    assert "images" in invalid.stderr
    assert "image_size" in invalid.stderr
    assert adc[1] == []


@pytest.mark.req("SP-GEVANNI-3")
@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.parametrize("operation", ["fetch", "cancel"])
def test_vertex_recovery_commands_use_configured_endpoint_and_location(
    tmp_path, raw_response, adc, monkeypatch, operation
):
    """Fetch needs only output fields and cancel only an ID, using the configured Vertex URL."""
    from gevanni.cli import create_app

    monkeypatch.setenv("GOOGLE_CLOUD_LOCATION", "eu")
    monkeypatch.setenv("GOOGLE_VERTEX_BASE_URL", "https://vertex.test/prefix/")
    path = tmp_path / "job.yaml"
    path.write_text("app_id: gemini-nano-banana-2.1\noutput_dir: output\nslug: robot\n")
    requests = []

    def respond(request):
        requests.append(request)
        payload = (
            raw_response("image_create")
            if operation == "fetch"
            else {"id": "image-001", "status": "cancelled"}
        )
        return httpx.Response(200, json=payload)

    args = ["vertex-ai", operation, "--request-id", "id/with?reserved#characters"]
    if operation == "fetch":
        args += ["-c", str(path)]
    result = CliRunner().invoke(create_app(transport=httpx.MockTransport(respond)), args)
    assert result.exit_code == 0, result.output
    suffix = "/cancel" if operation == "cancel" else ""
    assert len(requests) == 1
    assert str(requests[0].url) == (
        "https://vertex.test/prefix/v1/projects/test-project/locations/eu/"
        f"interactions/id%2Fwith%3Freserved%23characters{suffix}"
    )
    assert requests[0].method == ("GET" if operation == "fetch" else "POST")
    assert requests[0].headers["authorization"] == "Bearer synthetic-adc-initial-token"
    if operation == "fetch":
        payload = YAML(typ="safe").load(result.stdout)
        assert (
            Path(payload["takes"][0]["batches"][0]["file_path"]).read_bytes() == b"generated image"
        )
    else:
        assert not (tmp_path / "output").exists()


@pytest.mark.req("SP-GEVANNI-3")
@pytest.mark.req("SP-GEVANNI-6")
def test_run_refreshes_expiring_adc_token_before_next_poll(write_job, raw_response, adc):
    """A long video run refreshes an expiring token off the event loop before its next poll."""
    from gevanni.cli import create_app

    credentials, calls = adc
    requests = []
    main_thread = threading.get_ident()

    def respond(request):
        requests.append(request)
        if len(requests) == 1:
            credentials.expiry = datetime.now(UTC).replace(tzinfo=None) + timedelta(seconds=30)
            return httpx.Response(200, json=raw_response("video_create"))
        return httpx.Response(200, json=raw_response("video_get"))

    result = CliRunner().invoke(
        create_app(transport=httpx.MockTransport(respond)),
        ["vertex-ai", "run", "-c", str(write_job("gemini-omni-1.2-flash"))],
    )
    assert result.exit_code == 0, result.output
    assert [r.headers["authorization"] for r in requests] == [
        "Bearer synthetic-adc-initial-token",
        "Bearer synthetic-adc-refreshed-token",
    ]
    assert len(calls) == 1
    assert calls[0][0] != main_thread
    assert calls[0][1] == {"scopes": ["https://www.googleapis.com/auth/cloud-platform"]}
    assert len(credentials.refresh_threads) == 1
    assert credentials.refresh_threads[0] != main_thread
    payload = YAML(typ="safe").load(result.stdout)
    assert Path(payload["takes"][0]["batches"][0]["file_path"]).read_bytes() == b"generated video"


@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.parametrize("failure", ["http", "transport", "interpretation", "refresh"])
def test_vertex_errors_and_recovery_output_redact_current_and_previous_tokens(
    write_job, raw_response, adc, failure
):
    """Diagnostics and accepted-interaction YAML hide every token used during the command."""
    from gevanni.cli import create_app

    credentials, _ = adc
    initial = credentials.token
    refreshed = "synthetic-adc-refreshed-token"
    requests = []

    def respond(request):
        requests.append(request)
        if len(requests) == 1:
            credentials.expiry = datetime.now(UTC).replace(tzinfo=None) - timedelta(seconds=1)
            credentials.refresh_error = failure == "refresh"
            payload = raw_response("video_create")
            payload["id"] = f"request-{initial}"
            return httpx.Response(200, json=payload)
        if failure == "http":
            return httpx.Response(
                401,
                json={"error": {"code": f"denied-{initial}", "message": f"Invalid {refreshed}"}},
            )
        if failure == "transport":
            raise httpx.ReadTimeout(f"Failed {initial}, {refreshed}", request=request)
        return httpx.Response(200, json={"id": refreshed, "status": "completed", "steps": []})

    result = CliRunner().invoke(
        create_app(transport=httpx.MockTransport(respond)),
        ["vertex-ai", "run", "-c", str(write_job("gemini-omni-1.2-flash"))],
    )
    assert result.exit_code == 1
    assert result.stderr
    assert initial not in result.stdout + result.stderr
    assert refreshed not in result.stdout + result.stderr
    payload = YAML(typ="safe").load(result.stdout)
    assert payload["request_id"] == "request-[REDACTED]"
    assert payload["takes"] == []
    if failure == "http":
        assert "denied-[REDACTED]" in result.stderr
        assert "Invalid [REDACTED]" in result.stderr
    if failure == "refresh":
        assert len(requests) == 1
        assert "Refresh failed" in result.stderr


@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.parametrize("missing", ["project", "adc"])
def test_missing_vertex_configuration_fails_before_api_request(
    write_job, adc, monkeypatch, missing
):
    """Missing project configuration or ADC produces a local diagnostic without API access."""
    from gevanni.cli import create_app

    if missing == "project":
        monkeypatch.delenv("GOOGLE_CLOUD_PROJECT")
    else:

        def absent(**kwargs):
            raise DefaultCredentialsError("Application default credentials are unavailable")

        monkeypatch.setattr(google.auth, "default", absent)

    def respond(request):
        raise AssertionError("Missing authentication must not call the API")

    result = CliRunner().invoke(
        create_app(transport=httpx.MockTransport(respond)),
        ["vertex-ai", "run", "-c", str(write_job())],
    )
    assert result.exit_code == 1
    assert result.stdout == ""
    assert ("GOOGLE_CLOUD_PROJECT" if missing == "project" else "credentials") in result.stderr
