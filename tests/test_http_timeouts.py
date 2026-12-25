"""Silent connections use the remaining attempts; steady transfers and generations keep going."""

import asyncio
import time
from contextlib import aclosing, asynccontextmanager

import httpx
import pytest

from gevanni.core.http import RestClient, RetryPolicy


@asynccontextmanager
async def serve(respond):
    """Answer each request on its own local connection and record the request heads."""
    heads = []

    async def handle(reader, writer):
        try:
            heads.append((await reader.readuntil(b"\r\n\r\n")).decode().lower())
            await respond(len(heads), reader, writer)
            await writer.drain()
        except ConnectionError:
            pass
        finally:
            writer.close()

    async with await asyncio.start_server(handle, "127.0.0.1", 0) as server:
        yield f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}/", heads


async def stay_silent(reader):
    """Send nothing more until the client closes the connection."""
    await reader.read()


@pytest.mark.req("SP-GEVANNI-36")
@pytest.mark.req("SP-GEVANNI-53")
@pytest.mark.parametrize("pause", [0, 1.3])
def test_download_receiving_data_outlasts_the_time_limits(pause):
    """Neither steady data nor a consumer's pause between chunks ends the only request."""

    async def respond(number, reader, writer):
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 30\r\n\r\n")
        for _ in range(30):
            writer.write(b"x")
            await writer.drain()
            await asyncio.sleep(0.05)

    async def exercise():
        policy = RetryPolicy(delay=0, jitter=0, deadline=1.0, attempt_timeout=1.0)
        async with (
            serve(respond) as (url, heads),
            RestClient(url, retry_policy=policy) as client,
            aclosing(client.download_chunks("artifact")) as chunks,
        ):
            started = time.monotonic()
            body = await anext(chunks)
            await asyncio.sleep(pause)
            body += b"".join([chunk async for chunk in chunks])
            assert body == b"x" * 30
            assert time.monotonic() - started > policy.deadline
            assert len(heads) == 1

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-36")
@pytest.mark.req("SP-GEVANNI-53")
@pytest.mark.parametrize("recovers", [True, False])
def test_download_without_new_data_resumes_until_the_attempts_run_out(recovers):
    """A stalled body is requested again from the last byte, at most three times in total."""

    async def respond(number, reader, writer):
        if number == 1:
            writer.write(b'HTTP/1.1 200 OK\r\nETag: "v1"\r\nContent-Length: 11\r\n\r\nfirst')
        else:
            writer.write(
                b'HTTP/1.1 206 Partial Content\r\nETag: "v1"\r\nContent-Length: 6\r\n'
                b"Content-Range: bytes 5-10/11\r\n\r\n"
            )
            if recovers:
                writer.write(b"second")
                return
        await stay_silent(reader)

    async def exercise():
        policy = RetryPolicy(delay=0, jitter=0, deadline=5.0, attempt_timeout=0.4)
        async with (
            serve(respond) as (url, heads),
            RestClient(url, retry_policy=policy) as client,
            aclosing(client.download_chunks("artifact")) as chunks,
        ):
            assert await anext(chunks) == b"first"
            if recovers:
                assert [chunk async for chunk in chunks] == [b"second"]
            else:
                with pytest.raises(httpx.ReadTimeout):
                    await anext(chunks)
            assert len(heads) == (2 if recovers else policy.attempts)
            assert all("range: bytes=5-\r\n" in head for head in heads[1:])

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-53")
@pytest.mark.parametrize("recovers", [True, False])
def test_silent_status_request_is_repeated_within_the_overall_deadline(recovers):
    """One unanswered status request is replaced; three of them fail before the deadline."""

    async def respond(number, reader, writer):
        if recovers and number == 2:
            writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 5\r\n\r\nready")
            return
        await stay_silent(reader)

    async def exercise():
        policy = RetryPolicy(delay=0, jitter=0, deadline=5.0, attempt_timeout=0.4)
        async with (
            serve(respond) as (url, heads),
            RestClient(url, retry_policy=policy) as client,
        ):
            started = time.monotonic()
            if recovers:
                assert (await client.request("GET", "status", retry=True)).content == b"ready"
            else:
                with pytest.raises(httpx.ReadTimeout):
                    await client.request("GET", "status", retry=True)
            assert time.monotonic() - started < policy.deadline
            assert len(heads) == (2 if recovers else policy.attempts)

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-53")
@pytest.mark.parametrize("idempotency_header", [None, "Idempotency-Key"])
@pytest.mark.parametrize("create", [False, True])
def test_default_limits_leave_time_for_every_status_attempt_but_not_for_a_second_creation(
    create, idempotency_header
):
    """By default three silent status requests fit the deadline and a creation waits it out."""
    now = 0.0
    requests = []

    async def sleep(delay):
        nonlocal now
        now += delay

    def stay_silent_until_the_read_timeout(request):
        nonlocal now
        requests.append(request)
        now += request.extensions["timeout"]["read"]
        raise httpx.ReadTimeout("no response", request=request)

    async def exercise():
        async with RestClient(
            "https://api.test/",
            idempotency_header=idempotency_header,
            transport=httpx.MockTransport(stay_silent_until_the_read_timeout),
            clock=lambda: now,
            sleep=sleep,
        ) as client:
            with pytest.raises(httpx.ReadTimeout):
                if create:
                    await client.request("POST", "create", create=True, generation=True)
                else:
                    await client.request("GET", "status", retry=True)

    asyncio.run(exercise())
    if create:
        assert (len(requests), now) == (1, 300)
    else:
        assert len(requests) == 3
        assert now < 300


@pytest.mark.req("SP-GEVANNI-53")
def test_slow_upload_is_not_mistaken_for_a_silent_response():
    """A retryable upload may take longer to send than the wait allowed for a response."""
    content = bytes(16 * 1024 * 1024)

    async def respond(number, reader, writer):
        await asyncio.sleep(1.0)
        await reader.readexactly(len(content))
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\n\r\n")

    async def exercise():
        async with (
            serve(respond) as (url, heads),
            RestClient(url, retry_policy=RetryPolicy(attempt_timeout=0.5)) as client,
        ):
            response = await client.request("PUT", "part", content=content, retry=True)
            assert response.status_code == 200
            assert len(heads) == 1

    asyncio.run(exercise())
