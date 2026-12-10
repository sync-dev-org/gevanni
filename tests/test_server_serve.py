"""The service handles disconnected Windows transports without hiding other failures."""

import asyncio
import socket
from asyncio.proactor_events import _ProactorBasePipeTransport

import pytest

from gevanni.server import serve


def _run_service_lifespan(tmp_path, monkeypatch, open_browser, check):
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
    monkeypatch.setattr(uvicorn.Server, "run", lambda server: asyncio.run(run(server.config.app)))
    serve(tmp_path, open_browser=open_browser)


class _Protocol(asyncio.Protocol):
    def __init__(self):
        self.lost = []

    def connection_lost(self, error):
        self.lost.append(error)


class _ResetOnShutdownSocket(socket.socket):
    def shutdown(self, how):
        raise ConnectionResetError(10054, "The peer closed the connection")


@pytest.mark.req("SP-GEVANNI-72")
@pytest.mark.parametrize("open_browser", [False, True])
def test_serve_finishes_disconnect_cleanup_without_console_exception(
    tmp_path, monkeypatch, caplog, open_browser
):
    """Both service modes close reset sockets and release servers without logging tracebacks."""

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

    _run_service_lifespan(tmp_path, monkeypatch, open_browser, check)


@pytest.mark.req("SP-GEVANNI-72")
@pytest.mark.parametrize("open_browser", [False, True])
@pytest.mark.parametrize("failure", ["other_error", "other_callback", "same_name", "no_handle"])
def test_serve_passes_other_failures_to_default_exception_handler(
    tmp_path, monkeypatch, open_browser, failure
):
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

    _run_service_lifespan(tmp_path, monkeypatch, open_browser, check)
