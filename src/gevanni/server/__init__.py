"""Optional HTTP service, imported only by server callers and gev serve."""

from importlib import import_module
from pathlib import Path

from gevanni.server.app import create_app

__all__ = ["create_app"]


def serve(
    root: Path,
    *,
    host: str = "127.0.0.1",
    port: int = 8000,
    max_concurrency: int = 8,
    store_dir: Path | None = None,
) -> None:
    import uvicorn

    import_module("python_multipart")
    uvicorn.run(
        create_app(root, max_concurrency=max_concurrency, store_dir=store_dir),
        host=host,
        port=port,
        workers=1,
    )
