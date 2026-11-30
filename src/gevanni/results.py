"""Typed outcomes shared by Python callers and user interfaces."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from gevanni.auth import redact

if TYPE_CHECKING:
    from gevanni.errors import GevanniError
    from gevanni.jobs import Job


@dataclass(frozen=True)
class InteractionReference:
    """Serializable routing and operation information for one generation.

    can_cancel describes whether a cancellation operation exists, rather than
    whether the provider will accept cancellation in the generation's current state.
    """

    request_id: str | None
    model: str | None = None
    status_url: str | None = None
    cancel_url: str | None = None
    can_fetch: bool = True
    can_cancel: bool = True
    external_destination: str | None = None

    def __post_init__(self) -> None:
        if self.request_id is None:
            object.__setattr__(self, "can_fetch", False)
            object.__setattr__(self, "can_cancel", False)


@dataclass(frozen=True)
class ExternalReceipt:
    """Confirmation that a provider delivered output to an external destination."""

    destination: str
    metadata: dict[str, Any] = field(default_factory=dict)
    file_path: Path | None = None


@dataclass(frozen=True)
class Artifact:
    """One generated output, either returned in memory or saved locally."""

    mime_type: str | None
    data: bytes | None = None
    file_path: Path | None = None


@dataclass(frozen=True)
class Result:
    request_id: str | None
    status: str
    artifacts: tuple[Artifact, ...] = ()
    take: int | None = None
    reference: InteractionReference | None = None
    provider_status: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    receipt: ExternalReceipt | None = None
    iteration: int | None = None
    cell: int | None = None

    # Interpreted submission progress; excluded from provider metadata and helpers.
    submission: Literal["complete", "incomplete", "canceling"] | None = None

    def __post_init__(self) -> None:
        if self.reference is None:
            object.__setattr__(self, "reference", InteractionReference(self.request_id))


@dataclass(frozen=True)
class GenerationEvent:
    """Acceptance, completed submission or final outcome of one generation.

    Iterations are numbered from one, including run's single generation. Matrix
    events use the original cell number instead and include its standalone job.
    The job includes any automatically assigned seed. A submitted event means all
    creation requests, including uploads, succeeded. A finished event may carry
    an error, with its last known result when acceptance was already established.
    """

    kind: Literal["accepted", "submitted", "finished"]
    job: Job
    iteration: int | None = None
    cell: int | None = None
    result: Result | None = None
    error: GevanniError | None = None


GenerationObserver = Callable[[GenerationEvent], Awaitable[None] | None]


@dataclass(frozen=True)
class CellResult:
    """One submitted matrix cell; exceptions retain a None result in their position."""

    cell: int
    coords: dict[str, Any]
    result: Result | None
    job: Job | None = None


@dataclass(frozen=True)
class SkippedCell:
    """A cell whose existing output proves completion in the shared take."""

    cell: int
    take: int


@dataclass(frozen=True)
class MatrixResult:
    """Submitted cells in cell order and the cells omitted when resuming."""

    cells: tuple[CellResult, ...]
    skipped_cells: tuple[SkippedCell, ...] = ()


def _redact_matrix_result(result: MatrixResult, secrets: Iterable[str]) -> MatrixResult:
    return replace(
        result,
        cells=tuple(
            replace(
                cell,
                coords=_redact_value(cell.coords, secrets),
                result=_redact_result(cell.result, secrets) if cell.result is not None else None,
                job=cell.job.model_copy(update=_redact_value(cell.job.model_dump(), secrets))
                if cell.job is not None
                else None,
            )
            for cell in result.cells
        ),
    )


def _redact_value(value: Any, secrets: Iterable[str]) -> Any:
    if isinstance(value, str):
        return redact(value, secrets)
    if isinstance(value, dict):
        return {
            _redact_value(key, secrets): _redact_value(item, secrets) for key, item in value.items()
        }
    if isinstance(value, list | tuple):
        return type(value)(_redact_value(item, secrets) for item in value)
    return value


def _redact_reference(
    reference: InteractionReference, secrets: Iterable[str]
) -> InteractionReference:
    return replace(
        reference,
        **{
            name: _redact_value(getattr(reference, name), secrets)
            for name in ("request_id", "model", "status_url", "cancel_url", "external_destination")
        },
    )


def _redact_result(result: Result, secrets: Iterable[str]) -> Result:
    receipt = result.receipt
    if receipt is not None:
        receipt = replace(
            receipt,
            destination=redact(receipt.destination, secrets),
            metadata=_redact_value(receipt.metadata, secrets),
        )
    return replace(
        result,
        request_id=_redact_value(result.request_id, secrets),
        reference=_redact_reference(result.reference, secrets),
        provider_status=_redact_value(result.provider_status, secrets),
        metadata=_redact_value(result.metadata, secrets),
        receipt=receipt,
    )


@dataclass(frozen=True)
class ValidationResult:
    app_id: str
    status: str = "valid"
    request_id: None = None
