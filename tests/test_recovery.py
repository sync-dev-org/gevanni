import asyncio
import json
from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner


@pytest.mark.req("SP-GEVANNI-3")
@pytest.mark.req("SP-GEVANNI-5")
@pytest.mark.req("SP-GEVANNI-24")
@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.parametrize("failure", ["unauthorized", "server", "connection", "api_error"])
def test_run_returns_accepted_id_when_polling_fails(write_job, monkeypatch, failure, create_cli):
    """A failed poll returns the accepted ID in stdout so the caller can fetch or cancel it."""

    key = "synthetic-key-must-remain-hidden"
    monkeypatch.setenv("GEMINI_API_KEY", key)
    requests = []

    def respond(request):
        requests.append(request)
        if request.method == "POST":
            return httpx.Response(
                200,
                json={
                    "id": "known-background-id",
                    "status": "in_progress",
                    "steps": [],
                },
            )
        if failure == "connection":
            raise httpx.ConnectError(f"connection failed with {key}", request=request)
        if failure == "api_error":
            return httpx.Response(
                401,
                json={"error": {"message": f"Bad key {key}", "code": "invalid_key"}},
            )
        return httpx.Response(401 if failure == "unauthorized" else 503, text=key)

    result = CliRunner().invoke(
        create_cli(transport=httpx.MockTransport(respond)),
        ["gemini", "run", "-c", str(write_job("gemini-omni-1.2-flash"))],
    )
    assert result.exit_code == 1
    assert json.loads(result.stdout) == {
        "id": json.loads(result.stdout)["id"],
        "request_id": "known-background-id",
        "takes": [],
        "status": "in_progress",
    }
    assert sum(request.method == "POST" for request in requests) == 1
    gets = [request for request in requests if request.method == "GET"]
    assert len(gets) == (1 if failure in {"unauthorized", "api_error"} else 3)
    assert all(request.url.path == "/v1beta/interactions/known-background-id" for request in gets)
    assert result.stderr
    assert key not in result.stdout + result.stderr
    if failure == "api_error":
        assert "Bad key [REDACTED]" in result.stderr
        assert "invalid_key" in result.stderr


@pytest.mark.req("SP-GEVANNI-3")
@pytest.mark.req("SP-GEVANNI-5")
def test_run_returns_accepted_id_when_polling_times_out(write_job, monkeypatch, create_cli):
    """A polling timeout returns the same recovery JSON as other polling failures."""

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    real_timeout = asyncio.timeout
    monkeypatch.setattr(asyncio, "timeout", lambda seconds: real_timeout(0))
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "id": "known-background-id",
                "status": "in_progress",
                "steps": [],
            },
        )

    result = CliRunner().invoke(
        create_cli(transport=httpx.MockTransport(respond)),
        ["gemini", "run", "-c", str(write_job("gemini-omni-1.2-flash"))],
    )
    assert result.exit_code == 1
    assert json.loads(result.stdout) == {
        "id": json.loads(result.stdout)["id"],
        "request_id": "known-background-id",
        "takes": [],
        "status": "in_progress",
    }
    assert "Timed out" in result.stderr
    assert [request.method for request in requests] == ["POST"]


@pytest.mark.req("SP-GEVANNI-3")
@pytest.mark.req("SP-GEVANNI-5")
def test_run_returns_accepted_id_when_output_cannot_be_saved(
    tmp_path,
    write_job,
    raw_response,
    monkeypatch,
    create_cli,
):
    """A local saving failure returns the completed interaction ID without resubmitting it."""

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    path = write_job()
    requests = []

    def respond(request):
        requests.append(request)
        (tmp_path / "output/v1-1").rmdir()
        (tmp_path / "output/v1-1").write_bytes(b"a file blocks the take directory")
        return httpx.Response(200, json=raw_response("image_create"))

    result = CliRunner().invoke(
        create_cli(transport=httpx.MockTransport(respond)),
        ["gemini", "run", "-c", str(path)],
    )
    assert result.exit_code == 1
    assert json.loads(result.stdout) == {
        "id": json.loads(result.stdout)["id"],
        "request_id": "image-001",
        "takes": [],
        "status": "completed",
    }
    assert [request.method for request in requests] == ["POST"]
    assert (tmp_path / "output/v1-1").read_bytes() == b"a file blocks the take directory"


@pytest.mark.req("SP-GEVANNI-3")
@pytest.mark.req("SP-GEVANNI-5")
def test_fetch_saves_completed_output_after_reference_is_removed(
    tmp_path,
    write_job,
    raw_response,
    monkeypatch,
    create_cli,
):
    """Fetch uses the registered model and output fields after generation inputs are removed."""

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    reference = tmp_path / "reference.png"
    reference.write_bytes(b"reference image")
    path = write_job(
        "gemini-omni-1.2-flash",
        {
            "prompt": "A camera move",
            "images": ["reference.png"],
            "duration": "6s",
        },
    )
    reference.unlink()
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json=raw_response("video_get"))

    app = create_cli(transport=httpx.MockTransport(respond))
    result = CliRunner().invoke(
        app,
        ["gemini", "fetch", "--job-id", create_cli.recover("gemini", path, "video-001")],
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["status"] == "completed"
    assert payload["request_id"] == "video-001"
    output = Path(payload["takes"][0]["batches"][0]["file_path"]).resolve()
    assert output == tmp_path / "output/v1-1/robot_v1-1-1.mp4"
    assert output.read_bytes() == b"generated video"
    assert [request.method for request in requests] == ["GET"]
    assert requests[0].url.path == "/v1beta/interactions/video-001"

    path = write_job("unregistered-model", {})
    retained = CliRunner().invoke(app, ["gemini", "fetch", "--job-id", payload["id"]])
    assert retained.exit_code == 0, retained.output
    assert json.loads(retained.stdout)["id"] == payload["id"]
    assert len(requests) == 1


@pytest.mark.req("SP-GEVANNI-3")
@pytest.mark.req("SP-GEVANNI-5")
def test_fetch_requires_only_model_and_output_fields(
    tmp_path, raw_response, monkeypatch, create_cli
):
    """Fetch can save an existing interaction without any generation parameters in the job."""

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    path = tmp_path / "job.json"
    path.write_text(
        json.dumps(
            {
                "app_id": "gemini-nano-banana-2.1",
                "output_dir": "output",
                "slug": "robot",
                "version": 2,
            }
        )
    )
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json=raw_response("image_create"))

    result = CliRunner().invoke(
        create_cli(transport=httpx.MockTransport(respond)),
        ["gemini", "fetch", "--job-id", create_cli.recover("gemini", path, "image-001")],
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    output = Path(payload["takes"][0]["batches"][0]["file_path"]).resolve()
    assert output == tmp_path / "output/v2-1/robot_v2-1-1.png"
    assert output.read_bytes() == b"generated image"
    assert [request.method for request in requests] == ["GET"]


@pytest.mark.req("SP-GEVANNI-3")
@pytest.mark.req("SP-GEVANNI-5")
@pytest.mark.parametrize("config", ["missing_reference", "missing_job", "no_config"])
def test_cancel_uses_only_id_after_input_or_job_is_removed(
    tmp_path,
    write_job,
    monkeypatch,
    config,
    create_cli,
):
    """Cancel reaches the API with only the interaction ID even if local inputs are gone."""

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    reference = tmp_path / "reference.png"
    reference.write_bytes(b"reference image")
    path = write_job(
        "gemini-omni-1.2-flash",
        {
            "prompt": "A camera move",
            "images": ["reference.png"],
        },
    )
    reference.unlink()
    retained = json.loads(path.read_text())
    if config == "missing_job":
        path.unlink()
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json={"id": "video-001", "status": "cancelled", "steps": []})

    app = create_cli(transport=httpx.MockTransport(respond))
    identifier = create_cli.recover("gemini", retained, "video-001")
    args = ["gemini", "cancel", "--job-id", identifier]
    result = CliRunner().invoke(app, args)
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout) == {
        "id": json.loads(result.stdout)["id"],
        "request_id": "video-001",
        "status": "cancelled",
    }
    assert [request.method for request in requests] == ["POST"]
    assert requests[0].url.path == "/v1beta/interactions/video-001/cancel"
    assert not (tmp_path / "output").exists()
