"""Shared asynchronous REST requests and bounded retry timing."""

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any, Self

import httpx


@dataclass(frozen=True)
class RetryPolicy:
    attempts: int = 3
    delay: float = 1.0

    def __post_init__(self) -> None:
        if self.attempts < 1 or self.delay < 0:
            raise ValueError("Retry attempts must be positive and delay nonnegative")


class RestClient:
    def __init__(
        self,
        base_url: str,
        *,
        headers: Mapping[str, str] | None = None,
        headers_provider: Callable[[str, str], Awaitable[Mapping[str, str]]] | None = None,
        timeout: float = 300.0,
        transport: httpx.AsyncBaseTransport | None = None,
        retry_policy: RetryPolicy = RetryPolicy(),
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._headers = dict(headers or {})
        self._headers_provider = headers_provider
        self._retry_policy = retry_policy
        self._sleep = sleep
        self._client = httpx.AsyncClient(
            base_url=base_url, timeout=timeout, transport=transport, follow_redirects=True
        )

    async def __aenter__(self) -> Self:
        await self._client.__aenter__()
        return self

    async def __aexit__(self, *args: Any) -> None:
        await self._client.__aexit__(*args)

    async def _request_headers(
        self, method: str, path: str, authenticated: bool
    ) -> Mapping[str, str]:
        if not authenticated:
            return {}
        if self._headers_provider is not None:
            url = str(self._client.base_url.join(path))
            return await self._headers_provider(method, url)
        return self._headers

    async def request(
        self,
        method: str,
        path: str,
        *,
        json: Any = None,
        retry: bool = False,
        authenticated: bool = True,
    ) -> httpx.Response:
        attempts = self._retry_policy.attempts if retry else 1
        for attempt in range(attempts):
            headers = await self._request_headers(method, path, authenticated)
            try:
                response = await self._client.request(
                    method,
                    path,
                    json=json,
                    headers=headers,
                )
            except httpx.TransportError:
                if attempt + 1 == attempts:
                    raise
            else:
                temporary = response.status_code == 429 or 500 <= response.status_code < 600
                if not temporary or attempt + 1 == attempts:
                    response.raise_for_status()
                    return response
                await response.aclose()
            await self._sleep(self._retry_policy.delay * 2**attempt)
        raise AssertionError("Unreachable retry state")

    @asynccontextmanager
    async def stream(
        self, method: str, path: str, *, json: Any = None
    ) -> AsyncIterator[httpx.Response]:
        """Open one authenticated streaming request without retrying its submission."""
        headers = await self._request_headers(method, path, True)
        async with self._client.stream(method, path, json=json, headers=headers) as response:
            if not response.is_success:
                await response.aread()
            response.raise_for_status()
            yield response

    async def download(self, url: str) -> bytes:
        response = await self.request("GET", url, retry=True, authenticated=False)
        return response.content
