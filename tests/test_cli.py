import json
import os
import subprocess
import threading
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
import typer
from gevanni_cli.cli import main
from typer.testing import CliRunner


def cli_app():
    app = typer.Typer(
        add_completion=False,
        context_settings={
            "ignore_unknown_options": True,
            "allow_extra_args": True,
            "help_option_names": [],
        },
    )

    @app.command()
    def forward(context: typer.Context):
        # Only the service thread should read provider credentials during a command.
        cli_thread = threading.get_ident()
        read = os.environ.get

        def get(name, default=None):
            if name in {"GEMINI_API_KEY", "FAL_KEY", "TOPAZ_API_KEY"}:
                assert threading.get_ident() != cli_thread, "CLI read provider credentials"
            return read(name, default)

        with patch.object(os.environ, "get", get):
            raise typer.Exit(main(context.args))

    return app


def json_output(result):
    return json.loads(result.stdout)


@pytest.mark.req("SP-GEVANNI-122")
@pytest.mark.req("SP-GEVANNI-126")
def test_shared_cli_fixture_starts_the_public_command(create_cli, monkeypatch):
    """Integration tests drive the installed gev command through its process entry point."""
    calls = []
    run = subprocess.run

    def track(args, *options, **settings):
        if Path(args[0]).stem == "gev":
            calls.append(args[1:])
        return run(args, *options, **settings)

    monkeypatch.setattr(subprocess, "run", track)
    result = CliRunner().invoke(create_cli(), ["providers"])
    assert result.exit_code == 0, result.output
    assert "gemini" in result.stdout.splitlines()
    assert calls == [["providers"]]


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


@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.req("SP-GEVANNI-23")
@pytest.mark.req("SP-GEVANNI-4")
@pytest.mark.req("SP-GEVANNI-200")
@pytest.mark.parametrize("key", ["test-api-key-value", "a"])
def test_run_uses_environment_endpoint_and_emits_json(
    tmp_path, write_job, raw_response, monkeypatch, create_cli, key
):
    """Run uses configured authentication while retaining IDs and generated file digests."""
    monkeypatch.setenv("GEMINI_API_KEY", key)
    monkeypatch.setenv("GOOGLE_GEMINI_BASE_URL", "https://gateway.test/prefix")
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json=raw_response("image_create"))

    result = CliRunner().invoke(
        create_cli(transport=httpx.MockTransport(respond)),
        ["gemini", "run", "-c", str(write_job()), "--out", str(tmp_path / "reports")],
    )
    assert result.exit_code == 0, result.output
    assert requests[0].url == "https://gateway.test/prefix/v1beta/interactions"
    assert requests[0].headers["x-goog-api-key"] == key
    payload = json_output(result)
    task = payload["tasks"][0]
    assert task["provider_result"]["request_id"] == "image-001"
    assert task["status"] == "completed"
    artifact = task["artifacts"][0]
    assert create_cli.service().client.get(artifact["url"]).content == b"generated image"
    assert artifact["filename"].endswith(".png")
    saved = tmp_path / "reports" / payload["id"] / "job.json"
    downloaded = json.loads(saved.read_text())["tasks"][0]["artifacts"][0]
    assert downloaded["sha256"] == sha256(b"generated image").hexdigest()
    assert (saved.parent / downloaded["filename"]).read_bytes() == b"generated image"
    if key == "test-api-key-value":
        assert key not in result.stdout + result.stderr


@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.parametrize("failure", ["http", "transport", "provider"])
def test_cli_reports_failure_without_copying_the_configured_api_key(
    write_job, raw_response, monkeypatch, failure, create_cli
):
    """CLI diagnostics do not copy the configured key into errors or generation facts."""
    key = "synthetic-secret-that-must-not-appear"
    monkeypatch.setenv("GEMINI_API_KEY", key)
    monkeypatch.setenv("GOOGLE_GEMINI_BASE_URL", "https://gemini.test")

    def respond(request):
        if failure == "transport":
            raise httpx.ReadTimeout("request timed out", request=request)
        if failure == "http":
            return httpx.Response(
                401, json={"error": {"message": "Bad key", "code": "invalid_key"}}
            )
        payload = raw_response("image_create")
        payload["id"] = "request-accepted"
        payload["steps"] = []
        return httpx.Response(200, json=payload)

    result = CliRunner().invoke(
        create_cli(transport=httpx.MockTransport(respond)),
        ["gemini", "run", "-c", str(write_job())],
    )
    assert result.exit_code != 0
    assert result.stderr
    assert key not in result.output + result.stderr
    assert not isinstance(result.exception, httpx.HTTPError)
    if failure == "http":
        assert "Bad key" in result.stderr
        assert "invalid_key" in result.stderr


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
    assert "Task 1: API request failed (HTTP 400)" in result.stderr
    assert "Traceback" not in result.stderr
