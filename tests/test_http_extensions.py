import asyncio
import io
import json
from email.parser import BytesParser
from email.policy import default
from urllib.parse import parse_qs

import httpx
import pytest

from gevanni.core.http import RestClient, RetryPolicy


@pytest.mark.req("SP-GEVANNI-24")
@pytest.mark.req("SP-GEVANNI-26")
@pytest.mark.parametrize("streaming", [False, True])
@pytest.mark.parametrize("kind", ["json", "form", "multipart", "bytes"])
def test_request_formats_and_response_headers_work_with_both_response_modes(kind, streaming):
    """Ordinary and streaming requests preserve bodies, repeated fields, queries and headers."""
    requests = []

    def respond(request):
        requests.append(request)
        assert request.url == "https://api.test/upload?part=1&part=2"
        assert request.headers["X-Request"] == "chosen"
        if kind == "json":
            assert json.loads(request.content) == {"prompt": "draw"}
        elif kind == "form":
            assert parse_qs(request.content.decode()) == {"tag": ["one", "two"]}
        elif kind == "multipart":
            message = BytesParser(policy=default).parsebytes(
                b"Content-Type: "
                + request.headers["content-type"].encode()
                + b"\r\n\r\n"
                + request.content
            )
            assert [
                (
                    part.get_param("name", header="Content-Disposition"),
                    part.get_payload(decode=True),
                )
                for part in message.iter_parts()
            ] == [("tag", b"one"), ("tag", b"two"), ("image", b"PNG"), ("image", b"JPEG")]
        else:
            assert request.content == b"\x00\xffraw"
        return httpx.Response(200, headers={"ETag": '"part-1"'}, content=b"response")

    async def exercise():
        bodies = {
            "json": {"json": {"prompt": "draw"}},
            "form": {"data": {"tag": ["one", "two"]}},
            "multipart": {
                "data": {"tag": ["one", "two"]},
                "files": [
                    ("image", ("one.png", io.BytesIO(b"PNG"), "image/png")),
                    ("image", ("two.jpg", b"JPEG", "image/jpeg")),
                ],
            },
            "bytes": {"content": b"\x00\xffraw"},
        }
        async with RestClient(
            "https://api.test/", transport=httpx.MockTransport(respond)
        ) as client:
            kwargs = dict(
                **bodies[kind],
                params=[("part", "1"), ("part", "2")],
                headers={"X-Request": "chosen"},
            )
            if streaming:
                async with client.stream("PUT", "https://api.test/upload", **kwargs) as response:
                    assert await response.aread() == b"response"
                    assert response.headers["ETag"] == '"part-1"'
            else:
                response = await client.request("PUT", "https://api.test/upload", **kwargs)
                assert response.content == b"response"
                assert response.headers["ETag"] == '"part-1"'

    asyncio.run(exercise())
    assert len(requests) == 1


@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.req("SP-GEVANNI-53")
@pytest.mark.parametrize("streaming", [False, True])
@pytest.mark.parametrize("override", [False, True])
def test_signed_uploads_and_redirects_keep_supplied_headers_and_exclude_provider_credentials(
    streaming, override
):
    """Authentication stays at the provider origin while signed upload headers reach storage."""
    requests = []
    auth_calls = []
    signed_headers = {
        "Authorization": "signed-storage-auth",
        "X-Amz-Security-Token": "signed-token",
        "Content-Type": "image/png",
        "X-Extra": "required",
    }

    async def headers(method, url):
        auth_calls.append((method, url))
        return {"X-Provider-Key": "provider-secret", "Authorization": "Bearer provider-secret"}

    def respond(request):
        requests.append(request)
        if request.url.path == "/redirect":
            assert request.headers["X-Provider-Key"] == (
                "request-credential" if override else "provider-secret"
            )
            return httpx.Response(307, headers={"Location": "https://storage.test/redirected"})
        if request.url.path == "/signed":
            for name, value in signed_headers.items():
                assert request.headers[name] == value
            assert request.content == b"PNG"
        else:
            assert "Authorization" not in request.headers
        assert "X-Provider-Key" not in request.headers
        return httpx.Response(200, content=b"media")

    async def exercise():
        async with RestClient(
            "https://api.test/", headers_provider=headers, transport=httpx.MockTransport(respond)
        ) as client:
            for path, kwargs in (
                ("https://storage.test/signed", {"headers": signed_headers, "content": b"PNG"}),
                (
                    "redirect",
                    {"headers": {"X-Provider-Key": "request-credential"}} if override else {},
                ),
            ):
                if streaming:
                    async with client.stream("PUT", path, **kwargs) as response:
                        assert await response.aread() == b"media"
                else:
                    assert (await client.request("PUT", path, **kwargs)).content == b"media"
            chunks = client.download_chunks("https://storage.test/download")
            assert b"".join([chunk async for chunk in chunks]) == b"media"

    asyncio.run(exercise())
    assert auth_calls == [("PUT", "https://api.test/redirect")]
    assert len(requests) == 4


@pytest.mark.req("SP-GEVANNI-53")
@pytest.mark.parametrize("streaming", [False, True])
@pytest.mark.parametrize("failure", ["transport", "rate_limit"])
def test_idempotent_creation_replays_the_same_multipart_body_and_key(streaming, failure):
    """A declared idempotency header permits creation retries with identical content and key."""
    requests, delays = [], []

    async def sleep(delay):
        delays.append(delay)

    def respond(request):
        requests.append(request)
        if len(requests) == 1:
            if failure == "transport":
                raise httpx.ReadTimeout("lost response", request=request)
            return httpx.Response(429, headers={"Retry-After": "2"})
        return httpx.Response(200, content=b"accepted")

    async def exercise():
        async with RestClient(
            "https://api.test/",
            idempotency_header="Idempotency-Key",
            retry_policy=RetryPolicy(delay=0.1, jitter=0.5),
            random=lambda: 0.5,
            sleep=sleep,
            transport=httpx.MockTransport(respond),
        ) as client:
            kwargs = dict(create=True, files=[("image", ("image.png", io.BytesIO(b"PNG")))])
            if streaming:
                async with client.stream("POST", "create", **kwargs) as response:
                    assert await response.aread() == b"accepted"
            else:
                assert (await client.request("POST", "create", **kwargs)).content == b"accepted"
            # A distinct call gets a distinct key; noncreation POSTs get no key.
            await client.request("POST", "create", json={"prompt": "next"}, create=True)
            await client.request("POST", "cancel")

    asyncio.run(exercise())
    assert len(requests) == 4
    first_key = requests[0].headers["Idempotency-Key"]
    assert first_key and requests[1].headers["Idempotency-Key"] == first_key
    assert requests[2].headers["Idempotency-Key"] != first_key
    assert "Idempotency-Key" not in requests[3].headers
    assert requests[0].content == requests[1].content
    assert requests[0].headers["Content-Type"] == requests[1].headers["Content-Type"]
    assert delays == [2.25 if failure == "rate_limit" else 0.35]


@pytest.mark.req("SP-GEVANNI-53")
@pytest.mark.parametrize("streaming", [False, True])
@pytest.mark.parametrize("create", [False, True])
def test_post_retry_flag_does_not_allow_unsafe_creation(streaming, create):
    """POSTs without a declared idempotency header are never repeated by the retry flag."""
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(503)

    async def exercise():
        async with RestClient(
            "https://api.test/", transport=httpx.MockTransport(respond)
        ) as client:
            with pytest.raises(httpx.HTTPStatusError):
                if streaming:
                    async with client.stream("POST", "create", create=create, retry=True):
                        pass
                else:
                    await client.request("POST", "create", create=create, retry=True)

    asyncio.run(exercise())
    assert len(requests) == 1


@pytest.mark.req("SP-GEVANNI-53")
@pytest.mark.parametrize("failure", ["rate_limit", "transport"])
def test_retry_deadline_stops_before_a_wait_that_would_exceed_it(failure):
    """The overall deadline prevents another attempt even when attempts remain available."""
    requests, delays = [], []
    now = [0.0]

    async def sleep(delay):
        delays.append(delay)
        now[0] += delay

    def respond(request):
        requests.append(request)
        now[0] += 0.1
        if failure == "transport":
            raise httpx.ConnectError("offline", request=request)
        return httpx.Response(429, headers={"Retry-After": "1"})

    async def exercise():
        async with RestClient(
            "https://api.test/",
            retry_policy=RetryPolicy(attempts=20, delay=1, deadline=1.5, jitter=0.2),
            random=lambda: 0.5,
            clock=lambda: now[0],
            sleep=sleep,
            transport=httpx.MockTransport(respond),
        ) as client:
            with pytest.raises((httpx.HTTPStatusError, httpx.ConnectError)):
                await client.request("GET", "status", retry=True)

    asyncio.run(exercise())
    assert len(requests) == 2
    assert delays == [1.1]


@pytest.mark.req("SP-GEVANNI-53")
@pytest.mark.parametrize("body_wait,expected", [(2, 3.25), (4, 4.25)])
def test_retry_after_http_date_and_body_wait_use_the_larger_lower_bound(body_wait, expected):
    """An HTTP date and provider wait are lower bounds before the configured jitter."""
    from gevanni.core.errors import HTTPErrorDetails

    calls, delays = [], []

    async def sleep(delay):
        delays.append(delay)

    def respond(request):
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(429, headers={"Retry-After": "Thu, 01 Jan 1970 00:00:03 GMT"})
        return httpx.Response(200)

    async def exercise():
        async with RestClient(
            "https://api.test/",
            error_parser=lambda status, body, headers: HTTPErrorDetails(
                retryable=True, retry_after=body_wait
            ),
            retry_policy=RetryPolicy(delay=1, jitter=0.5),
            random=lambda: 0.5,
            wall_clock=lambda: 0,
            sleep=sleep,
            transport=httpx.MockTransport(respond),
        ) as client:
            await client.request("GET", "status", retry=True)

    asyncio.run(exercise())
    assert delays == [expected]


@pytest.mark.req("SP-GEVANNI-53")
def test_buffered_get_retries_a_failure_while_reading_the_response_body():
    """A buffered GET retries a broken body read and returns only the complete replacement."""
    attempts, waits = [], []

    class BrokenBody(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b"partial"
            raise httpx.ReadError("body interrupted")

    async def sleep(delay):
        waits.append(delay)

    def respond(request):
        attempts.append(request)
        return (
            httpx.Response(200, stream=BrokenBody())
            if len(attempts) == 1
            else httpx.Response(200, content=b"complete")
        )

    async def exercise():
        async with RestClient(
            "https://api.test/", transport=httpx.MockTransport(respond), sleep=sleep
        ) as client:
            response = await client.request(
                "GET", "https://storage.test/media", retry=True, authenticated=False
            )
            assert response.content == b"complete"

    asyncio.run(exercise())
    assert len(attempts) == 2
    assert len(waits) == 1


@pytest.mark.req("SP-GEVANNI-53")
def test_a_redirected_status_failure_retries_only_the_redirect_target():
    """A retry of a redirected GET does not repeat the already accepted creation POST."""
    requests = []

    async def sleep(delay):
        pass

    def respond(request):
        requests.append(request)
        if request.method == "POST":
            return httpx.Response(303, headers={"Location": "/status"})
        return httpx.Response(503 if len(requests) == 2 else 200, content=b"current")

    async def exercise():
        async with RestClient(
            "https://api.test/", transport=httpx.MockTransport(respond), sleep=sleep
        ) as client:
            response = await client.request("POST", "create", create=True)
            assert response.content == b"current"

    asyncio.run(exercise())
    assert [(r.method, r.url.path) for r in requests] == [
        ("POST", "/create"),
        ("GET", "/status"),
        ("GET", "/status"),
    ]


@pytest.mark.req("SP-GEVANNI-53")
@pytest.mark.parametrize("streaming", [False, True])
@pytest.mark.parametrize("idempotent", [False, True])
@pytest.mark.parametrize("create", [False, True])
def test_put_creation_retries_require_idempotency_while_upload_retries_remain_available(
    streaming, idempotent, create
):
    """PUT creation requires an idempotency key even when a noncreation PUT can be retried."""
    requests, waits = [], []

    async def sleep(delay):
        waits.append(delay)

    def respond(request):
        requests.append(request)
        return httpx.Response(503)

    async def exercise():
        async with RestClient(
            "https://api.test/",
            idempotency_header="Idempotency-Key" if idempotent else None,
            transport=httpx.MockTransport(respond),
            retry_policy=RetryPolicy(attempts=3, delay=0, jitter=0),
            sleep=sleep,
        ) as client:
            kwargs = dict(json={"prompt": "one generation"}, create=create, retry=True)
            with pytest.raises(httpx.HTTPStatusError):
                if streaming:
                    async with client.stream("PUT", "create", **kwargs):
                        pass
                else:
                    await client.request("PUT", "create", **kwargs)

    asyncio.run(exercise())
    attempts = 1 if create and not idempotent else 3
    assert len(requests) == attempts
    assert len(waits) == attempts - 1
    assert all(request.content == requests[0].content for request in requests)
    if create and idempotent:
        key = requests[0].headers["Idempotency-Key"]
        assert key and all(request.headers["Idempotency-Key"] == key for request in requests)
    else:
        assert all("Idempotency-Key" not in request.headers for request in requests)


@pytest.mark.req("SP-GEVANNI-53")
@pytest.mark.parametrize("streaming", [False, True])
@pytest.mark.parametrize("status", [303, 307, 308])
@pytest.mark.parametrize("idempotent", [False, True])
def test_creation_redirects_do_not_replay_an_unsafe_body(streaming, status, idempotent):
    """Creation redirects need a key to replay a body; redirects to GET remain usable."""
    requests = []

    def respond(request):
        requests.append(request)
        if request.url.path == "/create":
            return httpx.Response(status, headers={"Location": "/relocated"})
        return httpx.Response(200, content=b"accepted")

    async def send(client):
        kwargs = dict(json={"prompt": "one generation"}, create=True)
        if streaming:
            async with client.stream("POST", "create", **kwargs) as response:
                return await response.aread()
        return (await client.request("POST", "create", **kwargs)).content

    async def exercise():
        async with RestClient(
            "https://api.test/",
            idempotency_header="Idempotency-Key" if idempotent else None,
            transport=httpx.MockTransport(respond),
        ) as client:
            if not idempotent and status != 303:
                with pytest.raises(httpx.RequestError):
                    await send(client)
            else:
                assert await send(client) == b"accepted"

    asyncio.run(exercise())
    if not idempotent and status != 303:
        assert len(requests) == 1
    else:
        assert len(requests) == 2
        assert requests[1].url.path == "/relocated"
        if status == 303:
            assert requests[1].method == "GET"
            assert requests[1].content == b""
        else:
            assert requests[1].method == "POST"
            assert requests[1].content == requests[0].content
            key = requests[0].headers["Idempotency-Key"]
            assert key and requests[1].headers["Idempotency-Key"] == key
