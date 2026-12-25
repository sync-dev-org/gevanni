"""Shared asynchronous REST requests and bounded retry timing."""

import asyncio
import math
import os
import random
import re
import ssl
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence
from contextlib import asynccontextmanager, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import UTC
from email.utils import parsedate_to_datetime
from typing import Any, Self
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
import truststore

from gevanni.core.errors import (
    HTTPErrorDetails,
    _connection_detail,
    _http_diagnostic,
    _HTTPStatusError,
    default_error_parser,
)


class _GenerationStopped(BaseException):
    """Return to the runner through provider upload retries and error translation."""


@dataclass
class _Submission:
    stop: asyncio.Event | None
    # The provider may have accepted a generation request, so a stop no longer applies.
    started: bool = False

    def before_request(self, *, generation: bool, failure: Exception | None) -> None:
        if not self.started:
            if self.stop is not None and self.stop.is_set():
                # Report why the generation itself failed, but not a preparatory request.
                raise failure if generation and failure is not None else _GenerationStopped
            self.started = generation


def _not_accepted(failure: Exception) -> bool:
    """Whether the request never reached the provider or was turned away there."""
    if isinstance(failure, _HTTPStatusError):
        if failure.details.refused_before_acceptance is not None:
            return failure.details.refused_before_acceptance
        # After accepting a generation, a gateway may still report its timeout (408),
        # a conflict with the running request (409) or its cancellation (499).
        status = failure.response.status_code
        return 400 <= status < 500 and status not in {408, 409, 499}
    return isinstance(
        failure, httpx.ConnectError | httpx.ConnectTimeout | httpx.PoolTimeout | httpx.ProxyError
    )


_submission: ContextVar[_Submission | None] = ContextVar("generation_submission", default=None)


@contextmanager
def generation_submission(stop: asyncio.Event | None):
    # Core sessions may execute more than one generation concurrently.
    submission = _Submission(stop)
    token = _submission.set(submission)
    try:
        yield submission
    finally:
        _submission.reset(token)


class BaseURL(str):
    """A provider base URL retaining the environment variable whose scheme was inferred."""

    def __new__(cls, value: str, inferred_scheme_variable: str | None = None) -> Self:
        instance = super().__new__(cls, value.rstrip("/") + "/")
        instance.inferred_scheme_variable = inferred_scheme_variable
        return instance

    @classmethod
    def from_env(cls, name: str, default: str = "", *, override: str | None = None) -> Self:
        # Preserve provenance when an already resolved setting is passed to another operation.
        value = override if override is not None else os.environ.get(name, default)
        if isinstance(value, cls):
            return value
        fix = f"Set {name} to an http:// or https:// URL with a host."
        if not value.strip():
            raise ValueError(f"{name} is required. {fix}")
        try:
            scheme = urlsplit(value).scheme
            # A bare host:port is an authority, although urlsplit reads the host as a scheme.
            host_port = re.match(r"^[^/?#:@]+:[0-9]+(?:[/?#]|$)", value)
            inferred = not scheme or bool(host_port)
            url = "https://" + value if inferred else value
            parsed = urlsplit(url)
            valid = (
                parsed.scheme in {"http", "https"}
                and bool(parsed.hostname)
                and not any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in value)
                and "\\" not in value
            )
            # These parsers reject malformed IPv6, invalid ports and invalid URL encodings.
            _ = parsed.port
            httpx.URL(url)
        except (ValueError, httpx.InvalidURL):
            valid = False
        if not valid:
            # Never interpolate an endpoint: it can contain passwords or query credentials.
            raise ValueError(f"{name} must be a valid HTTP or HTTPS URL. {fix}") from None
        return cls(url, name if inferred else None)

    def with_host_prefix(self, prefix: str) -> Self:
        url = httpx.URL(self)
        return type(self)(str(url.copy_with(host=prefix + url.host)), self.inferred_scheme_variable)


@dataclass(frozen=True)
class RetryPolicy:
    attempts: int = 3
    delay: float = 1.0
    deadline: float = 300.0
    jitter: float = 0.25
    # How long one retryable attempt may go without connecting or receiving data.
    # Three silent attempts and their waits fit within the deadline.
    attempt_timeout: float = 60.0

    def __post_init__(self) -> None:
        if (
            self.attempts < 1
            or not all(
                math.isfinite(value)
                for value in (self.delay, self.deadline, self.jitter, self.attempt_timeout)
            )
            or self.delay < 0
            or self.deadline <= 0
            or self.jitter < 0
            or self.attempt_timeout <= 0
        ):
            raise ValueError("Retry attempts and time limits must be positive; delays nonnegative")


@dataclass
class _DownloadBudget:
    deadline: float
    remaining: int


def _strong_etag(headers: httpx.Headers) -> bytes | None:
    # RFC 9110 §8.8.3: a comma can be part of the opaque tag. Check field lines
    # before HTTPX joins them, and preserve the original octets for If-Range.
    tags = [v.strip(b" \t") for k, v in headers.raw if k.lower() == b"etag"]
    if len(tags) == 1 and re.fullmatch(rb'"[\x21\x23-\x7e\x80-\xff]*"', tags[0]):
        return tags[0]
    return None


@dataclass
class _Download:
    """The representation and prefix already delivered during one artifact read."""

    url: str
    sent: int = 0
    size: int | None = None
    etag: bytes | None = None

    def request_headers(self) -> dict[bytes, bytes] | None:
        headers = {b"Accept-Encoding": b"identity"}
        if self.sent:
            if self.etag is None or (self.size is not None and self.sent >= self.size):
                return None
            headers[b"Range"] = f"bytes={self.sent}-".encode("ascii")
            headers[b"If-Range"] = self.etag
        return headers

    def accept(self, response: httpx.Response) -> Self:
        """Check the response before reading any of its body (RFC 9110 §15.3.7.3)."""
        headers = response.headers
        url = str(response.url)
        identity = headers.get("Content-Encoding", "identity").strip(" \t").lower() == "identity"
        etag = _strong_etag(headers) if identity else None
        length = headers.get("Content-Length", "").strip(" \t")
        try:
            count = int(length) if identity and length.isascii() and length.isdecimal() else None
        except ValueError:
            raise _http_diagnostic(
                httpx.ReadError, "Invalid artifact length", request=response.request
            ) from None

        if not self.sent and response.status_code == 200:
            # Before delivery even the length and tag may change on a full retry.
            return type(self)(url, size=count, etag=etag)

        if (
            self.sent
            and response.status_code == 206
            and url == self.url
            and etag is not None
            and etag == self.etag
            and not any(
                value.partition(";")[0].strip().lower() == "multipart/byteranges"
                for value in headers.get_list("Content-Type")
            )
        ):
            first, last, size = _content_range(response)
            if (
                first == self.sent < size == last + 1
                and self.size in (None, size)
                and ("Content-Length" not in headers or count == size - first)
            ):
                return type(self)(url, self.sent, size, etag)
        raise _http_diagnostic(
            httpx.ReadError, "Unexpected artifact response", request=response.request
        )


def _content_range(response: httpx.Response) -> tuple[int, int, int]:
    # A second field joins with a comma and cannot match the single byte range.
    bounds = re.fullmatch(
        r"bytes ([0-9]+)-([0-9]+)/([0-9]+)",
        response.headers.get("Content-Range", "").strip(" \t"),
        re.IGNORECASE | re.ASCII,
    )
    if bounds:
        try:
            first, last, size = map(int, bounds.groups())
            return first, last, size
        except ValueError:
            # A decimal field may exceed Python's integer conversion limit.
            pass
    raise _http_diagnostic(httpx.ReadError, "Invalid artifact range", request=response.request)


class RestClient:
    def __init__(
        self,
        base_url: str,
        *,
        headers: Mapping[str, str] | None = None,
        headers_provider: Callable[[str, str], Awaitable[Mapping[str, str]]] | None = None,
        error_parser: Callable[
            [int, Any, Mapping[str, str]], HTTPErrorDetails
        ] = default_error_parser,
        idempotency_header: str | None = None,
        timeout: float = 300.0,
        transport: httpx.AsyncBaseTransport | None = None,
        retry_policy: RetryPolicy = RetryPolicy(),
        sleep: Callable[[float], Awaitable[None]] | None = None,
        random: Callable[[], float] = random.random,
        clock: Callable[[], float] = time.monotonic,
        wall_clock: Callable[[], float] = time.time,
    ) -> None:
        self._headers = dict(headers or {})
        self._headers_provider = headers_provider
        self._error_parser = error_parser
        self._idempotency_header = idempotency_header
        self._retry_policy = retry_policy
        # HTTPX writes a buffered body in one piece, so a shorter write limit would
        # cut off slow uploads. Connecting and each read are bounded per attempt.
        self._attempt_timeout = httpx.Timeout(
            timeout, connect=retry_policy.attempt_timeout, read=retry_policy.attempt_timeout
        ).as_dict()
        self._sleep = sleep if sleep is not None else asyncio.sleep
        self._random = random
        self._clock = clock
        self._wall_clock = wall_clock
        self._inferred_scheme_variable = (
            base_url.inferred_scheme_variable if isinstance(base_url, BaseURL) else None
        )
        # Corporate networks often re-sign TLS with a root that only the OS store trusts.
        self._client = httpx.AsyncClient(
            base_url=base_url,
            timeout=timeout,
            transport=transport,
            verify=truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT),
        )

    async def __aenter__(self) -> Self:
        await self._client.__aenter__()
        return self

    async def __aexit__(self, *args: Any) -> None:
        await self._client.__aexit__(*args)

    def _provider_origin(self, url: httpx.URL) -> bool:
        base = self._client.base_url
        return (url.scheme, url.host, url.port) == (base.scheme, base.host, base.port)

    async def _request_headers(
        self, method: str, url: httpx.URL, authenticated: bool
    ) -> Mapping[str, str]:
        if not authenticated or not self._provider_origin(url):
            return {}
        if self._headers_provider is not None:
            return await self._headers_provider(method, str(url))
        return self._headers

    def _retry_after(self, response: httpx.Response) -> float:
        value = response.headers.get("Retry-After", "")
        try:
            seconds = float(value)
        except ValueError:
            try:
                date = parsedate_to_datetime(value)
                if date.tzinfo is None:
                    date = date.replace(tzinfo=UTC)
                seconds = date.timestamp() - self._wall_clock()
            except (ValueError, TypeError, OverflowError):
                return 0.0
        return max(0.0, seconds) if math.isfinite(seconds) else 0.0

    def _retry_delay(self, error: Exception, attempt: int, minimum_delay: float = 0.0) -> float:
        lower_bound = max(self._retry_policy.delay * 2**attempt, minimum_delay)
        if isinstance(error, _HTTPStatusError):
            lower_bound = max(lower_bound, self._retry_after(error.response))
            retry_after = error.details.retry_after
            if retry_after is not None and math.isfinite(retry_after):
                lower_bound = max(lower_bound, retry_after)
        return lower_bound + self._random() * self._retry_policy.jitter

    async def _wait_for_retry(
        self,
        failure: Exception,
        deadline: float,
        *,
        budget: _DownloadBudget | None,
        attempt: int = 0,
        minimum_delay: float = 0.0,
    ) -> None:
        if budget is not None:
            if not budget.remaining:
                raise failure
            attempt = self._retry_policy.attempts - budget.remaining - 1
        delay = self._retry_delay(failure, attempt, minimum_delay)
        if delay >= deadline - self._clock():
            raise failure
        await self._sleep(delay)

    async def _send_with_retries(
        self,
        template: httpx.Request,
        *,
        retry: bool,
        authenticated: bool,
        streaming: bool,
        deadline: float,
        budget: _DownloadBudget | None,
        generation: bool,
        stream_request: bool,
        retry_min_delay: float,
    ) -> httpx.Response:
        attempts = self._retry_policy.attempts if retry else 1
        submission = _submission.get()
        failure = None
        for attempt in range(attempts):
            remaining = deadline - self._clock()
            if remaining <= 0:
                raise _http_diagnostic(
                    httpx.TimeoutException, "HTTP request deadline exceeded", request=template
                )
            if budget is not None:
                if budget.remaining == 0:
                    raise _http_diagnostic(
                        httpx.RequestError, "Artifact request limit exceeded", request=template
                    )
                budget.remaining -= 1
            body = {"stream": template.stream} if stream_request else {"content": template.content}
            request = httpx.Request(
                template.method,
                template.url,
                headers=template.headers,
                extensions=template.extensions,
                **body,
            )
            provided = await self._request_headers(request.method, request.url, authenticated)
            injected = set()
            for name, value in provided.items():
                if name not in template.headers:
                    request.headers[name] = value
                    injected.add(name.lower())
            if submission:
                started = submission.started
                submission.before_request(generation=generation, failure=failure)
            response = None
            last = attempt + 1 == attempts
            try:
                response = await self._client.send(
                    request, stream=streaming, follow_redirects=False
                )
                if response.is_success or response.has_redirect_location:
                    # HTTPX prepares method/body/Host changes. Refresh injected credentials
                    # on provider hops and strip even caller overrides on external hops.
                    if response.next_request is not None:
                        for name in provided:
                            if name.lower() in injected or not self._provider_origin(
                                response.next_request.url
                            ):
                                response.next_request.headers.pop(name, None)
                    return response
                await response.aread()
                try:
                    body = response.json()
                except ValueError:
                    body = None
                details = self._error_parser(response.status_code, body, response.headers)
                failure = _HTTPStatusError(response, details)
                last = last or not details.retryable
            except httpx.TransportError as error:
                failure = error
            finally:
                if response is not None and not response.is_success:
                    await response.aclose()
            if submission and _not_accepted(failure):
                # Sending this again would start a new generation. An earlier attempt
                # which may have been accepted still needs its ID recovered.
                submission.started = started
            if last:
                raise failure
            await self._wait_for_retry(
                failure, deadline, budget=budget, attempt=attempt, minimum_delay=retry_min_delay
            )
        raise AssertionError("Unreachable retry state")

    @asynccontextmanager
    async def _response(
        self,
        method: str,
        path: str,
        *,
        streaming: bool,
        retry: bool,
        authenticated: bool,
        create: bool,
        generation: bool = False,
        budget: _DownloadBudget | None = None,
        stream_request: bool = False,
        retry_min_delay: float = 0.0,
        follow_redirects: bool = True,
        **kwargs: Any,
    ) -> AsyncIterator[httpx.Response]:
        deadline = budget.deadline if budget else self._clock() + self._retry_policy.deadline
        response = None
        request = self._client.build_request(method, path, **kwargs)
        can_create_retry = create and self._idempotency_header is not None and not stream_request
        if can_create_retry:
            request.headers[self._idempotency_header] = str(uuid4())
        # Encode once, including the multipart boundary and file contents. Retries
        # replay these bytes rather than consuming an input file a second time.
        timeout = asyncio.timeout(max(0, deadline - self._clock()))
        try:
            async with timeout:
                if not stream_request:
                    await request.aread()
                history = []
                while True:
                    can_retry = not stream_request and (
                        can_create_retry
                        if create
                        else retry and request.method in {"GET", "HEAD", "OPTIONS", "PUT", "DELETE"}
                    )
                    if can_retry and not create:
                        # A creation may stay silent until a synchronous generation ends.
                        request.extensions["timeout"] = self._attempt_timeout
                    response = await self._send_with_retries(
                        request,
                        retry=can_retry,
                        authenticated=authenticated,
                        streaming=streaming,
                        deadline=deadline,
                        budget=budget,
                        generation=generation,
                        stream_request=stream_request,
                        retry_min_delay=retry_min_delay,
                    )
                    response.history = list(history)
                    if response.next_request is None:
                        break
                    next_request = response.next_request
                    if not follow_redirects or stream_request:
                        raise _http_diagnostic(
                            httpx.RequestError,
                            "Unexpected HTTP redirect",
                            request=response.request,
                        )
                    if create and not can_create_retry and next_request.method == request.method:
                        raise _http_diagnostic(
                            httpx.RequestError,
                            "A creation redirect requires a declared idempotency header",
                            request=response.request,
                        )
                    if len(history) >= self._client.max_redirects:
                        raise _http_diagnostic(
                            httpx.TooManyRedirects, "Too many redirects", request=response.request
                        )
                    history.append(response)
                    # A 303 GET is a separate status request. Retrying it must not
                    # replay the creation POST which has already been accepted.
                    if next_request.method != request.method and next_request.method in {
                        "GET",
                        "HEAD",
                    }:
                        create = False
                        can_create_retry = False
                        retry = True
                    request = next_request
                    await request.aread()
                    await response.aclose()
                if budget is not None:
                    # HTTPX times individual reads. A yielded chunk belongs to the caller.
                    timeout.reschedule(None)
                yield response
        except (httpx.ConnectError, httpx.ConnectTimeout) as error:
            if self._inferred_scheme_variable and self._provider_origin(request.url):
                raise _http_diagnostic(
                    type(error),
                    f"{_connection_detail(error)}. If this endpoint uses HTTP, set "
                    f"{self._inferred_scheme_variable} to a URL starting with http://.",
                    request=error.request,
                ) from None
            raise
        except TimeoutError:
            if not timeout.expired():
                raise
            raise _http_diagnostic(
                httpx.TimeoutException, "HTTP request deadline exceeded", request=request
            ) from None
        finally:
            if response is not None:
                await response.aclose()

    async def request(
        self,
        method: str,
        path: str,
        *,
        json: Any = None,
        data: Mapping[str, Any] | None = None,
        files: Any = None,
        content: bytes | None = None,
        params: Mapping[str, Any] | Sequence[tuple[str, Any]] | None = None,
        headers: Mapping[str, str] | None = None,
        retry: bool = False,
        authenticated: bool = True,
        create: bool = False,
        generation: bool = False,
        stream_request: bool = False,
        retry_min_delay: float = 0.0,
        follow_redirects: bool = True,
    ) -> httpx.Response:
        """Send one request, optionally streaming a body that cannot be replayed."""
        async with self._response(
            method,
            path,
            streaming=False,
            json=json,
            data=data,
            files=files,
            content=content,
            params=params,
            headers=headers,
            retry=retry,
            authenticated=authenticated,
            create=create,
            generation=generation,
            stream_request=stream_request,
            retry_min_delay=retry_min_delay,
            follow_redirects=follow_redirects,
        ) as response:
            return response

    @asynccontextmanager
    async def stream(
        self,
        method: str,
        path: str,
        *,
        json: Any = None,
        data: Mapping[str, Any] | None = None,
        files: Any = None,
        content: bytes | None = None,
        params: Mapping[str, Any] | Sequence[tuple[str, Any]] | None = None,
        headers: Mapping[str, str] | None = None,
        retry: bool = False,
        authenticated: bool = True,
        create: bool = False,
        generation: bool = False,
    ) -> AsyncIterator[httpx.Response]:
        """Retry before yielding a response; never restart a consumed stream."""
        async with self._response(
            method,
            path,
            streaming=True,
            json=json,
            data=data,
            files=files,
            content=content,
            params=params,
            headers=headers,
            retry=retry,
            authenticated=authenticated,
            create=create,
            generation=generation,
        ) as response:
            yield response

    async def download_chunks(
        self, url: str, *, authenticated: bool = False
    ) -> AsyncIterator[bytes]:
        """Read one output, resuming a partial body only with a matching strong validator."""
        download = _Download(url)
        headers = download.request_headers()
        budget = _DownloadBudget(
            self._clock() + self._retry_policy.deadline, self._retry_policy.attempts
        )
        while True:
            async with self._response(
                "GET",
                download.url,
                headers=headers,
                streaming=True,
                retry=True,
                authenticated=authenticated,
                create=False,
                budget=budget,
            ) as response:
                download = download.accept(response)
                chunks = response.aiter_bytes()
                while True:
                    try:
                        chunk = await anext(chunks, None)
                        if chunk is None:
                            if download.size in (None, download.sent):
                                return
                            raise _http_diagnostic(
                                httpx.ReadError,
                                "Incomplete artifact response",
                                request=response.request,
                            )
                        end = download.sent + len(chunk)
                        # A declared range does not frame the body. Verify EOF before
                        # handing over the last chunk, while we can still retry it.
                        final = end == download.size
                        if final:
                            excess = await anext(chunks, None) is not None
                        else:
                            excess = download.size is not None and end > download.size
                    except httpx.TransportError as error:
                        headers = download.request_headers()
                        if headers is None:
                            raise
                        failure = error
                        break
                    if excess:
                        raise _http_diagnostic(
                            httpx.ReadError, "Excess artifact data", request=response.request
                        )
                    download.sent = end
                    yield chunk
                    if final:
                        return
                    # The deadline bounds recovery without data, not a steady transfer
                    # or the time the caller spent on the chunk.
                    budget.deadline = self._clock() + self._retry_policy.deadline
            await self._wait_for_retry(failure, budget.deadline, budget=budget)
