"""Shared asynchronous REST requests and bounded retry timing."""

import asyncio
import math
import os
import random
import re
import ssl
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC
from email.utils import parsedate_to_datetime
from typing import Any, Self
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
import truststore

from gevanni.core.errors import HTTPErrorDetails, _HTTPStatusError, default_error_parser


class BaseURL(str):
    """A provider base URL retaining the environment variable whose scheme was inferred."""

    def __new__(cls, value: str, inferred_scheme_variable: str | None = None) -> Self:
        instance = super().__new__(cls, value.rstrip("/") + "/")
        instance.inferred_scheme_variable = inferred_scheme_variable
        return instance

    @classmethod
    def from_env(cls, name: str, default: str = "", *, override: str | None = None) -> Self:
        # Explicit caller settings keep their existing semantics. Preserve provenance
        # when an already resolved config is resolved again by an adapter.
        value = override if override is not None else os.environ.get(name, default)
        if isinstance(value, cls):
            return value
        if override is not None:
            return cls(value)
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

    @classmethod
    def environment_valid(cls, *names: str) -> bool:
        """Validate present endpoint variables without credentials, file I/O or requests."""
        try:
            for name in names:
                if name in os.environ:
                    cls.from_env(name)
        except ValueError:
            return False
        return True

    def with_host_prefix(self, prefix: str) -> Self:
        url = httpx.URL(self)
        return type(self)(str(url.copy_with(host=prefix + url.host)), self.inferred_scheme_variable)


@dataclass(frozen=True)
class RetryPolicy:
    attempts: int = 3
    delay: float = 1.0
    deadline: float = 300.0
    jitter: float = 0.25

    def __post_init__(self) -> None:
        if (
            self.attempts < 1
            or not all(math.isfinite(value) for value in (self.delay, self.deadline, self.jitter))
            or self.delay < 0
            or self.deadline <= 0
            or self.jitter < 0
        ):
            raise ValueError("Retry attempts and deadline must be positive; delays nonnegative")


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

    async def _send_with_retries(
        self,
        template: httpx.Request,
        *,
        retry: bool,
        authenticated: bool,
        streaming: bool,
        deadline: float,
    ) -> httpx.Response:
        attempts = self._retry_policy.attempts if retry else 1
        for attempt in range(attempts):
            remaining = deadline - self._clock()
            if remaining <= 0:
                raise httpx.TimeoutException("HTTP request deadline exceeded", request=template)
            request = httpx.Request(
                template.method,
                template.url,
                headers=template.headers,
                content=template.content,
                extensions=template.extensions,
            )
            provided = await self._request_headers(request.method, request.url, authenticated)
            injected = set()
            for name, value in provided.items():
                if name not in template.headers:
                    request.headers[name] = value
                    injected.add(name.lower())
            failure = None
            response = None
            lower_bound = self._retry_policy.delay * 2**attempt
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
                if not details.retryable:
                    raise failure
                lower_bound = max(lower_bound, self._retry_after(response))
                if details.retry_after is not None and math.isfinite(details.retry_after):
                    lower_bound = max(lower_bound, details.retry_after)
            except httpx.TransportError as error:
                failure = error
            finally:
                if response is not None and not response.is_success:
                    await response.aclose()
            if attempt + 1 == attempts:
                raise failure
            delay = lower_bound + self._random() * self._retry_policy.jitter
            if delay >= deadline - self._clock():
                raise failure
            await self._sleep(delay)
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
        **kwargs: Any,
    ) -> AsyncIterator[httpx.Response]:
        deadline = self._clock() + self._retry_policy.deadline
        response = None
        request = self._client.build_request(method, path, **kwargs)
        can_create_retry = create and self._idempotency_header is not None
        if can_create_retry:
            request.headers[self._idempotency_header] = str(uuid4())
        # Encode once, including the multipart boundary and file contents. Retries
        # replay these bytes rather than consuming an input file a second time.
        timeout = asyncio.timeout(self._retry_policy.deadline)
        try:
            async with timeout:
                await request.aread()
                history = []
                while True:
                    can_retry = (
                        can_create_retry
                        if create
                        else retry and request.method in {"GET", "HEAD", "OPTIONS", "PUT", "DELETE"}
                    )
                    response = await self._send_with_retries(
                        request,
                        retry=can_retry,
                        authenticated=authenticated,
                        streaming=streaming,
                        deadline=deadline,
                    )
                    response.history = list(history)
                    if response.next_request is None:
                        break
                    next_request = response.next_request
                    if create and not can_create_retry and next_request.method == request.method:
                        raise httpx.RequestError(
                            "A creation redirect requires a declared idempotency header",
                            request=response.request,
                        )
                    if len(history) >= self._client.max_redirects:
                        raise httpx.TooManyRedirects("Too many redirects", request=response.request)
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
                yield response
        except (httpx.ConnectError, httpx.ConnectTimeout) as error:
            if self._inferred_scheme_variable and self._provider_origin(request.url):
                raise type(error)(
                    f"{error} If this endpoint uses HTTP, set "
                    f"{self._inferred_scheme_variable} to a URL starting with http://.",
                    request=error.request,
                ) from None
            raise
        except TimeoutError:
            if not timeout.expired():
                raise
            raise httpx.TimeoutException(
                "HTTP request deadline exceeded", request=request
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
    ) -> httpx.Response:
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
        ) as response:
            yield response

    async def download(self, url: str) -> bytes:
        response = await self.request("GET", url, retry=True, authenticated=False)
        return response.content
