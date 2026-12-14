"""Contracts implemented by a program that embeds the common HTTP routes."""

from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

from gevanni.core import InputResolver, InteractionReference, Media
from gevanni.server.contracts import JobSnapshot, ProviderResult, RecoveryOrigin, RecoveryResult

if TYPE_CHECKING:
    from starlette.requests import Request


ARTIFACT_PREFIX = "/api/artifacts/"


def job_input_fields(payload: dict[str, Any]) -> dict[str, Any]:
    """Only the job's own client_metadata is opaque. Nested keys belong to the provider."""
    return {name: value for name, value in payload.items() if name != "client_metadata"}


def artifact_filename(prefix: str, mime_type: str | None, extension_hint: str | None) -> str:
    """Use the provider's format, with a binary suffix when it cannot be determined."""
    try:
        suffix = Media(mime_type, data=b"", extension_hint=extension_hint).extension
    except ValueError:
        suffix = ".bin"
    return f"{prefix}{suffix}"


@dataclass(frozen=True)
class AuthorizationTarget:
    """Identifiers available to the authorization implementation before an operation."""

    operation: str
    provider: str | None = None
    job_id: str | None = None
    reference: InteractionReference | None = None
    artifact_url: str | None = None
    input_id: str | None = None


type Authenticator = Callable[["Request"], str | None | Awaitable[str | None]]
type Authorizer = Callable[[str, AuthorizationTarget], bool | Awaitable[bool]]


@dataclass(frozen=True)
class RestInputs:
    """Input values ready for core validation, with an optional borrowed file resolver."""

    payload: dict[str, Any]
    input_resolver: InputResolver | None = None
    base_dir: Path | None = None


@dataclass(frozen=True)
class ArtifactFile:
    """A readable artifact held for the lifetime of the context that returned it."""

    path: Path
    mime_type: str | None = None
    filename: str | None = None


class RestOperationError(Exception):
    """Carry an upstream REST status and the object inside its ``error`` field."""

    def __init__(self, status_code: int, error: dict[str, Any]) -> None:
        super().__init__("The upstream REST operation failed")
        self.status_code = status_code
        self.error = error


class RestOperations(Protocol):
    """Storage, job admission and provider operations for the shared HTTP routes.

    Return a job snapshot from admission, lookup and cancellation. Lookup and
    cancellation raise KeyError for unknown jobs. Artifact lookup raises
    FileNotFoundError when the reference cannot be served. References returned
    by a result sink use /api/artifacts/{id} for downloads through this app.

    A queued job can outlive its HTTP request. Its admission implementation owns
    any input leases until every task that could read them finishes. Each
    operation uses the principal to resolve access to its inputs and records.
    For recovery, the operation receives the original record before input
    resolution and owns any leases it needs until recovery finishes. When
    forwarding an HTTP request, use RestOperationError to preserve the upstream
    failure status and details in the shared response.
    """

    def prepare_inputs(
        self, payload: dict[str, Any], *, principal: str
    ) -> AbstractContextManager[RestInputs]: ...

    async def upload_input(
        self, chunks: AsyncIterator[bytes], *, filename: str, mime_type: str, principal: str
    ) -> dict[str, Any]: ...

    async def submit_job(
        self, provider: str, payload: dict[str, Any], *, principal: str
    ) -> JobSnapshot: ...

    async def get_job(self, job_id: str, *, principal: str) -> JobSnapshot: ...

    async def cancel_job(self, job_id: str, *, principal: str) -> JobSnapshot: ...

    async def delete_job(self, job_id: str, *, principal: str) -> bool: ...

    def open_artifact(
        self, artifact_url: str, *, principal: str
    ) -> AbstractContextManager[ArtifactFile]: ...

    async def provider_credentials(self, *, principal: str) -> Mapping[str, bool]: ...

    async def recover_result(
        self,
        provider: str,
        reference: InteractionReference,
        *,
        principal: str,
        origin: RecoveryOrigin | None,
    ) -> RecoveryResult: ...

    async def cancel_request(
        self, provider: str, reference: InteractionReference, *, principal: str
    ) -> ProviderResult: ...

    async def fal_upload(
        self, chunks: AsyncIterator[bytes], *, filename: str, mime_type: str, principal: str
    ) -> dict[str, Any]: ...

    async def topaz_estimate(
        self, payload: dict[str, Any], *, principal: str
    ) -> dict[str, Any]: ...

    async def topaz_credits(self, *, principal: str) -> dict[str, Any]: ...


def standard_authenticate(request: "Request") -> str:
    """Use one principal for callers of the standard local service."""
    return "local"


def standard_authorize(principal: str, target: AuthorizationTarget) -> bool:
    """Allow all operations on the standard local service."""
    return True
