"""HTTP responses that may supply all or part of a generated artifact."""

import asyncio
import gzip
from contextlib import aclosing
from itertools import product

import httpx
import pytest

from gevanni.core.http import RestClient, RetryPolicy

URL = "https://files.test/output"
TAG = b'"v1"'


class Body(httpx.AsyncByteStream):
    def __init__(self, *chunks, cut=False):
        self.chunks = chunks
        self.cut = cut
        self.started = self.closed = False

    async def __aiter__(self):
        self.started = True
        for chunk in self.chunks:
            yield chunk
        if self.cut:
            raise httpx.ReadError("interrupted")

    async def aclose(self):
        self.closed = True


def client_for(respond, **kwargs):
    return RestClient(
        URL,
        transport=httpx.MockTransport(respond),
        retry_policy=RetryPolicy(delay=0, jitter=0),
        **kwargs,
    )


@pytest.mark.req("SP-GEVANNI-36")
@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.req("SP-GEVANNI-53")
@pytest.mark.parametrize("initial_size", [None, "11"])
def test_only_the_complete_matching_range_can_follow_a_prefix(initial_size):
    """A range must identify the same artifact and account for exactly its remaining bytes."""
    valid_ranges = ("bytes 5-10/11", "BYTES 5-10/11")
    invalid_ranges = (
        None,
        "bytes 5-10/*",
        "items 5-10/11",
        "bytes 4-10/11",
        "bytes 6-10/11",
        "bytes 5-9/11",
        "bytes 5-11/11",
        "bytes 5-4/5",
        "bytes 5-10/11, bytes 5-10/11",
        "bytes ５-10/11",
        "bytes 5-10/" + "9" * 4500,
        ("bytes 5-10/11", "bytes 5-10/11"),
    )
    allowed = set(
        product(
            (206,),
            (URL,),
            ('"v1"',),
            ("identity",),
            ("video/mp4",),
            valid_ranges,
            (None, "6"),
        )
    )
    if initial_size is None:
        allowed.add((206, URL, '"v1"', "identity", "video/mp4", "bytes 5-11/12", None))
    cases = product(
        (200, 204, 206),
        (URL, "https://other.test/output"),
        ('"v1"', '"v2"'),
        ("identity", "gzip"),
        ("video/mp4", "MultiPart/ByteRanges ; boundary=xyz"),
        (*valid_ranges, *invalid_ranges, "bytes 5-11/12"),
        (None, "6", "5", "invalid"),
    )

    async def exercise():
        def respond(request):
            if "range" not in request.headers:
                headers = {"ETag": '"v1"'}
                if initial_size is not None:
                    headers["Content-Length"] = initial_size
                return httpx.Response(200, headers=headers, stream=Body(b"first", cut=True))
            assert request.headers["Range"] == "bytes=5-"
            if str(request.url) != target:
                return httpx.Response(302, headers={"Location": target})
            return httpx.Response(status, headers=headers_for_range, stream=body)

        async with client_for(respond) as client:
            for case in cases:
                status, target, tag, encoding, mime, interval, length = case
                headers_for_range = [
                    ("ETag", tag),
                    ("Content-Type", mime),
                    ("Content-Encoding", encoding),
                ]
                if interval:
                    fields = (interval,) if isinstance(interval, str) else interval
                    headers_for_range.extend(("Content-Range", v.encode()) for v in fields)
                if length:
                    headers_for_range.append(("Content-Length", length))
                suffix = b"second!" if interval == "bytes 5-11/12" else b"second"
                body = Body(suffix)
                async with aclosing(client.download_chunks(URL)) as chunks:
                    assert await anext(chunks) == b"first"
                    if case in allowed:
                        assert [part async for part in chunks] == [suffix], case
                    else:
                        with pytest.raises(httpx.ReadError):
                            await anext(chunks)
                        assert not body.started, case
                assert body.closed, case

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-36")
@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.req("SP-GEVANNI-53")
def test_only_one_strong_entity_tag_allows_resuming_and_is_replayed_byte_for_byte():
    """Both responses need a single matching strong tag, even for opaque non-ASCII values."""
    valid = (TAG, b'""', b'"a,b"', b'"!#~\x80\xff"', b'"\xc3\xa9"', b'"\xe9"')
    allowed = {((tag,), (b" \t" + tag + b" ",)) for tag in valid}
    invalid = (
        (),
        (TAG, TAG),
        (TAG, b'"v2"'),
        (b'"v1", "v2"',),
        (b'W/"v1"',),
        (b'"',),
        (b'"a b"',),
        (b'"a"b"',),
        (b'"a\t"',),
        (b'"\x7f"',),
    )

    async def exercise():
        def respond(request):
            tags = first if not requests else second
            headers = [(b"ETag", value) for value in tags]
            if requests:
                headers.append((b"Content-Range", b"bytes 5-10/11"))
            requests.append([v for k, v in request.headers.raw if k.lower() == b"if-range"])
            return httpx.Response(
                206 if len(requests) > 1 else 200, headers=headers, stream=bodies[len(requests) - 1]
            )

        async with client_for(respond) as client:
            initial = tuple((tag,) for tag in valid) + invalid
            resumed = tuple((b" \t" + tag + b" ",) for tag in valid) + invalid
            for first, second in product(initial, resumed):
                requests = []
                bodies = [Body(b"first", cut=True), Body(b"second")]
                async with aclosing(client.download_chunks(URL)) as chunks:
                    assert await anext(chunks) == b"first"
                    if (first, second) in allowed:
                        assert [part async for part in chunks] == [b"second"]
                    else:
                        with pytest.raises(httpx.ReadError):
                            await anext(chunks)
                        assert not bodies[1].started, (first, second)
                assert requests == ([[]] if first in invalid else [[], [first[0]]]), (first, second)
                assert all(body.closed for body in bodies[: len(requests)])

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-36")
@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.req("SP-GEVANNI-53")
@pytest.mark.parametrize(
    "pieces,delivered",
    [
        ([b"first"], [b"first"]),
        ([b"firstsecond!"], []),
        ([b"first", b"second!"], [b"first"]),
        ([b"first", b"second", b"!"], [b"first"]),
    ],
)
@pytest.mark.parametrize("resume", [False, True])
def test_announced_length_bounds_delivery_until_clean_eof(pieces, delivered, resume):
    """Short bodies and excess data fail without delivering an unconfirmed final chunk."""
    retry_short_range = resume and pieces == [b"first"]
    responses = []
    if resume:
        responses.append(
            httpx.Response(200, stream=Body(b"start", cut=True), headers={"ETag": TAG})
        )
        headers = {"ETag": TAG, "Content-Range": "bytes 5-15/16"}
    else:
        headers = {"Content-Length": "11"}
    body = Body(*pieces)
    responses.append(httpx.Response(206 if resume else 200, stream=body, headers=headers))
    requests = []

    def respond(request):
        requests.append(request.headers.get("Range"))
        if len(requests) > len(responses):
            return httpx.Response(416)
        return responses[len(requests) - 1]

    async def exercise():
        seen = []
        async with client_for(respond) as client, aclosing(client.download_chunks(URL)) as chunks:
            with pytest.raises(httpx.HTTPStatusError if retry_short_range else httpx.ReadError):
                async for part in chunks:
                    seen.append(part)
        assert seen == ([b"start"] if resume else []) + delivered

    asyncio.run(exercise())
    assert requests == ([None, "bytes=5-"] if resume else [None]) + (
        ["bytes=10-"] if retry_short_range else []
    )
    assert body.closed


@pytest.mark.req("SP-GEVANNI-36")
@pytest.mark.req("SP-GEVANNI-53")
@pytest.mark.parametrize("size", [0, 11])
def test_normal_end_is_known_before_the_consumer_processes_the_final_bytes(size):
    """The consumer may finish processing the final bytes after the request deadline."""
    now = 0
    body = Body(b"first", b"second") if size else Body()

    def respond(request):
        return httpx.Response(200, headers={"Content-Length": str(size)}, stream=body)

    async def exercise():
        nonlocal now
        async with (
            client_for(respond, clock=lambda: now) as client,
            aclosing(client.download_chunks(URL)) as chunks,
        ):
            if size:
                assert await anext(chunks) == b"first"
                assert await anext(chunks) == b"second"
                now = 301
            assert await anext(chunks, None) is None
            assert body.closed

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-36")
@pytest.mark.req("SP-GEVANNI-53")
@pytest.mark.parametrize("cut", [False, True])
def test_encoded_response_length_and_tag_do_not_describe_decoded_offsets(cut):
    """An encoded artifact can be read but cannot be resumed using a decoded length."""
    encoded = gzip.compress(b"first")
    body = Body(encoded, cut=cut)
    headers = {"ETag": TAG, "Content-Encoding": "gzip", "Content-Length": str(len(encoded))}

    def respond(request):
        assert "range" not in request.headers
        return httpx.Response(200, headers=headers, stream=body)

    async def exercise():
        async with client_for(respond) as client, aclosing(client.download_chunks(URL)) as chunks:
            assert await anext(chunks) == b"first"
            if cut:
                with pytest.raises(httpx.ReadError):
                    await anext(chunks)
            else:
                assert await anext(chunks, None) is None
            assert body.closed

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-52")
@pytest.mark.req("SP-GEVANNI-53")
def test_download_retries_wait_for_rate_limits_and_stop_on_the_last_interruption():
    """The rate limit and both interrupted responses share three attempts and two waits."""
    waits, ranges = [], []
    responses = [
        httpx.Response(429, headers={"Retry-After": "2"}),
        httpx.Response(200, headers={"ETag": TAG}, stream=Body(b"first", cut=True)),
        httpx.Response(
            206,
            headers={"ETag": TAG, "Content-Range": "bytes 5-10/11"},
            stream=Body(b"next", cut=True),
        ),
    ]

    async def sleep(delay):
        waits.append(delay)

    def respond(request):
        assert all(response.is_closed for response in responses[: len(ranges)])
        ranges.append(request.headers.get("Range"))
        return responses[len(ranges) - 1]

    async def exercise():
        async with (
            client_for(respond, sleep=sleep) as client,
            aclosing(client.download_chunks(URL)) as chunks,
        ):
            assert await anext(chunks) == b"first"
            assert await anext(chunks) == b"next"
            with pytest.raises(httpx.ReadError):
                await anext(chunks)

    asyncio.run(exercise())
    assert waits == [2, 0]
    assert ranges == [None, None, "bytes=5-"]
    assert all(response.is_closed for response in responses)
