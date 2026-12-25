"""The public core result carries ordered, bounded artifact streams."""

import asyncio
from contextlib import aclosing, asynccontextmanager

import httpx
import pytest

from gevanni.core import AcceptedInteractionError, APIError, FalConfig, Job, Session, TransportError
from gevanni.core.http import RestClient, RetryPolicy


class MediaBody(httpx.AsyncByteStream):
    def __init__(self):
        self.reads = 0
        self.closed = False

    async def __aiter__(self):
        self.reads += 1
        yield b"first"
        self.reads += 1
        yield b"second"

    async def aclose(self):
        self.closed = True


@pytest.mark.req("SP-GEVANNI-36")
@pytest.mark.req("SP-GEVANNI-51")
@pytest.mark.req("SP-GEVANNI-112")
@pytest.mark.req("SP-GEVANNI-124")
@pytest.mark.parametrize("exit_mode", ["end", "early", "failure", "cancel"])
def test_url_is_opened_lazily_and_closed_after_each_read(exit_mode):
    """Ordered artifacts expose format and stream data and release the HTTP body on exit."""
    media = MediaBody()
    requests = []

    def respond(request):
        requests.append(request)
        if request.url.host == "files.test":
            assert "authorization" not in request.headers
            if request.url.path == "/first":
                return httpx.Response(200, stream=media)
            return httpx.Response(200, content=b"other media")
        if request.method == "POST":
            return httpx.Response(200, json={"request_id": "r1", "status": "IN_QUEUE"})
        if request.url.path.endswith("/status"):
            return httpx.Response(200, json={"status": "COMPLETED"})
        return httpx.Response(
            200,
            json={
                "images": [
                    {"url": "https://files.test/first", "file_name": "original.xyzformat"},
                    {"url": "https://files.test/second", "content_type": "image/png"},
                ]
            },
        )

    async def read_first(artifact):
        async with artifact.open() as chunks:
            assert media.reads == 0
            assert await anext(chunks) == b"first"
            assert media.reads == 1
            if exit_mode == "failure":
                raise RuntimeError("destination failed")
            if exit_mode == "cancel":
                asyncio.current_task().cancel()
                await asyncio.sleep(0)
            if exit_mode == "end":
                assert [chunk async for chunk in chunks] == [b"second"]

    async def exercise():
        async with Session(
            "fal",
            config=FalConfig(api_key="example", base_url="https://queue.test"),
            transport=httpx.MockTransport(respond),
            poll_interval=0,
        ) as session:
            result = await session.run(
                Job(app_id="alibaba/qwen-image-3/text-to-image", parameters={"prompt": "Draw"})
            )
            assert all(request.url.host == "queue.test" for request in requests)
            assert [(item.mime_type, item.extension_hint) for item in result.artifacts] == [
                (None, ".xyzformat"),
                ("image/png", ".bin"),
            ]
            first, second = result.artifacts
            if exit_mode == "failure":
                with pytest.raises(RuntimeError, match="destination failed"):
                    await read_first(first)
            elif exit_mode == "cancel":
                with pytest.raises(asyncio.CancelledError):
                    await asyncio.create_task(read_first(first))
            else:
                await read_first(first)
            assert media.closed
            async with second.open() as chunks:
                assert b"".join([chunk async for chunk in chunks]) == b"other media"

    asyncio.run(exercise())


class InterruptedBody(MediaBody):
    def __init__(self, prefix=b"first"):
        super().__init__()
        self.prefix = prefix

    async def __aiter__(self):
        if self.prefix:
            yield self.prefix
        raise httpx.ReadError("connection interrupted")


@asynccontextmanager
async def fal_artifacts(download):
    submissions = []

    def respond(request):
        if request.url.host != "queue.test":
            assert request.method == "GET"
            return download(request)
        if request.method == "POST":
            submissions.append(request)
            return httpx.Response(200, json={"request_id": "r1", "status": "IN_QUEUE"})
        if request.url.path.endswith("/status"):
            return httpx.Response(200, json={"status": "COMPLETED"})
        images = [{"url": f"https://files.test/{name}"} for name in ("artifact", "other")]
        return httpx.Response(200, json={"images": images})

    async with Session(
        "fal",
        config=FalConfig(api_key="example", base_url="https://queue.test"),
        transport=httpx.MockTransport(respond),
        poll_interval=0,
    ) as session:
        result = await session.run(
            Job(app_id="alibaba/qwen-image-3/text-to-image", parameters={"prompt": "Draw"})
        )
        yield result.artifacts
    assert len(submissions) == 1


@asynccontextmanager
async def open_fal_artifact(download):
    async with fal_artifacts(download) as artifacts, artifacts[0].open() as chunks:
        yield chunks


@pytest.mark.req("SP-GEVANNI-36")
@pytest.mark.req("SP-GEVANNI-53")
@pytest.mark.parametrize("tag", [None, 'W/"new"', '"new"'])
@pytest.mark.parametrize("length", [None, "8"])
def test_replacement_download_uses_only_the_new_response_length_and_tag(tag, length):
    """An interruption before the first byte leaves a replacement free to change length and tag."""
    original = InterruptedBody(b"")
    requests = []

    def download(request):
        assert "range" not in request.headers and "if-range" not in request.headers
        requests.append(request.url.path)
        if len(requests) == 1:
            return httpx.Response(
                200, stream=original, headers={"ETag": '"old"', "Content-Length": "11"}
            )
        assert original.closed
        fields = {"Content-Length": length, "ETag": tag}
        return httpx.Response(
            200,
            headers={k: v for k, v in fields.items() if v is not None},
            stream=httpx.ByteStream(b"new-body"),
        )

    async def exercise():
        async with fal_artifacts(download) as (first, other):
            for artifact in (first, first, other):
                async with artifact.open() as chunks:
                    assert [chunk async for chunk in chunks] == [b"new-body"]

    asyncio.run(exercise())
    assert requests == ["/artifact", "/artifact", "/artifact", "/other"]


@pytest.mark.req("SP-GEVANNI-36")
@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.req("SP-GEVANNI-53")
@pytest.mark.parametrize(
    "retry,tags", [(True, []), (True, ['W/"new"']), (False, ['"old"', '"new"'])]
)
def test_interrupted_download_without_one_strong_tag_cannot_resume(retry, tags):
    """A missing, weak or ambiguous tag cannot authorize appending another version."""
    fields = [("ETag", tag) for tag in tags]
    media = InterruptedBody()
    responses = [httpx.Response(200, stream=media, headers=fields)]
    if retry:
        responses.insert(
            0, httpx.Response(200, stream=InterruptedBody(b""), headers={"ETag": '"old"'})
        )
    requests = []

    def download(request):
        requests.append(request)
        if len(requests) <= len(responses):
            return responses[len(requests) - 1]
        return httpx.Response(
            206, headers=[*fields, ("Content-Range", "bytes 5-10/11")], content=b"CHANGE"
        )

    async def exercise():
        async with open_fal_artifact(download) as chunks:
            assert await anext(chunks) == b"first"
            with pytest.raises(AcceptedInteractionError) as caught:
                await anext(chunks)
            assert (caught.value.request_id, caught.value.status) == ("r1", "completed")
            assert isinstance(caught.value.cause, TransportError)
            assert caught.value.cause.kind == "ReadError"

    asyncio.run(exercise())
    assert len(requests) == len(responses)
    assert all("range" not in r.headers and "if-range" not in r.headers for r in requests)
    assert all(response.is_closed for response in responses)


@pytest.mark.req("SP-GEVANNI-36")
@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.req("SP-GEVANNI-52")
@pytest.mark.req("SP-GEVANNI-53")
@pytest.mark.parametrize("status", [200, 206, 416])
def test_unusable_range_response_preserves_the_prefix_and_accepted_request(status):
    """A replacement, conflicting range or HTTP failure cannot append a different artifact."""
    media = InterruptedBody()
    replacement = httpx.Response(
        status,
        stream=httpx.ByteStream(b"CHANGE"),
        headers={"ETag": '"v1"', "Content-Range": "bytes 5-10/11", "Content-Length": "7"},
    )
    requests = []

    def download(request):
        requests.append(request.headers.get("Range"))
        if len(requests) == 1:
            return httpx.Response(200, stream=media, headers={"ETag": '"v1"'})
        assert media.closed
        return replacement

    async def exercise():
        async with open_fal_artifact(download) as chunks:
            assert await anext(chunks) == b"first"
            with pytest.raises(AcceptedInteractionError) as caught:
                await anext(chunks)
            assert (caught.value.request_id, caught.value.status) == ("r1", "completed")
            cause = caught.value.cause
            if status == 416:
                assert isinstance(cause, APIError)
                assert cause.status_code == 416 and not cause.retryable
            else:
                assert isinstance(cause, TransportError)
                assert cause.kind == "ReadError"

    asyncio.run(exercise())
    assert requests == [None, "bytes=5-"]
    assert replacement.is_closed


@pytest.mark.req("SP-GEVANNI-36")
@pytest.mark.req("SP-GEVANNI-53")
@pytest.mark.parametrize("prefix", [b"", b"first"])
def test_interrupted_download_retries_the_final_url_after_a_redirect(prefix):
    """The third GET retrieves just the missing bytes directly from the final URL."""
    media = InterruptedBody(prefix)
    downloads = []
    final_url = "https://cdn.test/output"

    def download(request):
        downloads.append(
            (str(request.url), request.headers.get("Range"), request.headers.get("If-Range"))
        )
        if request.url.host == "files.test":
            return httpx.Response(302, headers={"Location": final_url})
        if len(downloads) == 2:
            tag = '"v1"' if prefix else 'W/"v1"'
            return httpx.Response(200, stream=media, headers={"ETag": tag, "Content-Length": "11"})
        if prefix:
            return httpx.Response(
                206, content=b"second", headers={"ETag": '"v1"', "Content-Range": "bytes 5-10/11"}
            )
        return httpx.Response(200, content=b"firstsecond")

    async def exercise():
        async with open_fal_artifact(download) as chunks:
            assert b"".join([chunk async for chunk in chunks]) == b"firstsecond"

    asyncio.run(exercise())
    assert media.closed
    assert downloads == [
        ("https://files.test/artifact", None, None),
        (final_url, None, None),
        (final_url, "bytes=5-", '"v1"') if prefix else (final_url, None, None),
    ]


@pytest.mark.req("SP-GEVANNI-36")
@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.req("SP-GEVANNI-124")
@pytest.mark.parametrize("retry", [False, True])
@pytest.mark.parametrize("status", [204, 206])
def test_full_download_rejects_an_unsolicited_partial_response(retry, status):
    """Only a 200 response to a full GET can supply artifact bytes."""
    partial = httpx.Response(
        status,
        stream=httpx.ByteStream(b"second"),
        headers={"Content-Range": "bytes 5-10/11", "Content-Length": "6", "ETag": '"v1"'},
    )
    downloads = []

    def download(request):
        downloads.append(request)
        assert "Range" not in request.headers
        if retry and len(downloads) == 1:
            return httpx.Response(200, stream=InterruptedBody(b""))
        return partial

    async def exercise():
        async with open_fal_artifact(download) as chunks:
            with pytest.raises(AcceptedInteractionError) as failure:
                await anext(chunks)
            assert (failure.value.request_id, failure.value.status) == ("r1", "completed")
            assert isinstance(failure.value.cause, TransportError)
            assert failure.value.cause.kind == "ReadError"
            assert partial.is_closed

    asyncio.run(exercise())
    assert len(downloads) == (2 if retry else 1)


@pytest.mark.req("SP-GEVANNI-53")
@pytest.mark.parametrize("version", ["same", "changed", "unverified"])
def test_partial_download_only_resumes_the_same_representation(version):
    """A range retry yields the remaining bytes only if the response is the same artifact."""
    media = InterruptedBody()
    downloads = []

    def download(request):
        downloads.append(request)
        if len(downloads) == 1:
            headers = {} if version == "unverified" else {"ETag": '"artifact-v1"'}
            return httpx.Response(200, stream=media, headers=headers)
        assert request.headers["range"] == "bytes=5-"
        assert request.headers["if-range"] == '"artifact-v1"'
        return httpx.Response(
            206,
            content=b"second",
            headers={
                "Content-Range": "bytes 5-10/11",
                "ETag": '"artifact-v1"' if version == "same" else '"replacement"',
            },
        )

    async def exercise():
        async with open_fal_artifact(download) as chunks:
            assert await anext(chunks) == b"first"
            if version == "same":
                assert [chunk async for chunk in chunks] == [b"second"]
            else:
                with pytest.raises(AcceptedInteractionError) as failure:
                    await anext(chunks)
                assert failure.value.request_id == "r1"
                assert isinstance(failure.value.cause, TransportError)

    asyncio.run(exercise())
    assert media.closed
    assert len(downloads) == (1 if version == "unverified" else 2)


@pytest.mark.req("SP-GEVANNI-36")
@pytest.mark.req("SP-GEVANNI-53")
@pytest.mark.parametrize("interrupted", [False, True])
def test_time_spent_by_the_consumer_does_not_use_up_the_download(interrupted):
    """After slow processing the next read continues, or recovers with the whole deadline."""
    now = 0
    media = InterruptedBody() if interrupted else MediaBody()

    def respond(request):
        if "range" not in request.headers:
            return httpx.Response(200, stream=media, headers={"ETag": '"v1"'})
        return httpx.Response(
            206, content=b"second", headers={"ETag": '"v1"', "Content-Range": "bytes 5-10/11"}
        )

    async def exercise():
        nonlocal now
        async with (
            RestClient(
                "https://files.test/",
                retry_policy=RetryPolicy(delay=0, jitter=0),
                transport=httpx.MockTransport(respond),
                clock=lambda: now,
            ) as client,
            aclosing(client.download_chunks("artifact")) as chunks,
        ):
            assert await anext(chunks) == b"first"
            now = 301
            assert [chunk async for chunk in chunks] == [b"second"]
            assert media.closed

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-53")
def test_header_failures_and_range_reads_share_the_artifact_attempt_limit():
    """A header retry and a broken body consume the same three-request allowance."""
    media = InterruptedBody()
    requests = []

    def respond(request):
        requests.append(request)
        if len(requests) == 2:
            return httpx.Response(200, stream=media, headers={"ETag": '"artifact-v1"'})
        if len(requests) == 4:
            return httpx.Response(
                206,
                content=b"second",
                headers={"ETag": '"artifact-v1"', "Content-Range": "bytes 5-10/11"},
            )
        return httpx.Response(503)

    async def exercise():
        async with (
            RestClient(
                "https://files.test/",
                retry_policy=RetryPolicy(attempts=3, delay=0, jitter=0),
                transport=httpx.MockTransport(respond),
            ) as client,
            aclosing(client.download_chunks("artifact")) as chunks,
        ):
            assert await anext(chunks) == b"first"
            with pytest.raises(httpx.HTTPStatusError) as failure:
                await anext(chunks)
            assert failure.value.response.status_code == 503

    asyncio.run(exercise())
    assert len(requests) == 3
    assert requests[2].headers["range"] == "bytes=5-"
    assert media.closed


@pytest.mark.req("SP-GEVANNI-53")
@pytest.mark.parametrize("answered", [True, False])
def test_range_request_has_the_whole_deadline_after_data_arrives(answered):
    """Delivered data renews the time for a resumed request, which still has to end."""
    now = 0.0

    class SlowInterruptedBody(InterruptedBody):
        async def __aiter__(self):
            nonlocal now
            now = 0.9
            async for chunk in super().__aiter__():
                yield chunk

    async def respond(request):
        if "range" not in request.headers:
            return httpx.Response(200, stream=SlowInterruptedBody(), headers={"ETag": '"v1"'})
        await asyncio.sleep(0.3 if answered else 30)
        return httpx.Response(
            206, content=b"second", headers={"ETag": '"v1"', "Content-Range": "bytes 5-10/11"}
        )

    async def exercise():
        async with (
            RestClient(
                "https://files.test/",
                retry_policy=RetryPolicy(deadline=1.0, delay=0, jitter=0),
                transport=httpx.MockTransport(respond),
                clock=lambda: now,
            ) as client,
            aclosing(client.download_chunks("artifact")) as chunks,
        ):
            assert await anext(chunks) == b"first"
            if answered:
                assert await anext(chunks) == b"second"
            else:
                with pytest.raises(httpx.TimeoutException):
                    await anext(chunks)

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-36")
@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.req("SP-GEVANNI-53")
@pytest.mark.parametrize(
    "cut,second_cut,expected_ranges",
    [
        (0, 1, [None, None, "bytes=1-"]),
        (1, 10, [None, "bytes=1-", "bytes=10-"]),
        (10, 11, [None, "bytes=10-", "bytes=10-"]),
        (11, 0, [None, None, None]),
    ],
)
def test_repeated_interruptions_resume_after_the_last_delivered_byte(
    cut, second_cut, expected_ranges
):
    """Only a full retry before any delivery may replace the artifact with another version."""
    original, replacement = b"firstsecond", b"NEW-CONTENT"
    expected = replacement if expected_ranges[1] is None else original
    responses, ranges, received = [], [], bytearray()

    def download(request):
        assert all(response.is_closed for response in responses)
        attempt = len(responses)
        start = len(received)
        data = original if attempt == 0 else expected
        tag = '"old"' if data == original else '"new"'
        ranges.append(request.headers.get("Range"))
        assert ranges == expected_ranges[: attempt + 1]
        assert request.headers.get("If-Range") == (tag if start else None)
        headers = {"ETag": tag, "Content-Length": str(len(data) - start)}
        if start:
            headers["Content-Range"] = f"bytes {start}-10/11"
        if attempt < 2:
            stream = InterruptedBody(data[start : (cut, second_cut)[attempt]])
        else:
            stream = httpx.ByteStream(data[start:])
        response = httpx.Response(206 if start else 200, headers=headers, stream=stream)
        responses.append(response)
        return response

    async def exercise():
        async with open_fal_artifact(download) as chunks:
            async for chunk in chunks:
                received.extend(chunk)
                assert expected.startswith(received)

    asyncio.run(exercise())
    assert received == expected
    assert ranges == expected_ranges
    assert all(response.is_closed for response in responses)
