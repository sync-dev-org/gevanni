import asyncio
import json
import os
import queue
import signal
import subprocess
import sys
import threading
import time
from email import policy
from email.parser import BytesParser
from textwrap import dedent

import httpx
import pytest
from test_cli import cli_app
from test_library import image_response
from typer.testing import CliRunner


def wait_for(function):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        value = function()
        if value:
            return value
        time.sleep(0.01)
    raise AssertionError("Service did not reach the expected state")


@pytest.mark.req("SP-GEVANNI-100")
def test_upload_leaves_media_identification_to_service(tmp_path, monkeypatch, host_mime_types):
    """CLI sends original named bytes as generic binary for the service to identify."""
    path = tmp_path / "source.webp"
    path.write_bytes(b"original-image")
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(201, json={"url": "https://cdn.test/source.webp"})

    client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kwargs: client(**(kwargs | {"transport": httpx.MockTransport(respond)})),
    )
    result = CliRunner().invoke(
        cli_app(), ["fal", "upload", str(path), "--server", "http://service.test"]
    )
    assert result.exit_code == 0, result.output
    [request] = requests
    assert request.url.path == "/api/providers/fal/uploads"
    message = BytesParser(policy=policy.default).parsebytes(
        f"Content-Type: {request.headers['content-type']}\r\n\r\n".encode() + request.content
    )
    [part] = list(message.iter_parts())
    assert part.get_param("name", header="content-disposition") == "file"
    assert (part.get_filename(), part.get_content_type(), part.get_payload(decode=True)) == (
        "source.webp",
        "application/octet-stream",
        b"original-image",
    )
    assert result.stdout.strip() == f"{path}\thttps://cdn.test/source.webp"


@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.req("SP-GEVANNI-42")
@pytest.mark.req("SP-GEVANNI-66")
@pytest.mark.req("SP-GEVANNI-188")
def test_run_submits_unmodified_job_to_service_without_reading_provider_credentials(
    cli_service, write_job, raw_response, monkeypatch, tmp_path
):
    """CLI overrides go through the service's records and root without resolving credentials."""
    monkeypatch.setenv("GEMINI_API_KEY", "service-only-synthetic-key")
    monkeypatch.setenv("GEVANNI_SERVER_URL", "http://127.0.0.1:1")
    calls = []

    def respond(request):
        calls.append(request)
        return httpx.Response(200, json=raw_response("image_create"))

    service = cli_service(transport=httpx.MockTransport(respond))
    path = write_job(iterations=1, max_concurrency=8, client_metadata={"private": "caller-context"})
    original_job = path.read_bytes()
    result = CliRunner().invoke(
        cli_app(),
        [
            "gemini",
            "run",
            "-c",
            str(path),
            "--server",
            service.url,
            "--out",
            str(path.parent / "generated"),
            "-n",
            "2",
            "--max-concurrency",
            "1",
        ],
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["id"] in result.stderr
    record = service.client.get(f"/api/jobs/{payload['id']}").json()
    assert record["job"]["iterations"] == 2
    assert record["job"]["max_concurrency"] == 1
    assert record["job"]["parameters"] == json.loads(original_job)["parameters"]
    assert len(payload["tasks"]) == len(record["tasks"]) == len(calls) == 2
    for generation in record["tasks"]:
        artifact = generation["artifacts"][0]
        assert service.client.get(artifact["url"]).content == b"generated image"
    saved = path.parent / "generated" / payload["id"] / "job.json"
    copied = json.loads(saved.read_text())
    expected = json.loads(original_job)
    expected.pop("client_metadata")
    expected.update(iterations=2, max_concurrency=1)
    assert copied["job"] == expected
    assert "caller-context" not in saved.read_text()
    validated = service.client.post("/api/providers/gemini/jobs/validate", json=copied["job"])
    assert validated.status_code == 200
    replay = service.client.post("/api/providers/gemini/jobs", json=copied["job"])
    assert replay.status_code == 202 and replay.json()["id"] != payload["id"]
    assert service.client.get(f"{replay.json()['status_url']}/events").status_code == 200
    assert path.read_bytes() == original_job


@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.parametrize("operation", ["run", "fetch", "cancel"])
def test_unavailable_service_reports_address_and_connection_settings(
    write_job, operation, monkeypatch
):
    """An unavailable service reports its address and how to change the connection."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    address = "http://127.0.0.1:1"
    args = ["gemini", operation, "--server", address]
    if operation == "run":
        args += ["-c", str(write_job())]
    else:
        args += ["--job-id", "acceptance-id"]
    result = CliRunner().invoke(cli_app(), args)
    assert result.exit_code == 1, result.output
    assert address in result.stderr
    assert "GEVANNI_SERVER_URL" in result.stderr
    assert "GEMINI_API_KEY" not in result.stderr


@pytest.mark.req("SP-GEVANNI-111")
@pytest.mark.req("SP-GEVANNI-73")
def test_generation_client_imports_without_server_or_helpers(tmp_path):
    """The REST client CLI loads without application modules or the server extra."""
    script = (
        "\n"
        "import importlib.abc\n"
        "import sys\n"
        "class BlockApplication(importlib.abc.MetaPathFinder):\n"
        "    def find_spec(self, fullname, *args):\n"
        "        if fullname.startswith(('gevanni.server', 'gevanni.h"
        "elper')) or fullname in {\n"
        "            'fastapi', 'starlette', 'uvicorn', 'python_multi"
        "part', 'multipart'\n"
        "        }:\n"
        "            raise AssertionError('Client imported ' + fullna"
        "me)\n"
        "sys.meta_path.insert(0, BlockApplication())\n"
        "from gevanni_cli.cli import main\n"
        "raise SystemExit(main(['gemini', 'run', '--help']))\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, timeout=30
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.req("SP-GEVANNI-70")
@pytest.mark.req("SP-GEVANNI-74")
@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.parametrize("failure", ["outside", "parameter"])
def test_service_validation_errors_reach_cli_without_secret_values(
    cli_service, write_job, monkeypatch, failure
):
    """Root escapes and invalid parameters are rejected by the service with safe field errors."""
    key = "service-only-synthetic-key"
    monkeypatch.setenv("GEMINI_API_KEY", key)
    calls = []
    service = cli_service(transport=httpx.MockTransport(lambda request: calls.append(request)))
    job = (
        {"output_dir": "../outside"}
        if failure == "outside"
        else {"parameters": {"prompt": "Bird", "image_size": key}}
    )
    result = CliRunner().invoke(
        cli_app(), ["gemini", "run", "-c", str(write_job(**job)), "--server", service.url]
    )
    assert result.exit_code == 1
    assert ("output_dir" if failure == "outside" else "image_size") in result.stderr
    assert "422" in result.stderr
    assert key not in result.output + result.stderr
    assert calls == []


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-100")
def test_cli_shows_each_rule_failure_on_a_line_named_by_its_field(cli_service, write_job):
    """A rule failure from the service is shown once per field it concerns, field name first.

    No line shows an empty ": :" location.
    """
    calls = []
    service = cli_service(transport=httpx.MockTransport(lambda request: calls.append(request)))
    path = write_job(
        app_id="minimax/h3-max/reference-to-video",
        parameters={
            "prompt": "Use Audio 1 as the voice.",
            "prompt_expansion_mode": "balanced",
            "target_audio_url": "https://example.com/target.wav",
            "reference_audio_urls": ["https://example.com/reference.wav"],
        },
    )
    result = CliRunner().invoke(
        cli_app(), ["fal", "validate", "-c", str(path)], env={"GEVANNI_SERVER_URL": service.url}
    )
    assert result.exit_code == 1, result.output
    assert "422" in result.stderr
    assert ": :" not in result.stderr
    lines = result.stderr.removeprefix("Service request failed (HTTP 422): ").splitlines()
    assert [line.split(": ", 1)[0] for line in lines] == [
        "target_audio_url",
        "reference_audio_urls",
    ]
    assert calls == []


@pytest.mark.req("SP-GEVANNI-187")
@pytest.mark.parametrize(
    ("inputs", "name"),
    [
        ({"image_urls": ["https://example.com/a.png", "missing.png"]}, "image_urls[1]"),
        ({"elements": [{"frontal_image_url": "missing.png"}]}, "elements[0].frontal_image_url"),
    ],
)
def test_cli_names_nested_missing_local_inputs(cli_service, write_job, inputs, name):
    """A missing local input inside a list reports its name, index and file path."""
    calls = []
    service = cli_service(transport=httpx.MockTransport(lambda request: calls.append(request)))
    path = write_job(
        app_id="kling/v4/flash/reference-to-video",
        parameters={"prompt": "A dancer turns.", **inputs},
    )
    result = CliRunner().invoke(
        cli_app(), ["fal", "validate", "-c", str(path)], env={"GEVANNI_SERVER_URL": service.url}
    )
    assert result.exit_code == 1, result.output
    assert f"parameters.{name}:" in result.stderr
    assert "missing.png" in result.stderr
    assert calls == []


@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.req("SP-GEVANNI-68")
@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.parametrize(
    "interrupt_at", ["acceptance", "status_response", "pool_acquire", "pool_release"]
)
def test_interrupt_stops_cli_wait_without_cancelling_service_job(
    cli_service, write_job, raw_response, monkeypatch, interrupt_at
):
    """Ctrl-C during status retrieval returns the job ID while the service keeps running."""
    monkeypatch.setenv("GEMINI_API_KEY", "service-only-key")
    release = threading.Event()

    async def respond(request):
        payload = raw_response("image_create")
        if request.method == "POST":
            payload["status"] = "in_progress"
            payload["steps"] = []
        else:
            while not release.is_set():
                await asyncio.sleep(0.01)
        return httpx.Response(200, json=payload)

    service = cli_service(transport=httpx.MockTransport(respond))
    status_entered = threading.Event()
    status_release = threading.Event()
    if interrupt_at == "status_response":
        original_app = service.app.middleware_stack

        async def pause_status_response(scope, receive, send):
            async def paused_send(message):
                if (
                    scope.get("method") == "GET"
                    and scope["path"].startswith("/api/jobs/")
                    and message["type"] == "http.response.start"
                ):
                    status_entered.set()
                    while not status_release.is_set():
                        await asyncio.sleep(0.01)
                await send(message)

            await original_app(scope, receive, paused_send)

        monkeypatch.setattr(service.app, "middleware_stack", pause_status_response)

    script = "from gevanni_cli.cli import main; raise SystemExit(main())"
    if interrupt_at.startswith("pool_"):
        # Reproduce the observed signal at a real pool lock boundary, without
        # replacing the HTTP client, lock, or signal handler. AsyncThreadLock
        # has the same boundary, so the signal is also exercised after the fix.
        script = f"boundary = {interrupt_at!r}\n" + dedent("""
            import signal
            import sys

            def interrupt(frame, event, arg):
                expected = ("__enter__", "return") if boundary == "pool_acquire" else (
                    "__exit__", "call"
                )
                if (
                    frame.f_globals.get("__name__") == "httpcore._synchronization"
                    and type(frame.f_locals.get("self")).__name__ in (
                        "ThreadLock", "AsyncThreadLock"
                    )
                    and (frame.f_code.co_name, event) == expected
                ):
                    caller = frame.f_back
                    while caller is not None:
                        request = caller.f_locals.get("request")
                        if (
                            caller.f_code.co_name in ("handle_request", "handle_async_request")
                            and getattr(request, "method", None) == b"GET"
                            and request.url.target.startswith(b"/api/jobs/")
                        ):
                            sys.settrace(None)
                            print("Interrupting status request at " + boundary,
                                  file=sys.stderr, flush=True)
                            signal.raise_signal(signal.SIGINT)
                            return None
                        caller = caller.f_back
                return interrupt

            from gevanni_cli.cli import main
            sys.settrace(interrupt)
            raise SystemExit(main())
        """)
    if sys.platform == "win32":
        # A separate process group receives Ctrl-Break without interrupting pytest.
        # Forward it to the CLI's SIGINT handler to exercise the Ctrl-C behavior.
        script = (
            dedent("""
            import signal
            signal.signal(signal.SIGBREAK, lambda *_: signal.raise_signal(signal.SIGINT))
        """)
            + script
        )
    child_env = os.environ.copy()
    child_env.pop("GEMINI_API_KEY", None)
    process = subprocess.Popen(
        [
            sys.executable,
            "-c",
            script,
            "gemini",
            "run",
            "-c",
            str(write_job()),
            "--server",
            service.url,
        ],
        env=child_env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0,
        # Read only the acceptance line; TextIOWrapper can read ahead and hide
        # the following interruption message from communicate().
        bufsize=0,
    )
    acceptance = queue.Queue()

    def read_acceptance():
        acceptance.put(process.stderr.readline())

    reader = threading.Thread(target=read_acceptance, daemon=True)
    reader.start()
    try:
        try:
            accepted = acceptance.get(timeout=30).decode()
        except queue.Empty:
            pytest.fail("CLI did not print the acceptance ID")
        reader.join(timeout=5)
        assert not reader.is_alive()
        assert accepted.startswith("Job accepted: "), accepted
        identifier = accepted.strip().split()[-1]
        if interrupt_at == "status_response":
            assert status_entered.wait(timeout=15), "CLI did not request its status"
        if not interrupt_at.startswith("pool_"):
            process.send_signal(
                signal.CTRL_BREAK_EVENT if sys.platform == "win32" else signal.SIGINT
            )
        stdout, stderr = process.communicate(timeout=30)
        stdout, stderr = stdout.decode(), stderr.decode()
        assert process.returncode == 130, stderr
        assert stdout == "" and identifier in stderr
        if interrupt_at.startswith("pool_"):
            assert f"Interrupting status request at {interrupt_at}" in stderr
        status_release.set()
        snapshot = service.client.get(f"/api/jobs/{identifier}").json()
        assert snapshot["status"] == "in_progress"
        assert all(task["cancellation"] is None for task in snapshot["tasks"])
    finally:
        status_release.set()
        release.set()
        if process.poll() is None:
            process.kill()
        reader.join(timeout=15)
        process.communicate(timeout=15)
        assert not reader.is_alive()


@pytest.mark.req("SP-GEVANNI-66")
@pytest.mark.req("SP-GEVANNI-68")
@pytest.mark.req("SP-GEVANNI-100")
def test_cancel_waiting_job_reports_pending_until_service_confirms_cancellation(
    cli_service, monkeypatch
):
    """A cancellation snapshot without a provider result reports work in progress, not failure."""
    monkeypatch.setenv("GEMINI_API_KEY", "service-key")
    release = threading.Event()

    async def respond(request):
        while not release.is_set():
            await asyncio.sleep(0.01)
        return httpx.Response(200, json=image_response())

    service = cli_service(transport=httpx.MockTransport(respond), max_concurrency=1)
    payload = {"app_id": "gemini-nano-banana-2.1", "parameters": {"prompt": "Bird"}}
    service.client.post("/api/providers/gemini/jobs", json=payload).raise_for_status()
    identifier = service.client.post("/api/providers/gemini/jobs", json=payload).json()["id"]
    try:
        result = CliRunner().invoke(
            cli_app(),
            ["gemini", "cancel", "--job-id", identifier, "--server", service.url],
        )
        snapshot = service.client.get(f"/api/jobs/{identifier}").json()
        assert snapshot["tasks"][0]["cancellation"]["status"] == "not_submitted"
        body = json.loads(result.stdout)
        assert body["id"] == identifier
        assert body["status"] in {"running", "in_progress", "not_submitted"}
        assert result.exit_code in {0, 2}
    finally:
        release.set()


@pytest.mark.req("SP-GEVANNI-48")
@pytest.mark.req("SP-GEVANNI-218")
@pytest.mark.parametrize(
    "provider,job,cancel_method,failure",
    [
        (
            "fal",
            {"app_id": "openai/gpt-image-2", "parameters": {"prompt": "Bird"}},
            "PUT",
            {"detail": "Generation is gone"},
        ),
        (
            "runway",
            {
                "app_id": "text_to_image/gen4_image",
                "parameters": {"promptText": "Bird", "ratio": "1280:720"},
            },
            "DELETE",
            {"error": "Generation is gone"},
        ),
    ],
)
def test_cancel_shows_the_accepted_request_and_why_its_state_is_unknown(
    cli_service, monkeypatch, provider, job, cancel_method, failure
):
    """A failed status read after an accepted cancellation shows both facts once on stderr."""
    monkeypatch.setenv("FAL_KEY", "test-key")
    monkeypatch.setenv("FAL_QUEUE_RUN_HOST", "https://fal.test")
    monkeypatch.setenv("RUNWAYML_API_SECRET", "test-key")
    monkeypatch.setenv("RUNWAYML_BASE_URL", "https://runway.test")
    cancellations = []

    def respond(request):
        if request.method == "POST":
            return httpx.Response(
                200, json={"id": "accepted-1", "request_id": "accepted-1", "status": "IN_QUEUE"}
            )
        if request.method == cancel_method:
            cancellations.append(request)
            return httpx.Response(202)
        if cancellations:
            return httpx.Response(404, json=failure)
        running = "IN_PROGRESS" if provider == "fal" else "RUNNING"
        return httpx.Response(200, json={"status": running})

    service = cli_service(transport=httpx.MockTransport(respond))
    accepted = service.client.post(f"/api/providers/{provider}/jobs", json=job)
    assert accepted.status_code == 202, accepted.text
    identifier = accepted.json()["id"]

    def provider_accepted():
        (task,) = service.client.get(f"/api/jobs/{identifier}").json()["tasks"]
        return (task["provider_result"] or {}).get("request_id")

    assert wait_for(provider_accepted) == "accepted-1"
    result = CliRunner().invoke(
        cli_app(), [provider, "cancel", "--job-id", identifier, "--server", service.url]
    )
    assert result.exit_code == 1, result.output
    (task,) = json.loads(result.stdout)["tasks"]
    assert task["cancellation"]["error"]["type"] == "accepted_interaction"
    (line,) = result.stderr.splitlines()
    assert line.startswith("Task 1: ")
    for fact in (
        "accepted the cancellation request",
        "could not be confirmed",
        "HTTP 404",
        "Generation is gone",
    ):
        assert line.count(fact) == 1, line
    assert ".:" not in line
    assert len(cancellations) == 1


@pytest.mark.req("SP-GEVANNI-183")
def test_missing_backend_url_sends_no_request(tmp_path, monkeypatch):
    """A missing URL asks for configuration without creating an HTTP client."""
    monkeypatch.delenv("GEVANNI_SERVER_URL", raising=False)
    path = tmp_path / "upload.png"
    path.write_bytes(b"data")

    def no_client(**kwargs):
        pytest.fail("No connection may be made without a configured URL")

    monkeypatch.setattr(httpx, "AsyncClient", no_client)
    result = CliRunner().invoke(cli_app(), ["fal", "upload", str(path)])
    assert result.exit_code == 1
    assert "--server" in result.stderr and "GEVANNI_SERVER_URL" in result.stderr
