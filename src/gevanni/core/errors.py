"""Structured, secret-safe exceptions for library callers."""

import json
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import httpx
from pydantic import ValidationError

from gevanni.core.redaction import redact
from gevanni.core.results import (
    ExternalReceipt,
    InteractionReference,
    Result,
    redact_reference,
    redact_result,
)


class GevanniError(Exception):
    """A provider operation, validation or authentication failure."""

    pass


@dataclass(frozen=True)
class ValidationIssue:
    location: tuple[str | int, ...] | None
    message: str


class FieldRuleError(ValueError):
    """A rule gevanni writes over job fields failed.

    The rule names each field it concerns once, as a name or as a path below the
    validated model. The message is the template filled with those fields' names:
    `{0}`, `{1}` and so on name one field, `{all_fields}` lists every field with
    "and", and `{any_field}` lists them with "or". Named placeholders take the other
    values. `validation_error` reports the message at each field's location.
    """

    def __init__(
        self, template: str, *fields: str | tuple[str | int, ...], **values: object
    ) -> None:
        self.fields = tuple(field if isinstance(field, tuple) else (field,) for field in fields)
        names = [_field_name(field) for field in self.fields]
        super().__init__(
            template.format(
                *names,
                all_fields=_listing(names, "and"),
                any_field=_listing(names, "or"),
                **values,
            )
        )

    @classmethod
    def conflict(cls, first: str, second: str) -> "FieldRuleError":
        """Two fields that hold values and cannot both be used."""
        return cls("{0} cannot be combined with {1}. Leave {0} or {1} empty.", first, second)

    @classmethod
    def requires(cls, field: str, required: str) -> "FieldRuleError":
        """A field whose value needs a value in another field."""
        return cls("{0} requires {1}. Write a value in {1}, or leave {0} empty.", field, required)

    @classmethod
    def one_of(cls, *fields: str | tuple[str | int, ...]) -> "FieldRuleError":
        """Fields of which at least one needs a value."""
        return cls("{any_field} is required. Write a value in one of them.", *fields)

    @classmethod
    def exactly_one_of(cls, *fields: str | tuple[str | int, ...]) -> "FieldRuleError":
        """Fields of which exactly one needs a value."""
        return cls(
            "Exactly one of {all_fields} must have a value. "
            "Write a value in one of them and leave the others empty.",
            *fields,
        )

    @classmethod
    def together(cls, *fields: str | tuple[str | int, ...]) -> "FieldRuleError":
        """Fields that need values all together or not at all."""
        return cls(
            "{all_fields} must be given together. "
            "Write a value in each of them, or leave them all empty.",
            *fields,
        )


def reject_repeats(
    field: str | tuple[str | int, ...], values: Sequence[object], item: str | None = None
) -> None:
    """Reject the first value that repeats in a list whose values must differ.

    `values` are the list's entries, or the `item` field of each entry. Both the first
    entry and the repeat are named, so the job shows the failure on each of them.
    """
    base = field if isinstance(field, tuple) else (field,)
    first_seen: dict[tuple[type, object], int] = {}
    for index, value in enumerate(values):
        first = first_seen.setdefault((type(value), value), index)
        if first == index:
            continue
        fix = (
            "Change {1} to another value."
            if item is not None
            else "Remove {1}, or change it to another value."
        )
        raise FieldRuleError(
            "{0} and {1} are both {value}, but each value may appear only once. " + fix,
            (*base, first, *([item] if item is not None else [])),
            (*base, index, *([item] if item is not None else [])),
            value=json.dumps(value, ensure_ascii=False),
        )


def _field_name(path: tuple[str | int, ...]) -> str:
    """Write a field path as the job JSON names it: `elements[0].video_url`."""
    name = ""
    for part in path:
        name += f"[{part}]" if isinstance(part, int) else f".{part}" if name else part
    return name


def _listing(names: list[str], conjunction: str) -> str:
    if len(names) < 3:
        return f" {conjunction} ".join(names)
    return f"{', '.join(names[:-1])}, {conjunction} {names[-1]}"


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
    def __init__(self, kind: str, detail: str | None = None) -> None:
        reason = f"{kind}: {detail}" if detail else kind
        super().__init__(f"API request failed ({reason})")
        self.kind = kind
        self.detail = detail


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


# The validation library's words before a rule's own sentence.
_LIBRARY_PREFIXES = {"value_error": "Value error, ", "assertion_error": "Assertion failed, "}


def _location(
    parts: Iterable[str | int] | None, secrets: Iterable[str]
) -> tuple[str | int, ...] | None:
    """A failure that names no field has no location, whichever check raised it."""
    location = tuple(
        redact(part, secrets) if isinstance(part, str) else part for part in parts or ()
    )
    return location or None


def _library_issues(item: Any, secrets: Iterable[str]) -> Iterator[ValidationIssue]:
    cause = item.get("ctx", {}).get("error")
    if isinstance(cause, FieldRuleError):
        message = redact(str(cause), secrets)
        for field in cause.fields:
            yield ValidationIssue(_location((*item["loc"], *field), secrets), message)
        return
    message = item["msg"].removeprefix(_LIBRARY_PREFIXES.get(item["type"], ""))
    yield ValidationIssue(_location(item["loc"], secrets), redact(message, secrets))


def validation_error(error: Exception, secrets: Iterable[str] = ()) -> JobValidationError:
    if isinstance(error, ValidationError):
        issues = tuple(
            issue
            for item in error.errors(include_input=False, include_url=False)
            for issue in _library_issues(item, secrets)
        )
    elif isinstance(error, JobValidationError):
        issues = tuple(
            ValidationIssue(_location(item.location, secrets), redact(item.message, secrets))
            for item in error.issues
        )
    else:
        issues = (ValidationIssue(None, redact(str(error), secrets)),)
    return JobValidationError(issues)


def public_error(error: Exception, secrets: Iterable[str]) -> GevanniError:
    """Keep structured facts while excluding credentials from exception messages and causes."""
    return _public_error(error, secrets)


def _public_error(error: Exception, secrets: Iterable[str]) -> GevanniError:
    if isinstance(error, AcceptedInteractionError):
        result = redact_result(error.result, secrets)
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
            error.operation, redact_reference(error.reference, secrets)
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
        detail = redact(error.detail, secrets) if error.detail else None
        return TransportError(redact(error.kind, secrets), detail)
    if isinstance(error, httpx.RequestError):
        return TransportError(type(error).__name__, redact(str(error), secrets) or None)
    return GevanniError(redact(str(error), secrets))
