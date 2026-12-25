"""Public job library and optional HTTP service."""

import asyncio
import sys
from asyncio.proactor_events import _ProactorBasePipeTransport
from contextlib import asynccontextmanager
from importlib import import_module
from pathlib import Path
from typing import TYPE_CHECKING

from gevanni.core import (
    Artifact,
    ExternalReceipt,
    GenerationEvent,
    GenerationObserver,
    Result,
)
from gevanni.server.contracts import (
    AttemptEvent,
    AttemptIdentity,
    AttemptObserver,
    CancellationResult,
    JobFailure,
    JobSnapshot,
    ProviderConfigRequest,
    ProviderConfigSource,
    ProviderResult,
    RecoveryOrigin,
    RecoveryResult,
    ResultAcknowledgement,
    ResultArtifact,
    ResultArtifactInfo,
    ResultDelivery,
    ResultSink,
    TaskSnapshot,
    TaskSpec,
)
from gevanni.server.failures import (
    CacheInUseError,
    ProviderConfigurationError,
    ResultDeliveryError,
)
from gevanni.server.jobs import JobService
from gevanni.server.rest import (
    ArtifactFile,
    Authenticator,
    AuthorizationTarget,
    Authorizer,
    RestInputs,
    RestOperationError,
    RestOperations,
    standard_authenticate,
    standard_authorize,
)
from gevanni.server.schema import Job
from gevanni.server.validation import input_reference_issues

if TYPE_CHECKING:
    from fastapi import FastAPI

_DEFAULT_CACHE_MAX_BYTES = 10 * 1024**3


def create_app(
    *,
    job_service: JobService,
    operations: RestOperations,
    authenticate: Authenticator,
    authorize: Authorizer,
) -> "FastAPI":
    """Build the common REST and SSE routes, loading the optional HTTP extra."""
    from gevanni.server.app import create_app as factory

    return factory(
        job_service=job_service,
        operations=operations,
        authenticate=authenticate,
        authorize=authorize,
    )


def create_standard_app(
    root: Path,
    *,
    max_concurrency: int = 8,
    cache_dir: Path | None = None,
    cache_max_bytes: int = _DEFAULT_CACHE_MAX_BYTES,
    provider_config: ProviderConfigSource | None = None,
) -> "FastAPI":
    """Build the standard app with process-local job state and a disk cache."""
    from gevanni.server.standard import create_standard_app as factory

    return factory(
        root,
        max_concurrency=max_concurrency,
        cache_dir=cache_dir,
        cache_max_bytes=cache_max_bytes,
        provider_config=provider_config,
    )


__all__ = [
    "create_app",
    "create_standard_app",
    "ArtifactFile",
    "Authenticator",
    "AuthorizationTarget",
    "Authorizer",
    "RestInputs",
    "RestOperationError",
    "RestOperations",
    "standard_authenticate",
    "standard_authorize",
    "serve",
    "Job",
    "JobService",
    "input_reference_issues",
    "TaskSpec",
    "TaskSnapshot",
    "JobSnapshot",
    "JobFailure",
    "AttemptIdentity",
    "AttemptEvent",
    "AttemptObserver",
    "ProviderConfigRequest",
    "ProviderConfigSource",
    "ProviderConfigurationError",
    "ProviderResult",
    "ResultAcknowledgement",
    "ResultArtifact",
    "ResultArtifactInfo",
    "ResultDelivery",
    "ResultDeliveryError",
    "ResultSink",
    "CancellationResult",
    "RecoveryOrigin",
    "RecoveryResult",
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
    port: int = 8716,
    max_concurrency: int = 8,
    cache_dir: Path | None = None,
    cache_max_bytes: int | None = None,
    use_uvicorn_log_config: bool = True,
) -> None:
    """Run the standard server, using the caller's logging when requested."""
    import uvicorn

    import_module("python_multipart")
    if cache_max_bytes is None:
        cache_max_bytes = _DEFAULT_CACHE_MAX_BYTES
    try:
        app = create_standard_app(
            root,
            max_concurrency=max_concurrency,
            cache_dir=cache_dir,
            cache_max_bytes=cache_max_bytes,
        )
    except CacheInUseError as error:
        print(error, file=sys.stderr)
        raise SystemExit(1) from None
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
    log_options = {} if use_uvicorn_log_config else {"log_config": None}
    uvicorn.run(app, host=host, port=port, workers=1, **log_options)
