"""Optional HTTP service, imported only by server callers and gev serve."""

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
    if not open_browser:
        uvicorn.run(app, host=host, port=port, workers=1)
        return

    import asyncio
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
