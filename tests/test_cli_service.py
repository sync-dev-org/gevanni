import asyncio
import json
import os
import selectors
import signal
import subprocess
import sys
import threading
import time

import httpx
import pytest
from provider_example import ExampleModel, ExampleProvider
from test_iterations import image_payload
from typer.testing import CliRunner

from gevanni.cli import create_app
from gevanni.core.providers import ProviderRegistry
from gevanni.core.providers.gemini import GeminiProvider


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
    assert record["job"]["output_dir"] == "output"
    assert record["job"]["parameters"] == json.loads(original_job)["parameters"]
    assert len(payload["results"]) == len(record["generations"]) == len(calls) == 2
    for generation in record["generations"]:
        artifact = generation["result"]["artifacts"][0]
        assert (tmp_path / artifact["path"]).read_bytes() == b"generated image"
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
    script = """
import importlib.abc
import sys
class BlockApplication(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, *args):
        if fullname.startswith(('gevanni.server', 'gevanni.helper')) or fullname in {
            'fastapi', 'starlette', 'uvicorn', 'python_multipart', 'multipart'
        }:
            raise AssertionError('Client imported ' + fullname)
sys.meta_path.insert(0, BlockApplication())
from typer.testing import CliRunner
from gevanni.cli import create_app
result = CliRunner().invoke(create_app(), ['gemini', 'run', '--help'])
assert result.exit_code == 0, result.output
assert '--server' in result.stdout
"""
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
        json={
            "app_id": "example-image",
            "parameters": {"prompt": "Bird"},
            "output_dir": "output",
            "slug": "bird",
        },
    ).json()["id"]
    wait_for(lambda: service.client.get(f"/api/jobs/{identifier}").json()["status"] != "running")
    app = create_app(registry=registry)
    result = CliRunner().invoke(
        app, ["example", operation, "--job-id", identifier, "--server", service.url]
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["id"] == identifier != payload["request_id"] == "provider-001"
    assert payload["status"] == ("completed" if operation == "fetch" else "cancelled")
    assert (
        requests[-1].url.path
        == f"/generations/provider-001{'/cancel' if operation == 'cancel' else ''}"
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
        json={
            "app_id": "example-image",
            "parameters": {"prompt": "WebUI"},
            "output_dir": "webui",
            "slug": "bird",
        },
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
    assert ("service root" if failure == "outside" else "image_size") in result.stderr
    assert "422" in result.stderr
    assert key not in result.output + result.stderr
    assert calls == []


@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.req("SP-GEVANNI-68")
@pytest.mark.req("SP-GEVANNI-6")
def test_interrupt_stops_cli_wait_without_cancelling_service_job(
    cli_service, write_job, raw_response, monkeypatch
):
    """Ctrl-C preserves the acceptance ID and the service keeps running without CLI credentials."""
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
    child_env = os.environ.copy()
    child_env.pop("GEMINI_API_KEY", None)
    process = subprocess.Popen(
        [
            sys.executable,
            "-c",
            "from gevanni.cli import app; app()",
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
        text=True,
    )
    try:
        with selectors.DefaultSelector() as selector:
            selector.register(process.stderr, selectors.EVENT_READ)
            assert selector.select(timeout=30), "CLI did not print the acceptance ID"
            accepted = process.stderr.readline()
        assert accepted.startswith("Job accepted: "), accepted
        identifier = accepted.strip().split()[-1]
        process.send_signal(signal.SIGINT)
        stdout, stderr = process.communicate(timeout=30)
        assert process.returncode == 130, stderr
        assert stdout == "" and identifier in stderr
        snapshot = service.client.get(f"/api/jobs/{identifier}").json()
        assert snapshot["status"] == "running"
        assert snapshot["cancel_requested"] is False
    finally:
        release.set()
        if process.poll() is None:
            process.kill()
            process.communicate(timeout=15)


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
    payload = {
        "app_id": "example-image",
        "parameters": {"prompt": "Bird"},
        "output_dir": "output",
        "slug": "bird",
    }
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
        assert body["status"] in {"in_progress", "not_submitted"}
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
        json={
            "app_id": "example-image",
            "parameters": {"prompt": "Bird"},
            "output_dir": "output",
            "slug": "bird",
        },
    ).json()["id"]
    wait_for(lambda: service.client.get(f"/api/jobs/{identifier}").json()["status"] != "running")
    result = CliRunner().invoke(
        create_app(registry=registry),
        ["example", "fetch", "--job-id", identifier, "--server", service.url],
    )
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["status"] == "completed"
