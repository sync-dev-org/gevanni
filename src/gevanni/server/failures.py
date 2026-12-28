"""Secret-safe, typed provider failures for REST clients."""

from pathlib import Path
from typing import Any, Literal

from gevanni.core import (
    AcceptedInteractionError,
    APIError,
    JobValidationError,
    OperationNotSupportedError,
    TransportError,
)

CAPACITY_EXCEEDED_MESSAGE = "The server file cache is full."


class RecordWriteError(Exception):
    """A record could not be persisted; provider state remains independent."""


class ProviderConfigurationError(Exception):
    """The configuration source failed or supplied unusable settings."""

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason


class CacheInUseError(RuntimeError):
    """Another server holds the cache directory."""

    def __init__(self, directory: Path) -> None:
        super().__init__(
            f"Another gevanni server is using the cache directory {directory}. Use that server, "
            "stop it first, or choose a different --root or --cache-dir."
        )


class ResultDeliveryError(Exception):
    """The destination did not confirm complete receipt of a result."""

    def __init__(self, message: str, *, reason: Literal["capacity_exceeded"] | None = None) -> None:
        if reason not in (None, "capacity_exceeded"):
            raise ValueError("Unknown result delivery failure reason")
        super().__init__(message)
        self.reason = reason


def error_payload(error: Exception) -> dict[str, Any]:
    """Retain library failure distinctions without serializing requests or raw exceptions."""
    payload = _typed_payload(error)
    if getattr(error, "generation_not_accepted", False):
        payload["generation_not_accepted"] = True
    return payload


def _typed_payload(error: Exception) -> dict[str, Any]:
    if isinstance(error, AcceptedInteractionError):
        return {
            "type": "accepted_interaction",
            "message": str(error),
            "status": error.status,
            "request_id": error.request_id,
            "cause": error_payload(error.cause),
        }
    if isinstance(error, APIError):
        return {
            "type": "api_error",
            "status_code": error.status_code,
            "code": error.code,
            "message": error.message,
            "request_id": error.request_id,
            "retryable": error.retryable,
            "retry_after": error.retry_after,
        }
    if isinstance(error, JobValidationError):
        issues = []
        for issue in error.issues:
            entry = {"location": issue.location, "message": issue.message}
            if issue.rule_kind is not None:
                entry["rule_kind"] = issue.rule_kind
            issues.append(entry)
        return {"type": "job_validation", "issues": issues}
    if isinstance(error, OperationNotSupportedError):
        return {
            "type": "operation_not_supported",
            "operation": error.operation,
            "message": str(error),
        }
    if isinstance(error, TransportError):
        return {"type": "transport_error", "kind": error.kind, "message": str(error)}
    return {"type": "generation_error", "message": str(error)}
