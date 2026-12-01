import json
from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner


def json_output(result):
    return json.loads(result.stdout)


@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.req("SP-GEVANNI-23")
@pytest.mark.req("SP-GEVANNI-4")
def test_validate_checks_job_without_credentials_or_api_calls(
    tmp_path, write_job, monkeypatch, create_cli
):
    """CLI validation uses the service without provider credentials or provider requests."""

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    calls = []

    def respond(request):
        calls.append(request)
        return httpx.Response(500)

    path = write_job()
    app = create_cli(transport=httpx.MockTransport(respond))
    result = CliRunner().invoke(app, ["gemini", "validate", "-c", str(path)])
    assert result.exit_code == 0, result.output
    assert "valid" in result.stdout
    assert "gemini-nano-banana-2.1" in result.stdout
    assert calls == []
    assert not (tmp_path / "output").exists()
    path = write_job(parameters={"image_size": "8K"})
    invalid = CliRunner().invoke(app, ["gemini", "validate", "-c", str(path)])
    assert invalid.exit_code != 0
    assert "prompt" in invalid.stderr
    assert "image_size" in invalid.stderr
    assert calls == []


@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.req("SP-GEVANNI-26")
def test_validate_redacts_api_key_in_missing_input_file_diagnostic(
    write_job, monkeypatch, create_cli
):
    """Validation hides a known API key in an input filename before opening a connection."""

    key = "synthetic-review-gemini-key"
    monkeypatch.setenv("GEMINI_API_KEY", key)

    def respond(request):
        raise AssertionError("Validation must not call the API")

    path = write_job(parameters={"prompt": "A robot", "images": [f"missing-{key}.png"]})
    result = CliRunner().invoke(
        create_cli(transport=httpx.MockTransport(respond)),
        ["gemini", "validate", "-c", str(path)],
    )
    assert result.exit_code == 1
    assert "Local input file does not exist" in result.stderr
    assert "missing-[REDACTED].png" in result.stderr
    assert key not in result.stdout + result.stderr


@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.req("SP-GEVANNI-6")
def test_validate_redacts_known_api_key_in_success_output(write_job, monkeypatch, create_cli):
    """Validation also hides a known API key when a successful confirmation contains it."""

    key = "gemini-nano-banana-2.1"
    monkeypatch.setenv("GEMINI_API_KEY", key)

    def respond(request):
        raise AssertionError("Validation must not call the API")

    result = CliRunner().invoke(
        create_cli(transport=httpx.MockTransport(respond)),
        ["gemini", "validate", "-c", str(write_job())],
    )
    assert result.exit_code == 0, result.output
    assert "valid: [REDACTED]" in result.stdout
    assert key not in result.stdout + result.stderr


@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.parametrize("command", ["run", "fetch", "cancel"])
def test_missing_service_api_key_fails_without_provider_access(
    write_job, monkeypatch, command, create_cli
):
    """The service reports absent provider credentials without sending a provider request."""

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    calls = []

    def respond(request):
        calls.append(request)
        return httpx.Response(500)

    app = create_cli(transport=httpx.MockTransport(respond))
    path = write_job()
    args = ["gemini", command, "-c", str(path)]
    if command != "run":
        args = ["gemini", command, "--job-id", create_cli.recover("gemini", path, "image-001")]
    result = CliRunner().invoke(app, args)
    assert result.exit_code != 0
    assert "GEMINI_API_KEY" in result.stderr
    assert calls == []


@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.req("SP-GEVANNI-23")
@pytest.mark.req("SP-GEVANNI-4")
def test_run_uses_environment_endpoint_and_emits_json(
    tmp_path,
    write_job,
    raw_response,
    monkeypatch,
    create_cli,
):
    """Run reads the API key and endpoint and returns saved file paths as JSON."""

    monkeypatch.setenv("GEMINI_API_KEY", "test-api-key-value")
    monkeypatch.setenv("GOOGLE_GEMINI_BASE_URL", "https://gateway.test/prefix")
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json=raw_response("image_create"))

    result = CliRunner().invoke(
        create_cli(transport=httpx.MockTransport(respond)),
        [
            "gemini",
            "run",
            "-c",
            str(write_job()),
        ],
    )
    assert result.exit_code == 0, result.output
    assert requests[0].url == "https://gateway.test/prefix/v1beta/interactions"
    assert requests[0].headers["x-goog-api-key"] == "test-api-key-value"
    payload = json_output(result)
    assert payload["request_id"] == "image-001"
    assert payload["status"] == "completed"
    path = Path(payload["takes"][0]["batches"][0]["file_path"]).resolve()
    assert path.read_bytes() == b"generated image"
    assert path == tmp_path / "output/v1-1/robot_v1-1-1.png"
    assert '\n  "takes": [' in result.stdout
    assert "test-api-key-value" not in result.output
    assert "test-api-key-value" not in result.stderr


@pytest.mark.req("SP-GEVANNI-3")
@pytest.mark.req("SP-GEVANNI-5")
@pytest.mark.parametrize("status", ["in_progress", "completed", "failed", "cancelled"])
def test_fetch_retrieves_one_interaction_and_saves_only_completed_output(
    tmp_path,
    write_job,
    raw_response,
    monkeypatch,
    status,
    create_cli,
):
    """Fetch reports pending or terminal states and writes media only after completion."""

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    requests = []
    payload = raw_response("image_create")
    payload["status"] = status

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json=payload)

    result = CliRunner().invoke(
        create_cli(transport=httpx.MockTransport(respond)),
        ["gemini", "fetch", "--job-id", create_cli.recover("gemini", write_job(), "image-001")],
    )
    assert (result.exit_code == 0) == (status in {"in_progress", "completed"})
    assert json_output(result)["status"] == status
    assert len(requests) == 1
    assert requests[0].method == "GET"
    assert requests[0].url.path == "/v1beta/interactions/image-001"
    files = list(tmp_path.rglob("*.png"))
    assert [file.read_bytes() for file in files] == (
        [b"generated image"] if status == "completed" else []
    )


@pytest.mark.req("SP-GEVANNI-3")
def test_cancel_posts_to_interaction_cancel_endpoint(write_job, monkeypatch, create_cli):
    """Cancel reports the API's cancellation status without requesting or saving media."""

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json={"id": "video-001", "status": "cancelled", "steps": []})

    result = CliRunner().invoke(
        create_cli(transport=httpx.MockTransport(respond)),
        ["gemini", "cancel", "--job-id", create_cli.recover("gemini", write_job(), "video-001")],
    )
    assert result.exit_code == 0, result.output
    assert json_output(result) == {
        "id": json_output(result)["id"],
        "request_id": "video-001",
        "status": "cancelled",
    }
    assert len(requests) == 1
    assert requests[0].method == "POST"
    assert requests[0].url.path == "/v1beta/interactions/video-001/cancel"


@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.parametrize("failure", ["http", "transport", "provider"])
def test_errors_never_expose_api_key(write_job, raw_response, monkeypatch, failure, create_cli):
    """API or transport failures cannot disclose the API key through CLI error output."""

    key = "synthetic-secret-that-must-not-appear"
    monkeypatch.setenv("GEMINI_API_KEY", key)
    monkeypatch.setenv("GOOGLE_GEMINI_BASE_URL", "https://gemini.test")

    def respond(request):
        if failure == "transport":
            raise httpx.ReadTimeout(f"request failed with {key}", request=request)
        if failure == "http":
            return httpx.Response(
                401,
                json={"error": {"message": f"Bad key {key}", "code": f"invalid_key_{key}"}},
            )
        payload = raw_response("image_create")
        payload["id"] = f"request-{key}"
        payload["steps"] = []
        return httpx.Response(200, json=payload)

    result = CliRunner().invoke(
        create_cli(transport=httpx.MockTransport(respond)),
        [
            "gemini",
            "run",
            "-c",
            str(write_job()),
        ],
    )
    assert result.exit_code != 0
    assert result.stderr
    assert key not in result.output + result.stderr
    assert not isinstance(result.exception, httpx.HTTPError)
    if failure == "http":
        assert "Bad key [REDACTED]" in result.stderr
        assert "invalid_key_[REDACTED]" in result.stderr


@pytest.mark.req("SP-GEVANNI-24")
@pytest.mark.parametrize("code", ["invalid_request", 400])
def test_http_error_reports_api_message_and_code(write_job, monkeypatch, code, create_cli):
    """Rejected API requests report their HTTP status, API code and message in stderr."""

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    message = "Image delivery mode is not supported."
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(400, json={"error": {"message": message, "code": code}})

    result = CliRunner().invoke(
        create_cli(transport=httpx.MockTransport(respond)),
        ["gemini", "run", "-c", str(write_job())],
    )
    assert result.exit_code == 1
    assert json_output(result)["id"]
    assert "HTTP 400" in result.stderr
    assert str(code) in result.stderr.split("HTTP 400", 1)[1]
    assert message in result.stderr
    assert len(requests) == 1


@pytest.mark.req("SP-GEVANNI-24")
@pytest.mark.parametrize(
    "body",
    [
        b"upstream unavailable",
        b'{"message": "unrelated field"}',
        b"null",
        b"[]",
        b'{"error": "unstructured error"}',
        b'{"error": {}}',
    ],
)
def test_http_error_without_structured_details_reports_only_status(
    write_job, monkeypatch, body, create_cli
):
    """API failures without structured error details retain the HTTP status diagnostic."""

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")

    def respond(request):
        return httpx.Response(400, content=body)

    result = CliRunner().invoke(
        create_cli(transport=httpx.MockTransport(respond)),
        ["gemini", "run", "-c", str(write_job())],
    )
    assert result.exit_code == 1
    assert json_output(result)["id"]
    assert "API request failed (HTTP 400)" in result.stderr
    assert "Generation 1: API request failed (HTTP 400)" in result.stderr
    assert "Traceback" not in result.stderr


@pytest.mark.req("SP-GEVANNI-25")
@pytest.mark.req("SP-GEVANNI-26")
def test_added_provider_uses_common_validation_runner_and_storage(
    tmp_path,
    write_job,
    raw_response,
    monkeypatch,
    create_cli,
):
    """A new provider with different parameters runs beside Gemini through the common commands."""
    from gevanni.core.models import Model
    from gevanni.core.providers import default_registry
    from gevanni.core.providers.base import Interaction, Provider
    from gevanni.server.media import Media

    class Stamp(Model):
        app_id = "stamp-v1"
        caption_count: int

    class StampProvider(Provider):
        name = "stamp"
        models = {Stamp.app_id: Stamp}

        @classmethod
        def connection(cls):
            return "https://stamp.test/", {"X-Stamp-Key": "stamp-key"}

        async def create(self, job, parameters):
            response = await self.client.request("POST", "stamp", json=parameters.model_dump())
            data = response.json()
            return Interaction(
                data["task"], "completed", (Media(mime_type="image/png", url=data["asset_url"]),)
            )

        async def fetch(self, request_id):
            raise AssertionError("The stamp request finishes synchronously")

        async def cancel(self, request_id):
            raise AssertionError("Cancellation is not used in this test")

    registry = default_registry()
    registry.register(StampProvider)
    requests = []
    monkeypatch.setenv("GEMINI_API_KEY", "gemini-key")
    monkeypatch.delenv("GOOGLE_GEMINI_BASE_URL", raising=False)

    def respond(request):
        requests.append(request)
        if request.url.host == "stamp.test":
            assert json.loads(request.content) == {
                "caption_count": 2,
            }
            return httpx.Response(
                200,
                json={
                    "task": "stamp-001",
                    "asset_url": "https://cdn.test/stamp.png",
                },
            )
        if request.url.host == "cdn.test":
            assert "X-Stamp-Key" not in request.headers
            return httpx.Response(200, content=b"stamp image")
        return httpx.Response(200, json=raw_response("image_create"))

    app = create_cli(registry=registry, transport=httpx.MockTransport(respond))
    runner = CliRunner()
    gemini_path = write_job()
    gemini_result = runner.invoke(app, ["gemini", "run", "-c", str(gemini_path)])
    assert gemini_result.exit_code == 0, gemini_result.output
    stamp_path = write_job("stamp-v1", {"caption_count": 2}, slug="stamp", version=2)
    stamp_result = runner.invoke(app, ["stamp", "run", "-c", str(stamp_path)])
    assert stamp_result.exit_code == 0, stamp_result.output
    gemini_file = Path(json_output(gemini_result)["takes"][0]["batches"][0]["file_path"]).resolve()
    stamp_payload = json_output(stamp_result)
    stamp_file = Path(stamp_payload["takes"][0]["batches"][0]["file_path"]).resolve()
    assert gemini_file.read_bytes() == b"generated image"
    assert stamp_file.read_bytes() == b"stamp image"
    assert stamp_file == tmp_path / "output/v2-2/stamp_v2-2-1.png"
    assert stamp_payload["request_id"] == "stamp-001"
    assert stamp_payload["status"] == "completed"
    assert [request.method for request in requests] == ["POST", "POST", "GET"]
    invalid_path = write_job("stamp-v1", {"prompt": "wrong provider parameters"})
    invalid = runner.invoke(app, ["stamp", "run", "-c", str(invalid_path)])
    assert invalid.exit_code != 0
    assert "caption_count" in invalid.stderr
    assert len(requests) == 3
