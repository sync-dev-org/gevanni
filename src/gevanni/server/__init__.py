"""Optional HTTP service, imported only by server callers and gev serve."""

import asyncio
from asyncio.proactor_events import _ProactorBasePipeTransport
from contextlib import asynccontextmanager
from importlib import import_module
from pathlib import Path

from gevanni.core import Artifact, ExternalReceipt, GenerationEvent, GenerationObserver, Result
from gevanni.server.schema import Job
from gevanni.server.session import Session
from gevanni.server.units import GenerationPlan, GenerationUnit


def create_app(*args, **kwargs):
    """Load optional REST dependencies only when creating the HTTP application."""
    from gevanni.server.app import create_app as factory

    return factory(*args, **kwargs)


__all__ = [
    "create_app",
    "serve",
    "Job",
    "Session",
    "GenerationPlan",
    "GenerationUnit",
    "Artifact",
    "ExternalReceipt",
    "GenerationEvent",
    "GenerationObserver",
    "Result",
]


def _serve_exception_handler(loop, context):
    callback = getattr(context.get("handle"), "_callback", None)
    if (
        isinstance(context.get("exception"), ConnectionResetError)
        and getattr(callback, "__func__", None) is _ProactorBasePipeTransport._call_connection_lost
    ):
        # CPython 3.12 can fail in shutdown() before closing the socket and
        # releasing the server. Do not call connection_lost() a second time.
        transport = callback.__self__
        if transport._sock is not None:
            transport._sock.close()
            transport._sock = None
        if transport._server is not None:
            transport._server._detach()
            transport._server = None
        transport._called_connection_lost = True
        return
    loop.default_exception_handler(context)


def serve(
    root: Path,
    *,
    host: str = "127.0.0.1",
    port: int = 8000,
    max_concurrency: int = 8,
    store_dir: Path | None = None,
    open_browser: bool = False,
) -> None:
    import uvicorn

    import_module("python_multipart")
    app = create_app(root, max_concurrency=max_concurrency, store_dir=store_dir)
    lifespan = app.router.lifespan_context

    @asynccontextmanager
    async def serve_lifespan(app):
        loop = asyncio.get_running_loop()
        previous_handler = loop.get_exception_handler()
        loop.set_exception_handler(_serve_exception_handler)
        try:
            async with lifespan(app) as state:
                yield state
        finally:
            loop.set_exception_handler(previous_handler)

    app.router.lifespan_context = serve_lifespan
    if not open_browser:
        uvicorn.run(app, host=host, port=port, workers=1)
        return

    import logging
    import webbrowser
    from contextlib import suppress

    url_host = "127.0.0.1" if host in {"0.0.0.0", "::"} else host
    if ":" in url_host:
        url_host = f"[{url_host}]"
    url = f"http://{url_host}:{port}/"

    class BrowserServer(uvicorn.Server):
        async def startup(self, sockets=None):
            # uvicorn 0.55.0 sets started only after creating its listening sockets.
            await super().startup(sockets=sockets)
            if self.started:
                try:
                    opened = await asyncio.to_thread(webbrowser.open, url)
                except Exception:
                    opened = False
                if not opened:
                    logging.getLogger("uvicorn.error").warning(
                        "Could not open the browser. Open %s to use the Playground.", url
                    )

    server = BrowserServer(uvicorn.Config(app, host=host, port=port, workers=1))
    with suppress(KeyboardInterrupt):
        server.run()
