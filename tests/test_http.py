import asyncio

import httpx
import pytest


@pytest.mark.req("SP-GEVANNI-24")
def test_get_retries_temporary_failures_then_returns_response():
    """Status retrieval retries connection failures, 429 and 5xx before succeeding."""
    from gevanni.core.http import RestClient, RetryPolicy

    attempts = []
    delays = []

    async def sleep(delay):
        delays.append(delay)

    def respond(request):
        attempts.append(request)
        if len(attempts) == 1:
            raise httpx.ConnectError("unavailable", request=request)
        return httpx.Response([0, 429, 503, 200][len(attempts) - 1], json={"id": "ready"})

    async def exercise():
        async with RestClient(
            "https://provider.test/",
            headers={"X-Test-Key": "example"},
            transport=httpx.MockTransport(respond),
            retry_policy=RetryPolicy(attempts=4, delay=0.1),
            sleep=sleep,
        ) as client:
            response = await client.request("GET", "requests/ready", retry=True)
            assert response.json() == {"id": "ready"}

    asyncio.run(exercise())
    assert len(attempts) == 4
    assert all(r.headers["X-Test-Key"] == "example" for r in attempts)
    assert all(
        base <= delay <= base + 0.25 for base, delay in zip((0.1, 0.2, 0.4), delays, strict=True)
    )


@pytest.mark.req("SP-GEVANNI-24")
@pytest.mark.parametrize("failure", [429, 500, "connection"])
def test_get_stops_at_retry_limit(failure):
    """Repeated temporary failures stop at the configured attempt limit."""
    from gevanni.core.http import RestClient, RetryPolicy

    attempts = []

    def respond(request):
        attempts.append(request)
        if failure == "connection":
            raise httpx.ConnectError("unavailable", request=request)
        return httpx.Response(failure)

    async def exercise():
        async with RestClient(
            "https://provider.test/",
            transport=httpx.MockTransport(respond),
            retry_policy=RetryPolicy(attempts=3, delay=0),
        ) as client:
            with pytest.raises((httpx.ConnectError, httpx.HTTPStatusError)):
                await client.request("GET", "requests/r1", retry=True)

    asyncio.run(exercise())
    assert len(attempts) == 3


@pytest.mark.req("SP-GEVANNI-24")
@pytest.mark.parametrize("failure", [400, 401, 404])
def test_get_does_not_retry_permanent_failure(failure):
    """Invalid requests and denied or missing resources are returned without retries."""
    from gevanni.core.http import RestClient, RetryPolicy

    attempts = []

    def respond(request):
        attempts.append(request)
        return httpx.Response(failure)

    async def exercise():
        async with RestClient(
            "https://provider.test/",
            transport=httpx.MockTransport(respond),
            retry_policy=RetryPolicy(delay=0),
        ) as client:
            with pytest.raises(httpx.HTTPStatusError):
                await client.request("GET", "requests/r1", retry=True)

    asyncio.run(exercise())
    assert len(attempts) == 1


@pytest.mark.req("SP-GEVANNI-24")
@pytest.mark.parametrize("failure", ["read_timeout", "connection", 429, 503])
def test_create_is_not_resent_after_failure(failure):
    """A failed creation request is sent once, including ambiguous transport failures."""
    from gevanni.core.http import RestClient, RetryPolicy

    attempts = []

    def respond(request):
        attempts.append(request)
        if failure == "read_timeout":
            raise httpx.ReadTimeout("response lost", request=request)
        if failure == "connection":
            raise httpx.ConnectError("connection lost", request=request)
        return httpx.Response(failure)

    async def exercise():
        async with RestClient(
            "https://provider.test/",
            transport=httpx.MockTransport(respond),
            retry_policy=RetryPolicy(delay=0),
        ) as client:
            with pytest.raises((httpx.TransportError, httpx.HTTPStatusError)):
                await client.request("POST", "requests", json={"prompt": "one creation"})

    asyncio.run(exercise())
    assert len(attempts) == 1


@pytest.mark.req("SP-GEVANNI-24")
@pytest.mark.req("SP-GEVANNI-53")
@pytest.mark.parametrize("temporary_failure", [False, True])
def test_download_does_not_send_provider_authentication(temporary_failure):
    """Media retries a redirected request at its destination without provider credentials."""
    from gevanni.core.http import RestClient

    requests = []

    def respond(request):
        requests.append(request)
        if request.url.host == "cdn.test":
            return httpx.Response(302, headers={"location": "https://files.test/output.png"})
        if temporary_failure and len(requests) == 2:
            return httpx.Response(503)
        return httpx.Response(200, content=b"generated media")

    async def exercise():
        async with RestClient(
            "https://provider.test/",
            headers={"x-goog-api-key": "example"},
            transport=httpx.MockTransport(respond),
        ) as client:
            chunks = client.download_chunks("https://cdn.test/media")
            assert b"".join([chunk async for chunk in chunks]) == b"generated media"

    asyncio.run(exercise())
    assert [request.url.host for request in requests] == (
        ["cdn.test", "files.test", "files.test"]
        if temporary_failure
        else ["cdn.test", "files.test"]
    )
    assert all("x-goog-api-key" not in request.headers for request in requests)


@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.req("SP-GEVANNI-24")
def test_retry_obtains_fresh_headers_and_download_skips_provider_authentication():
    """Each retry asks for current credentials while media downloads never request credentials."""
    from gevanni.core.http import RestClient, RetryPolicy

    requests = []
    header_calls = []

    async def headers(method, url):
        header_calls.append((method, url))
        return {"Authorization": f"Bearer token-{len(header_calls)}"}

    def respond(request):
        requests.append(request)
        return httpx.Response(503 if len(requests) == 1 else 200, content=b"media")

    async def exercise():
        async with RestClient(
            "https://provider.test/",
            headers_provider=headers,
            transport=httpx.MockTransport(respond),
            retry_policy=RetryPolicy(delay=0),
        ) as client:
            await client.request("GET", "interactions/id", retry=True)
            chunks = client.download_chunks("https://cdn.test/media")
            assert b"".join([chunk async for chunk in chunks]) == b"media"

    asyncio.run(exercise())
    assert header_calls == [("GET", "https://provider.test/interactions/id")] * 2
    assert [r.headers.get("authorization") for r in requests] == [
        "Bearer token-1",
        "Bearer token-2",
        None,
    ]


@pytest.mark.req("SP-GEVANNI-24")
def test_provider_client_verifies_tls_with_the_os_certificate_store(monkeypatch):
    """Provider requests trust the OS certificate store, so corporate TLS proxies work."""
    import truststore

    from gevanni.core.http import RestClient

    created = []
    client = httpx.AsyncClient

    def capture(**kwargs):
        created.append(kwargs)
        return client(**kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", capture)
    RestClient("https://provider.test/")
    [options] = created
    assert isinstance(options["verify"], truststore.SSLContext)
