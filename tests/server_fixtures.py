"""Live REST service and durable recovery fixtures belonging to gevanni.server."""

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
def recover_cli(external_storage_secrets):
    def recover(current, provider, config, request_id):
        """Arrange a recorded provider acceptance for explicit retrieval or cancellation."""
        from gevanni.core import Result
        from gevanni.server.execution import now, result_payload

        jobs = current.app.state.jobs
        payload = (
            json.loads(config.read_text(encoding="utf-8"))
            if isinstance(config, Path)
            else dict(config)
        )
        payload = {k: v for k, v in payload.items() if k not in {"output_dir", "slug", "version"}}
        payload.setdefault("parameters", {})
        provider_type = current.app.state.providers[provider]
        reference = provider_type.resolve_reference(request_id, model=payload["app_id"])
        model = provider_type.model_for(payload["app_id"])
        if provider == "topaz":
            jobs.sessions[provider].register_secrets(
                external_storage_secrets(payload["parameters"])
            )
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

    return recover
