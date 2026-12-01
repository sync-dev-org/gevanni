"""Typed outcomes shared by Python callers and user interfaces."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any, Literal

from gevanni.core.auth import redact

if TYPE_CHECKING:
    from gevanni.core.errors import GevanniError
    from gevanni.core.jobs import Job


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


@dataclass(frozen=True)
class Artifact:
    """One generated output, returned as bytes with provider format information."""

    mime_type: str | None
    data: bytes | None = None
    extension_hint: str | None = None


@dataclass(frozen=True)
class Result:
    request_id: str | None
    status: str
    artifacts: tuple[Artifact, ...] = ()
    reference: InteractionReference | None = None
    provider_status: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    receipt: ExternalReceipt | None = None

    # Interpreted submission progress; excluded from provider metadata and helpers.
    submission: Literal["complete", "incomplete", "canceling"] | None = None

    def __post_init__(self) -> None:
        if self.reference is None:
            object.__setattr__(self, "reference", InteractionReference(self.request_id))


@dataclass(frozen=True)
class GenerationEvent:
    """Acceptance, completed submission or outcome of one provider operation."""

    kind: Literal["accepted", "submitted", "finished"]
    job: Job
    result: Result | None = None
    error: GevanniError | None = None


GenerationObserver = Callable[[GenerationEvent], Awaitable[None] | None]


def redact_value(value: Any, secrets: Iterable[str]) -> Any:
    if isinstance(value, str):
        return redact(value, secrets)
    if isinstance(value, dict):
        return {
            redact_value(key, secrets): redact_value(item, secrets) for key, item in value.items()
        }
    if isinstance(value, list | tuple):
        return type(value)(redact_value(item, secrets) for item in value)
    return value


def redact_reference(
    reference: InteractionReference, secrets: Iterable[str]
) -> InteractionReference:
    return replace(
        reference,
        **{
            name: redact_value(getattr(reference, name), secrets)
            for name in ("request_id", "model", "status_url", "cancel_url", "external_destination")
        },
    )


def redact_result(result: Result, secrets: Iterable[str]) -> Result:
    receipt = result.receipt
    if receipt is not None:
        receipt = replace(
            receipt,
            destination=redact(receipt.destination, secrets),
            metadata=redact_value(receipt.metadata, secrets),
        )
    return replace(
        result,
        request_id=redact_value(result.request_id, secrets),
        reference=redact_reference(result.reference, secrets),
        provider_status=redact_value(result.provider_status, secrets),
        metadata=redact_value(result.metadata, secrets),
        receipt=receipt,
    )


@dataclass(frozen=True)
class ValidationResult:
    app_id: str
    status: str = "valid"
    request_id: None = None
