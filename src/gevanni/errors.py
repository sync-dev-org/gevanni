"""Structured, secret-safe exceptions for library callers."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from typing import Any

import httpx
from pydantic import ValidationError

from gevanni.auth import redact
from gevanni.results import (
    ExternalReceipt,
    InteractionReference,
    MatrixResult,
    Result,
    _redact_matrix_result,
    _redact_reference,
    _redact_result,
)


class GevanniError(Exception):
    """A local operation or authentication failure, optionally located within a job."""

    iteration: int | None = None
    cell: int | None = None


class GenerationBatchError(GevanniError):
    """Ordered outcomes from a run in which one or more generations raised exceptions."""

    def __init__(
        self,
        results: tuple[Result | None, ...],
        errors: tuple[GevanniError | None, ...],
        *,
        matrix_result: MatrixResult | None = None,
    ) -> None:
        super().__init__("One or more generations could not be processed")
        self.results = results
        self.errors = errors
        self.matrix_result = matrix_result


@dataclass(frozen=True)
class ValidationIssue:
    location: tuple[str | int, ...] | None
    message: str


class JobValidationError(GevanniError, ValueError):
    def __init__(self, issues: tuple[ValidationIssue, ...]) -> None:
        super().__init__("Job validation failed")
        self.issues = issues


@dataclass(frozen=True)
class HTTPErrorDetails:
    """A provider's single interpretation of an HTTP failure."""

    code: str | int | None = None
    message: str | None = None
    request_id: str | None = None
    retryable: bool = False
    retry_after: float | None = None


def default_error_parser(
    status_code: int, body: Any, headers: Mapping[str, str]
) -> HTTPErrorDetails:
    """Providers without an error format declaration retain status-based retry decisions."""
    return HTTPErrorDetails(retryable=status_code == 429 or 500 <= status_code < 600)


class _HTTPStatusError(httpx.HTTPStatusError):
    def __init__(self, response: httpx.Response, details: HTTPErrorDetails) -> None:
        super().__init__(
            f"API request failed (HTTP {response.status_code})",
            request=response.request,
            response=response,
        )
        self.details = details


class APIError(GevanniError):
    def __init__(
        self,
        status_code: int,
        code: str | int | None,
        message: str | None,
        *,
        request_id: str | None = None,
        retryable: bool = False,
        retry_after: float | None = None,
    ) -> None:
        super().__init__(f"API request failed (HTTP {status_code})")
        self.status_code = status_code
        self.code = code
        self.message = message
        self.request_id = request_id
        self.retryable = retryable
        self.retry_after = retry_after


class TransportError(GevanniError):
    def __init__(self, kind: str) -> None:
        super().__init__(f"API request failed ({kind})")
        self.kind = kind


class InteractionReferenceRequiredError(GevanniError, ValueError):
    """A bare ID cannot route this provider's operation without a model or reference."""

    def __init__(self, request_id: str) -> None:
        super().__init__("This provider requires an interaction reference or a job model")
        self.request_id = request_id


class OperationNotSupportedError(GevanniError):
    """The generation has no operation of the requested kind."""

    def __init__(self, operation: str, reference: InteractionReference) -> None:
        super().__init__(f"The {operation} operation is unavailable for this generation")
        self.operation = operation
        self.reference = reference


class AcceptedInteractionError(GevanniError, RuntimeError):
    def __init__(
        self,
        request_id: str | None,
        status: str,
        cause: Exception,
        *,
        reference: InteractionReference | None = None,
        provider_status: str | None = None,
        metadata: dict | None = None,
        receipt: ExternalReceipt | None = None,
    ) -> None:
        super().__init__("An accepted interaction could not be processed")
        self.request_id = request_id
        self.status = status
        self.result = Result(
            request_id=request_id,
            status=status,
            reference=reference,
            provider_status=provider_status,
            metadata=metadata if metadata is not None else {},
            receipt=receipt,
        )
        self.reference = self.result.reference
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
    cleaned = _public_error(error, secrets)
    cleaned.iteration = getattr(error, "iteration", None)
    cleaned.cell = getattr(error, "cell", None)
    if isinstance(cleaned, AcceptedInteractionError):
        cleaned.result = replace(cleaned.result, iteration=cleaned.iteration, cell=cleaned.cell)
    return cleaned


def _public_error(error: Exception, secrets: Iterable[str]) -> GevanniError:
    if isinstance(error, GenerationBatchError):
        return GenerationBatchError(
            tuple(
                _redact_result(result, secrets) if result is not None else None
                for result in error.results
            ),
            tuple(
                public_error(item, secrets) if item is not None else None for item in error.errors
            ),
            matrix_result=_redact_matrix_result(error.matrix_result, secrets)
            if error.matrix_result is not None
            else None,
        )
    if isinstance(error, AcceptedInteractionError):
        result = _redact_result(error.result, secrets)
        return AcceptedInteractionError(
            result.request_id,
            redact(error.status, secrets),
            public_error(error.cause, secrets),
            reference=result.reference,
            provider_status=result.provider_status,
            metadata=result.metadata,
            receipt=result.receipt,
        )
    if isinstance(error, OperationNotSupportedError):
        return OperationNotSupportedError(
            error.operation, _redact_reference(error.reference, secrets)
        )
    if isinstance(error, InteractionReferenceRequiredError):
        return InteractionReferenceRequiredError(redact(error.request_id, secrets))
    if isinstance(error, ValidationError | JobValidationError):
        return validation_error(error, secrets)
    if isinstance(error, APIError | httpx.HTTPStatusError):
        if isinstance(error, APIError):
            status_code = error.status_code
            details = HTTPErrorDetails(
                error.code, error.message, error.request_id, error.retryable, error.retry_after
            )
        else:
            status_code = error.response.status_code
            details = error.details if isinstance(error, _HTTPStatusError) else HTTPErrorDetails()
        return APIError(
            status_code,
            redact(details.code, secrets) if isinstance(details.code, str) else details.code,
            redact(details.message, secrets) if details.message is not None else None,
            request_id=redact(details.request_id, secrets)
            if details.request_id is not None
            else None,
            retryable=details.retryable,
            retry_after=details.retry_after,
        )
    if isinstance(error, TransportError):
        return TransportError(redact(error.kind, secrets))
    if isinstance(error, httpx.RequestError):
        return TransportError(type(error).__name__)
    return GevanniError(redact(str(error), secrets))
