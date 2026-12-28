"""Structured, secret-safe exceptions for library callers."""

import json
from collections.abc import Iterator, Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass, replace
from ssl import SSLCertVerificationError
from typing import Any

import httpx
from pydantic import ValidationError

from gevanni.core.results import ExternalReceipt, InteractionReference, Result


class GevanniError(Exception):
    """A provider operation, validation or authentication failure.

    `generation_not_accepted` is true only when a run failed and the provider is known
    not to have accepted its generation. False leaves the acceptance unknown.
    """

    generation_not_accepted: bool = False


@dataclass(frozen=True)
class ValidationIssue:
    location: tuple[str | int, ...] | None
    message: str
    rule_kind: str | None = None


class FieldRuleError(ValueError):
    """A rule gevanni writes over job fields failed.

    The rule names each field it concerns once, as a name or as a path below the
    validated model. The message is the template filled with those fields' names:
    `{0}`, `{1}` and so on name one field, `{all_fields}` lists every field with
    "and", and `{any_field}` lists them with "or". Named placeholders take the other
    values. `validation_error` reports the message at each field's location.
    """

    def __init__(
        self,
        template: str,
        *fields: str | tuple[str | int, ...],
        rule_kind: str | None = None,
        **values: object,
    ) -> None:
        self.fields = tuple(field if isinstance(field, tuple) else (field,) for field in fields)
        self.rule_kind = rule_kind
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
        return cls(
            "{0} cannot be combined with {1}. Leave {0} or {1} empty.",
            first,
            second,
            rule_kind="conflict",
        )

    @classmethod
    def requires(cls, field: str, required: str) -> "FieldRuleError":
        """A field whose value needs a value in another field."""
        return cls(
            "{0} requires {1}. Write a value in {1}, or leave {0} empty.",
            field,
            required,
            rule_kind="requires",
        )

    @classmethod
    def one_of(cls, *fields: str | tuple[str | int, ...]) -> "FieldRuleError":
        """Fields of which at least one needs a value."""
        return cls(
            "{any_field} is required. Write a value in one of them.",
            *fields,
            rule_kind="at_least_one_of",
        )

    @classmethod
    def exactly_one_of(cls, *fields: str | tuple[str | int, ...]) -> "FieldRuleError":
        """Fields of which exactly one needs a value."""
        return cls(
            "Exactly one of {all_fields} must have a value. "
            "Write a value in one of them and leave the others empty.",
            *fields,
            rule_kind="exactly_one_of",
        )

    @classmethod
    def together(cls, *fields: str | tuple[str | int, ...]) -> "FieldRuleError":
        """Fields that need values all together or not at all."""
        return cls(
            "{all_fields} must be given together. "
            "Write a value in each of them, or leave them all empty.",
            *fields,
            rule_kind="all_or_none",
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
    # Whether the provider's documents place this response before it accepts a generation.
    # False also covers a response that may follow one. None leaves it to the status.
    refused_before_acceptance: bool | None = None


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
        message: str = "An accepted interaction could not be processed",
    ) -> None:
        super().__init__(message)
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


def _library_issues(item: Any) -> Iterator[ValidationIssue]:
    location = tuple(item["loc"])
    cause = item.get("ctx", {}).get("error")
    if isinstance(cause, FieldRuleError):
        for field in cause.fields:
            yield ValidationIssue((*location, *field), str(cause), rule_kind=cause.rule_kind)
        return
    message = item["msg"].removeprefix(_LIBRARY_PREFIXES.get(item["type"], ""))
    yield ValidationIssue(location or None, message)


def validation_error(error: Exception) -> JobValidationError:
    if isinstance(error, ValidationError):
        issues = tuple(
            issue
            for item in error.errors(include_input=False, include_url=False)
            for issue in _library_issues(item)
        )
    elif isinstance(error, JobValidationError):
        issues = tuple(replace(item, location=item.location or None) for item in error.issues)
    else:
        issues = (ValidationIssue(None, str(error)),)
    return JobValidationError(issues)


def _http_diagnostic(kind: type[httpx.RequestError], detail: str, *, request: httpx.Request):
    """Attach a gevanni-authored diagnostic to a typed HTTP failure."""
    error = kind(detail, request=request)
    error._gevanni_detail = detail
    return error


def _connection_detail(error: httpx.ConnectError | httpx.ConnectTimeout) -> str:
    if isinstance(error, httpx.ConnectTimeout):
        return "Connection timed out"
    cause = error.__cause__
    while cause is not None:
        if isinstance(cause, SSLCertVerificationError):
            return "Certificate verification failed"
        cause = cause.__cause__
    return "Connection failed"


def _operation_error(error: Exception) -> GevanniError:
    """Present a typed failure, keeping whether its generation is known not to be accepted."""
    failure = _typed_error(error)
    failure.generation_not_accepted = getattr(error, "generation_not_accepted", False)
    return failure


def _typed_error(error: Exception) -> GevanniError:
    """Present typed operation failures without carrying raw HTTP requests or responses."""
    if isinstance(error, AcceptedInteractionError):
        result = error.result
        return AcceptedInteractionError(
            result.request_id,
            error.status,
            _typed_error(error.cause),
            reference=result.reference,
            provider_status=result.provider_status,
            metadata=deepcopy(result.metadata),
            receipt=deepcopy(result.receipt),
            message=str(error),
        )
    if isinstance(error, OperationNotSupportedError):
        return OperationNotSupportedError(error.operation, error.reference)
    if isinstance(error, InteractionReferenceRequiredError):
        return InteractionReferenceRequiredError(error.request_id)
    if isinstance(error, ValidationError | JobValidationError):
        return validation_error(error)
    if isinstance(error, APIError):
        return APIError(
            error.status_code,
            error.code,
            error.message,
            request_id=error.request_id,
            retryable=error.retryable,
            retry_after=error.retry_after,
        )
    if isinstance(error, httpx.HTTPStatusError):
        details = error.details if isinstance(error, _HTTPStatusError) else HTTPErrorDetails()
        return APIError(
            error.response.status_code,
            details.code,
            details.message,
            request_id=details.request_id,
            retryable=details.retryable,
            retry_after=details.retry_after,
        )
    if isinstance(error, TransportError):
        return TransportError(error.kind, error.detail)
    if isinstance(error, httpx.RequestError):
        # Raw transport messages can contain credentials from request headers or URLs.
        detail = getattr(error, "_gevanni_detail", None)
        if detail is None and isinstance(error, httpx.ConnectError | httpx.ConnectTimeout):
            detail = _connection_detail(error)
        if isinstance(error, httpx.LocalProtocolError):
            detail = "Invalid HTTP request"
        return TransportError(type(error).__name__, detail)
    return GevanniError(str(error))
