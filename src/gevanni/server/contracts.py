"""Values and callbacks shared by the job library and its callers."""

from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from gevanni.core import ExternalReceipt, InteractionReference
from gevanni.helper import HelperWarning


@dataclass(frozen=True)
class AttemptIdentity:
    """The complete association between a job, an ordered task and a trial."""

    job_id: str
    task_number: int
    attempt_id: str

    def __post_init__(self) -> None:
        if (
            not self.job_id
            or not self.attempt_id
            or type(self.task_number) is not int
            or self.task_number < 1
        ):
            raise ValueError("An attempt needs a job ID, a positive task number and an attempt ID")


@dataclass(frozen=True)
class AttemptEvent:
    identity: AttemptIdentity
    phase: Literal["started", "accepted", "submitted", "finished"]
    at: str
    status: str
    reference: InteractionReference | None = None


type AttemptObserver = Callable[[AttemptEvent], Awaitable[None] | None]


@dataclass(frozen=True)
class ProviderConfigRequest:
    provider: str
    principal: str | None = None
    job_id: str | None = None
    task_number: int | None = None


class ProviderConfig(Protocol):
    """The configuration held by a provider registered with core."""

    @property
    def base_url(self) -> str | None: ...

    def resolved(self) -> "ProviderConfig": ...


type ProviderConfigSource = Callable[
    [ProviderConfigRequest], ProviderConfig | None | Awaitable[ProviderConfig | None]
]


@dataclass(frozen=True)
class ResultArtifact:
    """A one-based artifact position and a single stream borrowed for delivery."""

    number: int
    mime_type: str | None
    extension_hint: str | None
    chunks: AsyncIterator[bytes]


@dataclass(frozen=True)
class ProviderResult:
    status: str
    request_id: str | None
    reference: InteractionReference | None
    provider_status: str | None
    metadata: dict[str, Any]
    receipt: ExternalReceipt | None = None


@dataclass(frozen=True)
class ResultDelivery:
    """Read every artifact to its end during the sink call, then confirm receipt."""

    result: ProviderResult
    artifacts: tuple[ResultArtifact, ...]
    identity: AttemptIdentity | None = None
    record: dict[str, Any] | None = None
    client_metadata: dict[str, Any] | None = None
    warnings: tuple[HelperWarning, ...] = ()

    @property
    def receipt(self) -> ExternalReceipt | None:
        return self.result.receipt


@dataclass(frozen=True)
class ResultArtifactInfo:
    """The format and one-based position of an artifact acknowledged by a sink."""

    number: int
    mime_type: str | None
    extension_hint: str | None


@dataclass(frozen=True)
class ResultAcknowledgement:
    """Confirm complete receipt. Optional references follow the artifact order."""

    artifact_refs: tuple[str | None, ...] = ()
    artifacts: tuple[ResultArtifactInfo, ...] = ()
    warnings: tuple[HelperWarning, ...] = ()


type ResultSink = Callable[[ResultDelivery], Awaitable[ResultAcknowledgement]]


@dataclass(frozen=True)
class RecoveryOrigin:
    """Associate recovered output with an existing attempt and its known input values."""

    identity: AttemptIdentity
    record: dict[str, Any] | None = None
    client_metadata: dict[str, Any] | None = None


@dataclass(frozen=True)
class RecoveryResult:
    result: ProviderResult
    acknowledgement: ResultAcknowledgement | None = None

    @property
    def receipt(self) -> ExternalReceipt | None:
        return self.result.receipt


@dataclass(frozen=True)
class TaskSpec:
    number: int
    parameters: dict[str, Any]
    seed: int | None
    label: dict[str, Any] | None


@dataclass(frozen=True)
class JobFailure:
    kind: Literal["provider", "storage", "configuration"]
    details: dict[str, Any]


@dataclass(frozen=True)
class CancellationResult:
    status: str | None = None
    failure: JobFailure | None = None


@dataclass(frozen=True)
class TaskSnapshot(TaskSpec):
    """Task state with a recorded reference for when the result and events have none."""

    status: str
    events: tuple[AttemptEvent, ...] = ()
    result: ProviderResult | None = None
    failure: JobFailure | None = None
    acknowledgement: ResultAcknowledgement | None = None
    cancellation: CancellationResult | None = None
    input_files: tuple[dict[str, Any], ...] = ()
    reference: InteractionReference | None = None


@dataclass(frozen=True)
class JobSnapshot:
    """Job state with an optional UTC ISO 8601 acceptance time."""

    job_id: str
    provider: str
    app_id: str
    status: str
    tasks: tuple[TaskSnapshot, ...]
    job: dict[str, Any] = field(default_factory=dict)
    accepted_at: str | None = None
