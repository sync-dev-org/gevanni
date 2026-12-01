import json
import socket
import threading
import time
from contextlib import ExitStack
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest


@pytest.fixture
def raw_response():
    def load(name):
        return json.loads((Path(__file__).parent / "fixtures" / f"{name}.json").read_text())

    return load


@pytest.fixture
def write_job(tmp_path):
    def write(app_id="gemini-nano-banana-2.1", parameters=None, **overrides):
        path = tmp_path / "job.json"
        payload = {
            "app_id": app_id,
            "parameters": {"prompt": "A friendly robot"} if parameters is None else parameters,
        }
        payload.update(overrides)
        with path.open("w") as file:
            json.dump(payload, file, indent=2)
        return path

    return write


@pytest.fixture
def cli_service(tmp_path):
    """Run the real REST service on a private port with only provider HTTP replaced."""
    import httpx

    uvicorn = pytest.importorskip("uvicorn")
    pytest.importorskip("fastapi")
    from gevanni.server import create_app

    with ExitStack() as stack:

        def start(*, root=None, registry=None, transport=None, **options):
            app = create_app(root or tmp_path, registry=registry, transport=transport, **options)
            sock = stack.enter_context(socket.socket())
            sock.bind(("127.0.0.1", 0))
            server = uvicorn.Server(
                uvicorn.Config(app, log_level="error", access_log=False, ws="none")
            )
            thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
            thread.start()

            def stop():
                server.should_exit = True
                thread.join(timeout=15)
                assert not thread.is_alive(), "CLI test service did not shut down"

            stack.callback(stop)
            deadline = time.monotonic() + 15
            while not server.started:
                assert thread.is_alive() and time.monotonic() < deadline, "Service did not start"
                time.sleep(0.01)
            url = f"http://127.0.0.1:{sock.getsockname()[1]}"
            client = stack.enter_context(httpx.Client(base_url=url, timeout=15))
            return SimpleNamespace(app=app, url=url, client=client)

        yield start


@pytest.fixture
def create_cli(cli_service, monkeypatch, tmp_path):
    """Use the CLI through a live service with only provider HTTP replaced."""
    from gevanni.cli import create_app

    monkeypatch.chdir(tmp_path)
    current = None

    def create(*, registry=None, transport=None, **service_options):
        nonlocal current
        service = cli_service(registry=registry, transport=transport, **service_options)
        current = service
        monkeypatch.setenv("GEVANNI_SERVER_URL", service.url)
        return create_app(registry=registry)

    def recover(provider, config, request_id):
        """Arrange a recorded provider acceptance for explicit retrieval or cancellation."""
        from gevanni.core import Result
        from gevanni.server.execution import now, result_payload

        jobs = current.app.state.jobs
        payload = json.loads(config.read_text()) if isinstance(config, Path) else dict(config)
        payload = {k: v for k, v in payload.items() if k not in {"output_dir", "slug", "version"}}
        payload.setdefault("parameters", {})
        provider_type = current.app.state.providers[provider]
        reference = provider_type.resolve_reference(request_id, model=payload["app_id"])
        model = provider_type.model_for(payload["app_id"])
        if provider == "topaz":
            from gevanni.core.providers.topaz.models import ExternalStorage

            for key in ("source_external", "destination_external"):
                if payload["parameters"].get(key):
                    external = ExternalStorage.model_validate(payload["parameters"][key])
                    jobs.sessions[provider].register_secrets(external.configured_secret_values())
        reference = replace(
            reference,
            external_destination=model.model_construct(
                **payload["parameters"]
            ).external_destination(),
        )
        record = {
            "id": uuid4().hex,
            "accepted_at": now(),
            "provider": provider,
            "job": payload,
            "cancel_requested": False,
            "tasks": [
                {
                    "number": 1,
                    "label": None,
                    "parameters": payload["parameters"],
                    "status": "in_progress",
                    "artifacts": [],
                    "error": None,
                    "attempts": [
                        {
                            "started_at": now(),
                            "submitted_at": now(),
                            "reference": vars(reference),
                            "cancellation": None,
                        }
                    ],
                    "provider_result": result_payload(
                        Result(request_id, "in_progress", reference=reference)
                    ),
                    "helper_warnings": [],
                    "cancellation": None,
                    "completed_at": None,
                }
            ],
        }
        jobs.store.write(record, jobs.secrets)
        jobs.store.records[record["id"]] = record
        return record["id"]

    create.recover = recover
    create.service = lambda: current

    return create
