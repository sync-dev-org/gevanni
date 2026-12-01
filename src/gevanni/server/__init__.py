"""Optional HTTP service, imported only by server callers and gev serve."""

from importlib import import_module
from pathlib import Path

from gevanni.server.errors import GenerationBatchError
from gevanni.server.results import (
    Artifact,
    CellResult,
    ExternalReceipt,
    GenerationEvent,
    GenerationObserver,
    MatrixResult,
    Result,
    SkippedCell,
)
from gevanni.server.schema import Job, Output, OutputJob, StoredJob
from gevanni.server.session import Session
from gevanni.server.units import GenerationPlan, GenerationUnit


def create_app(*args, **kwargs):
    """Load optional REST dependencies only when creating the HTTP application."""
    from gevanni.server.app import create_app as factory

    return factory(*args, **kwargs)


__all__ = [
    "create_app",
    "Job",
    "Output",
    "OutputJob",
    "StoredJob",
    "Artifact",
    "ExternalReceipt",
    "Result",
    "GenerationEvent",
    "GenerationObserver",
    "CellResult",
    "MatrixResult",
    "SkippedCell",
    "GenerationBatchError",
    "Session",
    "GenerationPlan",
    "GenerationUnit",
]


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
