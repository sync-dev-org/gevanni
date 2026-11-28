"""Structured, secret-safe exceptions for library callers."""

from collections.abc import Iterable
from dataclasses import dataclass

import httpx
from pydantic import ValidationError

from gevanni.auth import redact
from gevanni.results import Result


class GevanniError(Exception):
    """A local operation or authentication failure."""


@dataclass(frozen=True)
class ValidationIssue:
    location: tuple[str | int, ...] | None
    message: str


class JobValidationError(GevanniError, ValueError):
    def __init__(self, issues: tuple[ValidationIssue, ...]) -> None:
        super().__init__("Job validation failed")
        self.issues = issues


class APIError(GevanniError):
    def __init__(self, status_code: int, code: str | int | None, message: str | None) -> None:
        super().__init__(f"API request failed (HTTP {status_code})")
        self.status_code = status_code
        self.code = code
        self.message = message


class TransportError(GevanniError):
    def __init__(self, kind: str) -> None:
        super().__init__(f"API request failed ({kind})")
        self.kind = kind


class AcceptedInteractionError(GevanniError, RuntimeError):
    def __init__(self, request_id: str | None, status: str, cause: Exception) -> None:
        super().__init__("An accepted interaction could not be processed")
        self.request_id = request_id
        self.status = status
        self.result = Result(request_id=request_id, status=status)
        self.cause = cause


def validation_error(error: Exception, secrets: Iterable[str] = ()) -> JobValidationError:
    if isinstance(error, ValidationError):
        issues = tuple(
            ValidationIssue(
                tuple(
                    redact(part, secrets) if isinstance(part, str) else part for part in item["loc"]
                ),
                redact(item["msg"], secrets),
            )
            for item in error.errors(include_input=False, include_url=False)
        )
    elif isinstance(error, JobValidationError):
        issues = tuple(
            ValidationIssue(
                tuple(
                    redact(part, secrets) if isinstance(part, str) else part
                    for part in item.location
                )
                if item.location is not None
                else None,
                redact(item.message, secrets),
            )
            for item in error.issues
        )
    else:
        issues = (ValidationIssue(None, redact(str(error), secrets)),)
    return JobValidationError(issues)


def public_error(error: Exception, secrets: Iterable[str]) -> GevanniError:
    """Keep structured facts while excluding credentials from exception messages and causes."""
    if isinstance(error, AcceptedInteractionError):
        return AcceptedInteractionError(
            redact(error.request_id, secrets) if error.request_id is not None else None,
            redact(error.status, secrets),
            public_error(error.cause, secrets),
        )
    if isinstance(error, ValidationError | JobValidationError):
        return validation_error(error, secrets)
    if isinstance(error, httpx.HTTPStatusError):
        try:
            payload = error.response.json()
        except ValueError:
            payload = None
        details = payload.get("error") if isinstance(payload, dict) else None
        details = details if isinstance(details, dict) else {}
        code = details.get("code")
        if type(code) not in (str, int) or code == "":
            code = None
        elif isinstance(code, str):
            code = redact(code, secrets)
        message = details.get("message")
        message = redact(message, secrets) if isinstance(message, str) and message else None
        return APIError(error.response.status_code, code, message)
    if isinstance(error, httpx.RequestError):
        return TransportError(type(error).__name__)
    return GevanniError(redact(str(error), secrets))
