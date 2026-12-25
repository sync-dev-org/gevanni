"""The service owns its cache and handles disconnected Windows transports."""

import asyncio
import socket
import subprocess
import sys
import time
from asyncio.proactor_events import _ProactorBasePipeTransport

import pytest

from gevanni.server import serve


def _run_service_lifespan(tmp_path, monkeypatch, check):
    import uvicorn

    async def run(app):
        loop = asyncio.get_running_loop()

        def previous_handler(loop, context):
            pass

        loop.set_exception_handler(previous_handler)
        try:
            async with app.router.lifespan_context(app):
                await check(loop)
            assert loop.get_exception_handler() is previous_handler
        finally:
            loop.set_exception_handler(None)

    monkeypatch.setattr(uvicorn, "run", lambda app, **options: asyncio.run(run(app)))
    serve(tmp_path)


class _Protocol(asyncio.Protocol):
    def __init__(self):
        self.lost = []

    def connection_lost(self, error):
        self.lost.append(error)


class _ResetOnShutdownSocket(socket.socket):
    def shutdown(self, how):
        raise ConnectionResetError(10054, "The peer closed the connection")


@pytest.mark.req("SP-GEVANNI-72")
def test_serve_finishes_disconnect_cleanup_without_console_exception(tmp_path, monkeypatch, caplog):
    """The service closes reset sockets and release servers without logging tracebacks."""

    async def check(loop):
        server = await loop.create_server(asyncio.Protocol, "127.0.0.1", 0)
        raw, peer = socket.socketpair()
        sock = _ResetOnShutdownSocket(fileno=raw.detach())
        protocol = _Protocol()
        transport = _ProactorBasePipeTransport(loop, sock, protocol, server=server)
        try:
            transport.close()
            await asyncio.sleep(0)
            assert sock.fileno() == -1
            assert transport._sock is None
            assert transport._server is None
            assert transport._called_connection_lost
            assert server._active_count == 0
            assert protocol.lost == [None]
            assert not caplog.records
            loop.call_soon(transport._call_connection_lost, None)
            await asyncio.sleep(0)
            assert protocol.lost == [None]
        finally:
            sock.close()
            peer.close()
            if transport._server is not None:
                server._detach()
                transport._server = None
            transport._sock = None
            server.close()
            await server.wait_closed()

    _run_service_lifespan(tmp_path, monkeypatch, check)


@pytest.mark.req("SP-GEVANNI-72")
@pytest.mark.parametrize("failure", ["other_error", "other_callback", "same_name", "no_handle"])
def test_serve_passes_other_failures_to_default_exception_handler(tmp_path, monkeypatch, failure):
    """Other exceptions and reset errors outside the Proactor disconnect callback remain visible."""

    async def check(loop):
        sock, peer = socket.socketpair()
        transport = _ProactorBasePipeTransport(loop, sock, _Protocol())
        contexts = []
        monkeypatch.setattr(loop, "default_exception_handler", contexts.append)

        class OtherTransport:
            def _call_connection_lost(self, error):
                pass

        callback = transport._call_connection_lost
        if failure == "other_callback":
            callback = transport.close
        elif failure == "same_name":
            callback = OtherTransport()._call_connection_lost
        error = (
            ValueError("Unexpected failure") if failure == "other_error" else ConnectionResetError()
        )
        context = {"message": "Callback failed", "exception": error}
        if failure != "no_handle":
            context["handle"] = asyncio.Handle(callback, (), loop)
        try:
            loop.call_exception_handler(context)
            assert contexts == [context]
            assert transport._sock is sock
        finally:
            transport.close()
            await asyncio.sleep(0)
            peer.close()

    _run_service_lifespan(tmp_path, monkeypatch, check)


@pytest.mark.req("SP-GEVANNI-228")
def test_serve_refuses_a_cache_until_its_owning_process_is_killed(tmp_path, monkeypatch, capsys):
    """Startup explains how to avoid a cache in use, and works once the owner has died."""
    import uvicorn

    started = []
    monkeypatch.setattr(uvicorn, "run", lambda app, **options: started.append(app))
    code = """
import sys
from pathlib import Path
from gevanni.server import create_standard_app

app = create_standard_app(Path(sys.argv[1]))
print("ready", flush=True)
sys.stdin.read()
"""
    with subprocess.Popen(
        [sys.executable, "-c", code, str(tmp_path)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as owner:
        try:
            assert owner.stdout.readline() == "ready\n"
            with pytest.raises(SystemExit) as stopped:
                serve(tmp_path)
        finally:
            owner.kill()
    assert stopped.value.code == 1
    (message,) = capsys.readouterr().err.splitlines()
    assert str(tmp_path / "cache") in message
    assert "--cache-dir" in message
    assert not started

    # Windows may release a killed process's lock shortly after the process ends.
    deadline = time.monotonic() + 15
    while not started:
        try:
            serve(tmp_path)
        except SystemExit:
            assert time.monotonic() < deadline, "The killed process still holds the cache"
            time.sleep(0.05)
