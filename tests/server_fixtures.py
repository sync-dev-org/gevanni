"""Start a local REST service through the public application factory."""

import socket
import threading
import time
from contextlib import ExitStack, asynccontextmanager
from types import SimpleNamespace
from unittest.mock import patch

import httpx
import pytest


def use_job_providers(monkeypatch, *providers):
    """Substitute provider declarations at the server's job execution boundary."""
    from gevanni.server import jobs

    catalog = SimpleNamespace(all=lambda: providers)

    def lookup():
        return catalog

    monkeypatch.setattr(jobs, "default_registry", lookup)
    return lookup


def use_rest_providers(monkeypatch, *providers):
    """Use the same test declarations in job execution and the REST routes."""
    from gevanni.server import app, standard

    lookup = use_job_providers(monkeypatch, *providers)
    monkeypatch.setattr(app, "default_registry", lookup)
    monkeypatch.setattr(standard, "default_registry", lookup)


def upload_input(client, path, mime_type="application/octet-stream"):
    """Send a test file to the standard service and use its execution descriptor."""
    response = client.post(
        "/api/uploads", files={"file": (path.name, path.read_bytes(), mime_type)}
    )
    assert response.status_code == 201, response.text
    return response.json()["input"]


def standard_app(root, *, providers=None, transport=None, **options):
    """Use the normal server wiring and optionally replace outgoing provider HTTP."""
    from gevanni.server import create_standard_app

    with pytest.MonkeyPatch.context() as monkeypatch:
        if providers is not None:
            use_rest_providers(monkeypatch, *providers)
        app = create_standard_app(root, **options)
    if transport is None:
        return app
    lifespan = app.router.lifespan_context
    original_send = httpx.AsyncHTTPTransport.handle_async_request

    async def send(network, request):
        if request.url.host in {"127.0.0.1", "::1", "localhost"}:
            return await original_send(network, request)
        return await transport.handle_async_request(request)

    @asynccontextmanager
    async def start(application):
        with patch.object(httpx.AsyncHTTPTransport, "handle_async_request", send):
            async with lifespan(application):
                yield

    app.router.lifespan_context = start
    return app


@pytest.fixture
def cli_service(tmp_path):
    """Run the real REST service on a private port with only provider HTTP replaced."""
    uvicorn = pytest.importorskip("uvicorn")
    pytest.importorskip("fastapi")

    with ExitStack() as stack:

        def start(*, root=None, transport=None, **options):
            app = standard_app(root or tmp_path, transport=transport, **options)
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
            return SimpleNamespace(app=app, url=url, client=client, root=root or tmp_path)

        yield start
