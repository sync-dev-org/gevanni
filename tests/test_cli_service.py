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
from provider_example import ExampleModel, ExampleProvider
from test_iterations import image_payload
from typer.testing import CliRunner

from gevanni.cli import create_app
from gevanni.core import ProviderRegistry, default_registry

GeminiProvider = next(
    provider for provider in default_registry().all() if provider.name == "gemini"
)


def wait_for(function):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        value = function()
        if value:
            return value
        time.sleep(0.01)
    raise AssertionError("Service did not reach the expected state")


class PausedProvider(ExampleProvider):
    models = {ExampleModel.app_id: ExampleModel}
    status_map = {**ExampleProvider.status_map, "attention": "requires_action"}


def example_registry():
    registry = ProviderRegistry()
    registry.register(PausedProvider)
    return registry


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
        lambda **kwargs: client(transport=httpx.MockTransport(respond), **kwargs),
    )
    result = CliRunner().invoke(
        create_app(), ["fal", "upload", str(path), "--server", "http://service.test"]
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
@pytest.mark.req("SP-GEVANNI-92")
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
    main_thread = threading.get_ident()
    original = GeminiProvider.known_secrets

    def known_secrets():
        assert threading.get_ident() != main_thread, "CLI read provider credentials"
        return original()

    monkeypatch.setattr(GeminiProvider, "known_secrets", staticmethod(known_secrets))
    path = write_job(iterations=1, max_concurrency=8)
    original_job = path.read_bytes()
    result = CliRunner().invoke(
        create_app(),
        [
            "gemini",
            "run",
            "-c",
            str(path),
            "--server",
            service.url,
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
    assert path.read_bytes() == original_job


@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.parametrize("operation", ["run", "fetch", "cancel"])
def test_unavailable_service_reports_address_and_start_command(write_job, operation, monkeypatch):
    """An unavailable service fails with its address and a startup hint before provider access."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    address = "http://127.0.0.1:1"
    args = ["gemini", operation, "--server", address]
    if operation == "run":
        args += ["-c", str(write_job())]
    else:
        args += ["--job-id", "acceptance-id"]
    result = CliRunner().invoke(create_app(), args)
    assert result.exit_code == 1, result.output
    assert address in result.stderr
    assert "gev serve" in result.stderr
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
        "from typer.testing import CliRunner\n"
        "from gevanni.cli import create_app\n"
        "result = CliRunner().invoke(create_app(), ['gemini', 'run', "
        "'--help'])\n"
        "assert result.exit_code == 0, result.output\n"
        "assert '--server' in result.stdout\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, timeout=30
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.req("SP-GEVANNI-47")
@pytest.mark.req("SP-GEVANNI-66")
@pytest.mark.req("SP-GEVANNI-68")
@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.parametrize("operation", ["fetch", "cancel"])
def test_fetch_and_cancel_use_service_acceptance_id_without_a_job_file(
    cli_service, monkeypatch, operation
):
    """Service records supply the provider reference; provider IDs are rejected as job IDs."""
    monkeypatch.setenv("EXAMPLE_API_KEY", "service-key")
    requests = []

    def respond(request):
        requests.append(request)
        if request.url.path.endswith("cancel"):
            return httpx.Response(200, json={"id": "provider-001", "state": "stopped"})
        if request.method == "GET":
            return httpx.Response(200, json={**image_payload(1), "id": "provider-001"})
        return httpx.Response(200, json={"id": "provider-001", "state": "attention"})

    registry = example_registry()
    service = cli_service(registry=registry, transport=httpx.MockTransport(respond))
    identifier = service.client.post(
        "/api/providers/example/jobs",
        json={"app_id": "example-image", "parameters": {"prompt": "Bird"}},
    ).json()["id"]
    wait_for(lambda: service.client.get(f"/api/jobs/{identifier}").json()["status"] != "running")
    app = create_app(registry=registry)
    result = CliRunner().invoke(
        app, ["example", operation, "--job-id", identifier, "--server", service.url]
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert (
        payload["id"]
        == identifier
        != payload["tasks"][0]["provider_result"]["request_id"]
        == "provider-001"
    )
    assert payload["status"] == ("completed" if operation == "fetch" else "cancelled")
    assert (
        requests[-1].url.path
        == f"/generations/provider-001{('/cancel' if operation == 'cancel' else '')}"
    )
    before = len(requests)
    wrong = CliRunner().invoke(
        app, ["example", operation, "--job-id", "provider-001", "--server", service.url]
    )
    assert wrong.exit_code == 1 and "404" in wrong.stderr
    assert len(requests) == before


@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.req("SP-GEVANNI-103")
def test_cli_and_webui_submissions_share_service_history_and_capacity(
    cli_service, write_job, monkeypatch
):
    """A CLI job waits in the same queue as an API job while the service's only slot is busy."""
    monkeypatch.setenv("EXAMPLE_API_KEY", "service-key")
    release = threading.Event()
    calls = []

    async def respond(request):
        calls.append(json.loads(request.content)["prompt"])
        if calls[-1] == "WebUI":
            while not release.is_set():
                await asyncio.sleep(0.01)
        return httpx.Response(200, json=image_payload(len(calls)))

    registry = example_registry()
    service = cli_service(
        registry=registry, transport=httpx.MockTransport(respond), max_concurrency=1
    )
    service.client.post(
        "/api/providers/example/jobs",
        json={"app_id": "example-image", "parameters": {"prompt": "WebUI"}},
    ).raise_for_status()
    wait_for(lambda: calls)
    path = write_job("example-image", {"prompt": "CLI"})
    results = []
    thread = threading.Thread(
        target=lambda: results.append(
            CliRunner().invoke(
                create_app(registry=registry),
                ["example", "run", "-c", str(path), "--server", service.url],
            )
        )
    )
    thread.start()
    try:
        history = wait_for(
            lambda: (
                jobs if len(jobs := service.client.get("/api/jobs").json()["jobs"]) == 2 else None
            )
        )
        assert calls == ["WebUI"]
        assert len(history) == 2 and thread.is_alive()
    finally:
        release.set()
        thread.join(timeout=15)
    assert not thread.is_alive()
    assert results[0].exit_code == 0, results[0].output
    assert calls == ["WebUI", "CLI"]
    assert json.loads(results[0].stdout)["id"] in {row["id"] for row in history}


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
        create_app(), ["gemini", "run", "-c", str(write_job(**job)), "--server", service.url]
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
        create_app(), ["fal", "validate", "-c", str(path)], env={"GEVANNI_SERVER_URL": service.url}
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


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.parametrize(
    ("inputs", "name"),
    [
        ({"image_urls": ["https://example.com/a.png", "missing.png"]}, "image_urls[1]"),
        ({"elements": [{"frontal_image_url": "missing.png"}]}, "elements[0].frontal_image_url"),
    ],
)
def test_cli_names_list_items_as_the_job_json_and_the_message_do(
    cli_service, write_job, inputs, name
):
    """A failure inside a list is shown under the field name the message uses.

    The CLI writes the location as the job JSON names the field, with the list
    position in brackets (`image_urls[1]`, `elements[0].frontal_image_url`), so the
    line starts with the same name as the rule's message.
    """
    calls = []
    service = cli_service(transport=httpx.MockTransport(lambda request: calls.append(request)))
    path = write_job(
        app_id="kling/v4/flash/reference-to-video",
        parameters={"prompt": "A dancer turns.", **inputs},
    )
    result = CliRunner().invoke(
        create_app(), ["fal", "validate", "-c", str(path)], env={"GEVANNI_SERVER_URL": service.url}
    )
    assert result.exit_code == 1, result.output
    line = result.stderr.removeprefix("Service request failed (HTTP 422): ").strip()
    assert line.startswith(f"{name}: {name} must be a public http or https URL")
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

    script = "from gevanni.cli import app; app()"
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
                        ):
                            sys.settrace(None)
                            print("Interrupting status request at " + boundary,
                                  file=sys.stderr, flush=True)
                            signal.raise_signal(signal.SIGINT)
                            return None
                        caller = caller.f_back
                return interrupt

            from gevanni.cli import app
            sys.settrace(interrupt)
            app()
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
        assert snapshot["status"] == "running"
        assert snapshot["cancel_requested"] is False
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
    monkeypatch.setenv("EXAMPLE_API_KEY", "service-key")
    release = threading.Event()

    async def respond(request):
        while not release.is_set():
            await asyncio.sleep(0.01)
        return httpx.Response(200, json=image_payload(1))

    registry = example_registry()
    service = cli_service(
        registry=registry, transport=httpx.MockTransport(respond), max_concurrency=1
    )
    payload = {"app_id": "example-image", "parameters": {"prompt": "Bird"}}
    service.client.post("/api/providers/example/jobs", json=payload).raise_for_status()
    identifier = service.client.post("/api/providers/example/jobs", json=payload).json()["id"]
    try:
        result = CliRunner().invoke(
            create_app(registry=registry),
            ["example", "cancel", "--job-id", identifier, "--server", service.url],
        )
        snapshot = service.client.get(f"/api/jobs/{identifier}").json()
        assert snapshot["cancel_requested"]
        body = json.loads(result.stdout)
        assert body["id"] == identifier
        assert body["status"] in {"running", "in_progress", "not_submitted"}
        assert result.exit_code in {0, 2}
    finally:
        release.set()


@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.req("SP-GEVANNI-103")
def test_fetch_waits_for_service_work_without_a_short_read_timeout(cli_service, monkeypatch):
    """A service fetch can wait for provider or capacity work longer than thirty seconds."""
    monkeypatch.setenv("EXAMPLE_API_KEY", "service-key")

    async def respond(request):
        if request.method == "POST":
            return httpx.Response(200, json={"id": "provider-001", "state": "attention"})
        await asyncio.sleep(31)
        return httpx.Response(200, json={**image_payload(1), "id": "provider-001"})

    registry = example_registry()
    service = cli_service(registry=registry, transport=httpx.MockTransport(respond))
    identifier = service.client.post(
        "/api/providers/example/jobs",
        json={"app_id": "example-image", "parameters": {"prompt": "Bird"}},
    ).json()["id"]
    wait_for(lambda: service.client.get(f"/api/jobs/{identifier}").json()["status"] != "running")
    result = CliRunner().invoke(
        create_app(registry=registry),
        ["example", "fetch", "--job-id", identifier, "--server", service.url],
    )
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["status"] == "completed"


@pytest.mark.req("SP-GEVANNI-72")
def test_cli_defaults_to_the_service_port_of_gev_serve(tmp_path, monkeypatch):
    """Without --server or GEVANNI_SERVER_URL the CLI calls the port gev serve listens on."""
    path = tmp_path / "source.webp"
    path.write_bytes(b"original-image")
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(201, json={"url": "https://cdn.test/source.webp"})

    client = httpx.AsyncClient
    monkeypatch.delenv("GEVANNI_SERVER_URL", raising=False)
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kwargs: client(transport=httpx.MockTransport(respond), **kwargs),
    )
    result = CliRunner().invoke(create_app(), ["fal", "upload", str(path)])
    assert result.exit_code == 0, result.output
    [request] = requests
    assert (request.url.host, request.url.port) == ("127.0.0.1", 8716)
