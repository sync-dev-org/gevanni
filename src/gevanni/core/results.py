"""Typed outcomes shared by Python callers and user interfaces."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, aclosing
from dataclasses import dataclass, field
from typing import Any, Literal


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
    deployment_id: str | None = None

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
    """One generated output with its provider format information."""

    mime_type: str | None
    _source: bytes | Callable[[], AbstractAsyncContextManager[AsyncIterator[bytes]]] = field(
        repr=False
    )
    extension_hint: str | None = None

    def open(self) -> AbstractAsyncContextManager[AsyncIterator[bytes]]:
        """Open the output for reading. Read remote outputs within the generating session."""
        if isinstance(self._source, bytes):
            return aclosing(self._inline_chunks(self._source))
        return self._source()

    @staticmethod
    async def _inline_chunks(data: bytes) -> AsyncIterator[bytes]:
        for offset in range(0, len(data), 64 * 1024):
            yield data[offset : offset + 64 * 1024]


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
class ValidationResult:
    app_id: str
    status: str = "valid"
    request_id: None = None
