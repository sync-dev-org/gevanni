"""Public failure types reflect when a request failed and what the backend returned."""

import asyncio
import gzip
import socket
import zlib
from contextlib import aclosing, asynccontextmanager, contextmanager, suppress
from pathlib import Path

import gevanni_cli
import httpx
import pytest
from gevanni_cli import Client, ServiceConnectionError, ServiceError, ServiceResponseError

pytestmark = pytest.mark.req("SP-GEVANNI-201")

SUBMIT = b"POST /api/providers/sample/jobs HTTP/1.1"


def assert_public_error(error, name):
    expected = getattr(gevanni_cli, name, None)
    assert expected is not None and isinstance(error, expected), f"{name} expected, got {error!r}"
    assert name in gevanni_cli.__all__


@pytest.mark.parametrize(
    ("status", "body", "headers", "error_type", "message"),
    [
        (409, b'{"error":{"message":"Job is running"}}', {}, "ServiceError", "Job is running"),
        (409, b"<html>", {}, "ServiceError", "Service request failed (HTTP 409)"),
        (
            409,
            b'{"error":{"type":"accepted_interaction","message":1,"cause":{"message":"Gone"}}}',
            {},
            "ServiceError",
            "Service request failed (HTTP 409): Gone",
        ),
        (
            409,
            b"bad gzip",
            {"content-encoding": "gzip"},
            "ServiceError",
            "Service request failed (HTTP 409)",
        ),
        (
            307,
            b"",
            {"location": "http://127.0.0.1:bad"},
            "ServiceError",
            "Service request failed (HTTP 307)",
        ),
        (202, b"not JSON", {}, "ServiceResponseError", ""),
        (202, b"[]", {}, "ServiceResponseError", ""),
        (202, b"{}", {}, "ServiceResponseError", ""),
        (202, b'{"id":null}', {}, "ServiceResponseError", ""),
        (202, b'{"id":" "}', {}, "ServiceResponseError", ""),
        (204, b"", {}, "ServiceResponseError", ""),
        (202, b"bad gzip", {"content-encoding": "gzip"}, "ServiceResponseError", ""),
    ],
    ids=[
        "rejection-detail",
        "rejection-invalid-json",
        "rejection-invalid-acceptance-text",
        "rejection-invalid-encoding",
        "redirect-invalid-location",
        "invalid-json",
        "non-object",
        "missing-job-id",
        "null-job-id",
        "blank-job-id",
        "no-content",
        "invalid-encoding",
    ],
)
def test_submission_distinguishes_rejection_from_an_unreadable_success(
    status, body, headers, error_type, message
):
    """One submission reports the public exception, HTTP status and any valid rejection detail."""
    requests = []

    async def respond(request):
        requests.append((request.method, request.url.path))
        return httpx.Response(status, headers=headers, stream=httpx.ByteStream(body))

    async def submit():
        async with Client("http://127.0.0.1", transport=httpx.MockTransport(respond)) as client:
            await client.submit_job("sample", {})

    with pytest.raises(Exception) as failure:
        asyncio.run(submit())
    error = failure.value
    assert_public_error(error, error_type)
    assert isinstance(error, ValueError)
    assert isinstance(error, ServiceError) is (status in {307, 409})
    assert error.status_code == status
    if message.startswith("Service request failed"):
        assert str(error) == message
    elif message:
        assert message in str(error)
    assert requests == [("POST", "/api/providers/sample/jobs")]


@pytest.mark.parametrize(
    ("media_type", "data", "expected"),
    [
        ("application/json", b"{}", None),
        ("text/event-stream", b"broken", None),
        ("text/event-stream", b"[]", None),
        ("text/event-stream; charset=utf-8", b'{"status":"running"}', {"status": "running"}),
    ],
    ids=["wrong-media-type", "invalid-json", "non-object", "clean-eof"],
)
def test_events_distinguish_bad_successful_responses_from_clean_eof(media_type, data, expected):
    """SSE exposes a bad media type or data as a response error and lets a valid stream end."""
    requests = []

    def respond(request):
        requests.append((request.method, request.url.path))
        return httpx.Response(
            200, headers={"content-type": media_type}, content=b"data: " + data + b"\n\n"
        )

    async def consume():
        async with Client("http://127.0.0.1", transport=httpx.MockTransport(respond)) as client:
            return [event async for event in client.iter_events("job")]

    if expected is None:
        with pytest.raises(Exception) as failure:
            asyncio.run(consume())
        assert_public_error(failure.value, "ServiceResponseError")
        assert failure.value.status_code == 200
        assert not isinstance(failure.value, ServiceError)
    else:
        assert asyncio.run(consume()) == [expected]
    assert requests == [("GET", "/api/jobs/job/events")]


@pytest.mark.parametrize("operation", ["get_job", "export_job"])
def test_job_operations_reject_no_content(operation, tmp_path):
    """Job snapshots require a JSON object even when the HTTP status indicates success."""
    requests = []

    def respond(request):
        requests.append((request.method, request.url.path))
        return httpx.Response(204)

    async def get_snapshot():
        async with Client("http://127.0.0.1", transport=httpx.MockTransport(respond)) as client:
            if operation == "get_job":
                await client.get_job("job")
            else:
                await client.export_job("job", out=tmp_path)

    with pytest.raises(ServiceResponseError) as failure:
        asyncio.run(get_snapshot())
    assert failure.value.status_code == 204
    assert not list(tmp_path.iterdir())
    assert requests == [("GET", "/api/jobs/job")]


@pytest.mark.parametrize("literal", [b"NaN", b"Infinity", b"-Infinity"])
@pytest.mark.parametrize("source", ["submission", "event"])
def test_responses_reject_non_json_number_literals(literal, source):
    """Submission and SSE reject numbers outside JSON and retain the response status."""
    requests = []
    body = b'{"id":"job","value":' + literal + b"}"

    def respond(request):
        requests.append((request.method, request.url.path))
        if source == "submission":
            return httpx.Response(202, content=body)
        return httpx.Response(
            200, headers={"content-type": "text/event-stream"}, content=b"data: " + body + b"\n\n"
        )

    async def consume():
        async with Client("http://127.0.0.1", transport=httpx.MockTransport(respond)) as client:
            if source == "submission":
                await client.submit_job("sample", {})
            else:
                async with aclosing(client.iter_events("job")) as events:
                    await anext(events)

    with pytest.raises(ServiceResponseError) as failure:
        asyncio.run(consume())
    if source == "submission":
        assert failure.value.status_code == 202
        assert requests == [("POST", "/api/providers/sample/jobs")]
    else:
        assert failure.value.status_code == 200
        assert requests == [("GET", "/api/jobs/job/events")]


@pytest.mark.parametrize(
    ("operation", "status", "body", "expected"),
    [
        ("submit", 202, b'{"id":"job"}', {"id": "job"}),
        ("events", 200, b'data: {"status":"running"}\n\n', [{"status": "running"}]),
        ("download", 200, b"artifact bytes", b"artifact bytes"),
        ("upload", 201, b'{"input":{"digest":"abc"}}', {"input": {"digest": "abc"}}),
        ("delete", 204, b"", {}),
    ],
    ids=["submit", "events", "download", "upload", "delete"],
)
@pytest.mark.parametrize(
    ("coding", "encode"),
    [
        (None, None),
        ("", None),
        ("identity", None),
        ("IDENTITY, identity", None),
        ("gzip", gzip.compress),
        ("deflate", zlib.compress),
        ("GZIP", gzip.compress),
        ("gzip, identity", gzip.compress),
        ("identity, gzip", gzip.compress),
        ("unknown", lambda _: b"opaque"),
    ],
)
def test_success_requires_identity_encoding(
    operation, status, body, expected, coding, encode, tmp_path
):
    """Each request asks for identity and rejects encoded successes before reading any bytes."""
    requests = []
    headers = {"content-type": "text/event-stream"} if operation == "events" else {}
    if coding is not None:
        headers["content-encoding"] = coding
    if encode and body:
        body = encode(body)
    response = httpx.Response(status, headers=headers, stream=httpx.ByteStream(body))

    def respond(request):
        requests.append(request.headers.get("accept-encoding"))
        return response

    async def call():
        async with Client("http://127.0.0.1", transport=httpx.MockTransport(respond)) as client:
            if operation == "submit":
                return await client.submit_job("sample", {})
            if operation == "events":
                return [event async for event in client.iter_events("job")]
            if operation == "download":
                return b"".join([chunk async for chunk in client.download_artifact("job", 1, 1)])
            if operation == "delete":
                return await client.delete_job("job")
            file = tmp_path / "input.bin"
            file.write_bytes(b"file content")
            return await client.upload_input(file)

    if encode is None:
        assert asyncio.run(call()) == expected
    else:
        with pytest.raises(ServiceResponseError) as failure:
            asyncio.run(call())
        assert failure.value.status_code == status
        assert not response.is_stream_consumed
    assert response.is_closed
    assert requests == ["identity"]


def test_encoded_rejection_reports_only_the_http_status():
    """A readable gzip error message is ignored without consuming the response stream."""
    requests = []
    body = gzip.compress(b'{"error":{"message":"Job is running"}}')
    response = httpx.Response(
        409, headers={"content-encoding": "gzip"}, stream=httpx.ByteStream(body)
    )

    def respond(request):
        requests.append(request.headers.get("accept-encoding"))
        return response

    async def submit():
        async with Client("http://127.0.0.1", transport=httpx.MockTransport(respond)) as client:
            await client.submit_job("sample", {})

    with pytest.raises(ServiceError) as failure:
        asyncio.run(submit())
    assert failure.value.status_code == 409
    assert str(failure.value) == "Service request failed (HTTP 409)"
    assert not response.is_stream_consumed
    assert response.is_closed
    assert requests == ["identity"]


class ResponseStream(httpx.AsyncByteStream):
    def __init__(self, body, *, close_error=None, read_error=None):
        self.body = body
        self.read_error = read_error
        self.close_error = close_error
        self.closes = 0

    async def __aiter__(self):
        if self.body:
            yield self.body
        if self.read_error:
            raise self.read_error

    async def aclose(self):
        self.closes += 1
        if self.close_error:
            raise self.close_error


@pytest.mark.parametrize(
    ("status", "cause"),
    [(409, asyncio.IncompleteReadError(b"partial", 20)), (404, ValueError("stream failed"))],
)
def test_rejection_keeps_the_status_and_original_body_read_error(status, cause):
    """A failed read of a rejection exposes only the status, even during schema lookup."""
    requests = []
    stream = ResponseStream(b'{"error":{"message":"unverified"}}', read_error=cause)

    def respond(request):
        requests.append((request.method, request.url.path, request.headers["accept-encoding"]))
        return httpx.Response(status, stream=stream)

    async def request():
        async with Client("http://127.0.0.1", transport=httpx.MockTransport(respond)) as client:
            if status == 404:
                await client.upload_job_inputs("sample", {"app_id": "sample"})
            else:
                await client.submit_job("sample", {})

    with pytest.raises(ServiceError) as failure:
        asyncio.run(request())
    assert failure.value.status_code == status
    assert failure.value.__cause__ is cause
    assert str(failure.value) == f"Service request failed (HTTP {status})"
    assert stream.closes == 1
    method, endpoint = ("GET", "schema") if status == 404 else ("POST", "jobs")
    assert requests == [(method, f"/api/providers/sample/{endpoint}", "identity")]


@pytest.fixture
def image_file(tmp_path):
    path = tmp_path / "image.bin"
    path.write_bytes(b"input bytes")
    return path


async def upload_image(path, respond, *, job_input=True):
    async with Client("http://127.0.0.1", transport=httpx.MockTransport(respond)) as client:
        if job_input:
            job = {"app_id": "model", "parameters": {"image": path.name}}
            await client.upload_job_inputs("sample", job, base_dir=path.parent)
        else:
            await client.upload_input(path)


@pytest.mark.parametrize("phase", ["open", "read", "send", "receive"])
def test_job_upload_identifies_only_local_input_failures(image_file, monkeypatch, phase):
    """Only failures opening or reading the file identify the input field and filename."""
    cause = OSError("unavailable")
    requests = []
    original = Path.open

    def open_input(file, mode):
        assert file == image_file
        if phase == "open":
            raise cause
        source = original(file, mode)
        read = source.read

        def read_input(size):
            assert size > 0
            if phase == "read":
                raise cause
            return read(size)

        source.read = read_input
        return source

    def respond(request):
        requests.append(request.method)
        if request.method == "GET":
            return httpx.Response(200, json={"properties": {"image": {"format": "path"}}})
        assert b"input bytes" in request.content
        if phase == "send":
            raise cause
        return httpx.Response(201, stream=ResponseStream(b"{", read_error=cause))

    monkeypatch.setattr(Path, "open", open_input)
    if phase in {"open", "read"}:
        with pytest.raises(ValueError, match=r"parameters\.image.*image\.bin.*unavailable"):
            asyncio.run(upload_image(image_file, respond))
        assert requests == ["GET"]
    else:
        with pytest.raises(OSError) as failure:
            asyncio.run(upload_image(image_file, respond))
        assert failure.value is cause
        assert requests == ["GET", "POST"]


@pytest.mark.parametrize("phase", ["send", "receive", "schema", "upload"])
def test_job_upload_adds_model_guidance_only_for_a_schema_rejection(image_file, phase):
    """An actual schema 404 identifies the model. Transport and upload errors keep their origin."""
    cause = ServiceError("transport", 404)

    def respond(request):
        if phase == "send":
            raise cause
        if phase == "receive":
            return httpx.Response(200, stream=ResponseStream(b"{", read_error=cause))
        if phase == "upload" and request.method == "GET":
            return httpx.Response(200, json={"properties": {"image": {"format": "path"}}})
        return httpx.Response(404, json={"error": {"message": "missing"}})

    with pytest.raises(ServiceError) as failure:
        asyncio.run(upload_image(image_file, respond))
    assert failure.value.status_code == 404
    if phase in {"send", "receive"}:
        assert failure.value is cause
    else:
        assert "missing" in str(failure.value)
        assert ("Unknown model" in str(failure.value)) == (phase == "schema")


@pytest.mark.parametrize("job_input", [False, True])
def test_upload_rejection_survives_input_close_failure(image_file, monkeypatch, job_input):
    """Closing a direct or a job input preserves the rejection and its interrupted read."""
    cause = httpx.ReadError("lost error body")
    closed = []
    original = Path.open

    @contextmanager
    def open_input(file, mode):
        try:
            with original(file, mode) as source:
                yield source
        finally:
            closed.append(file)
            raise OSError("close failed")

    def respond(request):
        if request.method == "GET":
            return httpx.Response(200, json={"properties": {"image": {"format": "path"}}})
        return httpx.Response(409, stream=ResponseStream(b"{", read_error=cause))

    monkeypatch.setattr(Path, "open", open_input)
    with pytest.raises(ServiceError) as failure:
        asyncio.run(upload_image(image_file, respond, job_input=job_input))
    assert failure.value.status_code == 409
    assert failure.value.__cause__ is cause
    assert closed == [image_file]


@pytest.mark.parametrize("failure_type", [None, OSError, asyncio.CancelledError])
def test_download_preserves_iterator_failures_on_close(failure_type):
    """A download preserves a failure sent into the iterator and reports a lone close error."""
    cause = httpx.CloseError("close failed")
    stream = ResponseStream(b"partial", close_error=cause)
    transport = httpx.MockTransport(lambda request: httpx.Response(200, stream=stream))
    primary = failure_type("interrupted") if failure_type else None

    async def consume():
        async with Client("http://127.0.0.1", transport=transport) as client:
            chunks = client.download_artifact("job", 1, 1)
            assert await anext(chunks) == b"partial"
            if primary is None:
                await chunks.aclose()
            else:
                await chunks.athrow(primary)

    with pytest.raises(failure_type or ServiceConnectionError) as failure:
        asyncio.run(consume())
    if primary is None:
        assert isinstance(failure.value, ServiceConnectionError)
        assert failure.value.__cause__ is cause
        assert failure.value.request_not_sent is False
    else:
        assert failure.value is primary
    assert stream.closes == 1


async def export_artifacts(out, respond, numbers):
    artifacts = [{"number": n, "url": f"/{n}"} for n in numbers]
    snapshot = {"id": "job", "job": {}, "tasks": [{"number": 1, "artifacts": artifacts}]}
    async with Client("http://127.0.0.1", transport=httpx.MockTransport(respond)) as client:
        await client.export_job("job", out=out, snapshot=snapshot)


@pytest.mark.parametrize("secondary", ["response", "file", "cancel"])
def test_export_preserves_write_failure_unless_cancelled(tmp_path, monkeypatch, secondary):
    """A failed write survives file and response cleanup unless a new cancellation arrives."""
    primary = OSError("write failed")
    close = asyncio.CancelledError() if secondary == "cancel" else httpx.CloseError("close")
    stream = ResponseStream(b"partial", close_error=close if secondary != "file" else None)
    original = Path.open

    def open_output(file, mode):
        output = original(file, mode)
        write, finish = output.write, output.close

        def fail_write(chunk):
            write(chunk)
            raise primary

        def fail_close():
            finish()
            raise OSError("close failed")

        output.write = fail_write
        if secondary == "file":
            output.close = fail_close
        return output

    def respond(request):
        return httpx.Response(200, stream=stream)

    monkeypatch.setattr(Path, "open", open_output)
    expected = close if secondary == "cancel" else primary
    with pytest.raises(type(expected)) as failure:
        asyncio.run(export_artifacts(tmp_path, respond, [1]))
    assert failure.value is expected
    assert stream.closes == 1
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("blocked", ["1-3.bin", "1-2.bin"])
def test_export_attempts_all_deletions_after_cancellation(tmp_path, monkeypatch, blocked):
    """A failed deletion leaves only that file and preserves cancellation of the download."""
    original = Path.unlink

    def unlink(file, **kwargs):
        if file.name == blocked:
            raise PermissionError("still in use")
        original(file, **kwargs)

    class CancelledDownload(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b"partial"
            task = asyncio.current_task()
            assert task is not None
            task.cancel()
            await asyncio.sleep(0)

    def respond(request):
        if request.url.path.endswith("/3"):
            return httpx.Response(200, stream=CancelledDownload())
        return httpx.Response(200, content=b"data")

    async def cancel():
        task = asyncio.create_task(export_artifacts(tmp_path, respond, [1, 2, 3]))
        with pytest.raises(asyncio.CancelledError):
            await task
        assert task.cancelled()

    monkeypatch.setattr(Path, "unlink", unlink)
    asyncio.run(cancel())
    assert [p.name for p in (tmp_path / "job").iterdir()] == [blocked]


class ClosingTransport(httpx.MockTransport):
    def __init__(self, handler, close_error):
        super().__init__(handler)
        self.close_error = close_error
        self.closes = 0

    async def __aexit__(self, *details):
        self.exit_details = details
        await super().__aexit__(*details)

    async def aclose(self):
        self.closes += 1
        if self.close_error:
            raise self.close_error


@pytest.fixture(params=[False, True], ids=["closed", "close-error"])
def close_error(request):
    return httpx.CloseError("close failed") if request.param else None


@pytest.mark.parametrize(
    ("status", "cause_type", "expected"),
    [
        (409, None, ServiceError),
        (202, None, ServiceResponseError),
        (202, httpx.ReadError, ServiceConnectionError),
        (202, asyncio.IncompleteReadError, asyncio.IncompleteReadError),
        (None, OSError, OSError),
        (None, asyncio.CancelledError, asyncio.CancelledError),
    ],
    ids=["rejection", "missing-id", "read", "native-read", "local", "cancel"],
)
def test_client_exit_preserves_submission_failures(status, cause_type, expected, close_error):
    """A transport close failure preserves the original exception and its delivery information."""
    requests = []
    cause = None
    if cause_type is asyncio.IncompleteReadError:
        cause = cause_type(b"{}", 10)
    elif cause_type:
        cause = cause_type("interrupted")
    stream = ResponseStream(b"{}", read_error=cause)

    def respond(request):
        requests.append((request.method, request.url.path, request.headers["accept-encoding"]))
        if status is None:
            raise cause
        return httpx.Response(status, stream=stream)

    transport = ClosingTransport(respond, close_error)
    with pytest.raises(expected) as failure:
        asyncio.run(submit_to(transport=transport))
    error = failure.value
    if expected is ServiceConnectionError:
        assert error.request_not_sent is False
        assert error.__cause__ is cause
    elif cause is not None:
        assert error is cause
    else:
        assert error.status_code == status
    exc_type, exc, traceback = transport.exit_details
    assert exc_type is type(error) and exc is error and traceback is not None
    assert requests == [("POST", "/api/providers/sample/jobs", "identity")]
    assert stream.closes == int(status is not None)
    assert transport.closes == 1


@pytest.mark.parametrize("cancel_during", [None, "response", "client"])
def test_client_exit_propagates_new_cancellation_during_cleanup(cancel_during):
    """Only a new cancellation can replace a read failure when both closes fail."""
    cause = httpx.ReadError("lost response")
    cancellation = asyncio.CancelledError("cancel during cleanup")
    stream = ResponseStream(
        b"{",
        read_error=cause,
        close_error=cancellation if cancel_during == "response" else OSError("response close"),
    )
    transport = ClosingTransport(
        lambda request: httpx.Response(202, stream=stream),
        cancellation if cancel_during == "client" else OSError("transport close"),
    )

    expected = asyncio.CancelledError if cancel_during else ServiceConnectionError
    with pytest.raises(expected) as failure:
        asyncio.run(submit_to(transport=transport))
    if cancel_during:
        assert failure.value is cancellation
    else:
        assert failure.value.__cause__ is cause
        assert failure.value.request_not_sent is False
    assert stream.closes == transport.closes == 1


def test_client_exit_reports_a_transport_failure_after_success():
    """A transport failure on exit reaches the caller after a successful submission."""
    cause = httpx.CloseError("transport close")
    transport = ClosingTransport(lambda request: httpx.Response(202, json={"id": "job"}), cause)

    async def submit():
        async with Client("http://127.0.0.1", transport=transport) as client:
            assert await client.submit_job("sample", {}) == {"id": "job"}

    with pytest.raises(httpx.CloseError) as failure:
        asyncio.run(submit())
    assert failure.value is cause
    assert transport.exit_details == (None, None, None)
    assert transport.closes == 1


@pytest.mark.parametrize(
    ("status", "encoded", "expected"),
    [(409, True, ServiceError), (409, False, ServiceError), (202, True, ServiceResponseError)],
    ids=["encoded-rejection", "truncated-rejection", "encoded-acceptance"],
)
def test_submission_preserves_the_first_failure_on_close(status, encoded, expected, close_error):
    """Closing a rejected or encoded submission response preserves its failure and status."""
    requests = []
    headers = {"content-encoding": "gzip"} if encoded else {}
    stream = ResponseStream(
        gzip.compress(b"{}") if encoded else b'{"error":',
        close_error=close_error,
        read_error=None if encoded else httpx.ReadError("cut short"),
    )

    def respond(request):
        requests.append((request.method, request.url.path, request.headers["accept-encoding"]))
        return httpx.Response(status, headers=headers, stream=stream)

    with pytest.raises(expected) as failure:
        asyncio.run(submit_to(transport=httpx.MockTransport(respond)))
    assert failure.value.status_code == status
    if not encoded:
        assert failure.value.__cause__ is stream.read_error
    assert stream.closes == 1
    assert requests == [("POST", "/api/providers/sample/jobs", "identity")]


@pytest.mark.parametrize(
    ("media", "body", "cause", "expected"),
    [
        ("application/json", b"{}", None, ServiceResponseError),
        ("text/event-stream", b"data: []\n\n", None, ServiceResponseError),
        ("text/event-stream", b"", asyncio.CancelledError, asyncio.CancelledError),
        ("text/event-stream", b"", httpx.ReadError, ServiceConnectionError),
    ],
    ids=["wrong-media-type", "invalid-event", "cancel", "disconnect"],
)
def test_events_preserve_the_first_failure_on_close(media, body, cause, expected, close_error):
    """Closing SSE preserves a bad response, the original read error or cancellation."""
    read_error = cause("interrupted") if cause else None
    stream = ResponseStream(body, close_error=close_error, read_error=read_error)

    def respond(request):
        assert request.headers["accept-encoding"] == "identity"
        return httpx.Response(200, headers={"content-type": media}, stream=stream)

    async def consume():
        async with Client("http://127.0.0.1", transport=httpx.MockTransport(respond)) as client:
            await anext(client.iter_events("job"))

    with pytest.raises(expected) as failure:
        asyncio.run(consume())
    if expected is ServiceResponseError:
        assert failure.value.status_code == 200
    elif expected is ServiceConnectionError:
        assert failure.value.request_not_sent is False
        assert failure.value.__cause__ is read_error
    else:
        assert failure.value is read_error
    assert stream.closes == 1


def test_closing_an_event_stream_can_be_the_first_failure():
    """A failed close after a valid event is a communication failure."""
    stream = ResponseStream(
        b'data: {"status":"completed"}\n\n', close_error=httpx.CloseError("close failed")
    )

    def respond(request):
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, stream=stream)

    async def consume():
        async with (
            Client("http://127.0.0.1", transport=httpx.MockTransport(respond)) as client,
            aclosing(client.iter_events("job")) as events,
        ):
            assert await anext(events) == {"status": "completed"}

    with pytest.raises(ServiceConnectionError) as failure:
        asyncio.run(consume())
    assert failure.value.request_not_sent is False
    assert isinstance(failure.value.__cause__, httpx.CloseError)
    assert stream.closes == 1


@pytest.mark.parametrize(
    ("coding", "body"),
    [("gzip", gzip.compress(b"artifact bytes")), ("unknown", b"opaque")],
    ids=["gzip", "unknown"],
)
def test_transport_cannot_enable_encoded_artifacts(coding, body):
    """A transport changing Accept-Encoding and buffering the response cannot enable a coding."""

    async def respond(request):
        request.headers["accept-encoding"] = coding
        response = httpx.Response(
            200, headers={"content-encoding": coding}, stream=httpx.ByteStream(body)
        )
        await response.aread()
        return response

    async def download():
        async with (
            Client("http://127.0.0.1", transport=httpx.MockTransport(respond)) as client,
            aclosing(client.download_artifact("job", 1, 1)) as chunks,
        ):
            await anext(chunks)

    with pytest.raises(ServiceResponseError) as failure:
        asyncio.run(download())
    assert failure.value.status_code == 200


@pytest.mark.parametrize(
    "cause_type", [httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout, httpx.WriteError]
)
def test_custom_transport_failures_leave_delivery_unknown(cause_type):
    """With a supplied transport, even a connection error can follow a submission attempt."""
    requests = []
    cause = cause_type("transport failed")

    def respond(request):
        requests.append((request.method, request.url.path))
        raise cause

    async def submit():
        async with Client("http://127.0.0.1", transport=httpx.MockTransport(respond)) as client:
            await client.submit_job("sample", {})

    with pytest.raises(Exception) as failure:
        asyncio.run(submit())
    assert_public_error(failure.value, "ServiceConnectionError")
    assert not isinstance(failure.value, (httpx.HTTPError, ValueError))
    assert failure.value.request_not_sent is False
    assert failure.value.__cause__ is cause
    assert requests == [("POST", "/api/providers/sample/jobs")]


@pytest.fixture
def short_http_timeouts(monkeypatch):
    """Set bounded timeouts and one connection at the HTTPX boundary for loopback tests."""
    async_client = httpx.AsyncClient

    def connect(*args, **kwargs):
        kwargs.update(
            trust_env=False,
            timeout=httpx.Timeout(0.4),
            limits=httpx.Limits(max_connections=1),
        )
        return async_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", connect)


@asynccontextmanager
async def backend_socket(handler):
    async def handle(reader, writer):
        try:
            await handler(reader, writer)
        finally:
            writer.close()
            with suppress(OSError):
                await writer.wait_closed()

    tasks = []

    def accept(reader, writer):
        tasks.append(asyncio.create_task(handle(reader, writer)))

    server = await asyncio.start_server(accept, "127.0.0.1", 0)
    async with server:
        try:
            yield server.sockets[0].getsockname()[1]
        finally:
            for task in tasks:
                task.cancel()
            for task in tasks:
                with suppress(asyncio.CancelledError):
                    await task


async def read_request(reader):
    request, *headers = (await reader.readuntil(b"\r\n\r\n")).split(b"\r\n")
    for header in headers:
        if header.lower().startswith(b"content-length:"):
            return request, await reader.readexactly(int(header.split(b":", 1)[1]))
    return request, b""


async def submit_to(url="http://127.0.0.1", *, transport=None):
    async with Client(url, transport=transport) as client:
        await client.submit_job("sample", {})


def test_write_timeout_after_sending_part_of_the_post(short_http_timeouts):
    """A stalled write after the server reads part of the POST leaves delivery unknown."""
    requests = []

    async def read_prefix(reader, writer):
        writer.get_extra_info("socket").setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
        headers = (await reader.readuntil(b"\r\n\r\n")).split(b"\r\n")
        body = await reader.readexactly(64)
        requests.append((headers[0], body))
        # Hold the connection open without draining the rest of the request.
        await asyncio.Event().wait()

    async def submit():
        async with (
            backend_socket(read_prefix) as port,
            Client(f"http://127.0.0.1:{port}") as client,
        ):
            with pytest.raises(Exception) as failure:
                await client.submit_job("sample", {"prompt": "x" * (8 * 1024 * 1024)})
        assert_public_error(failure.value, "ServiceConnectionError")
        assert failure.value.request_not_sent is False
        assert isinstance(failure.value.__cause__, httpx.WriteTimeout)

    asyncio.run(submit())
    ((request, body),) = requests
    assert request == SUBMIT
    # HTTPX 0.27 writes a space after the colon, and later versions do not.
    assert body.replace(b" ", b"").rstrip(b"x") == b'{"prompt":"'


def test_refused_connection_leaves_submission_unsent(short_http_timeouts):
    """The default transport reports an unsent submission when TCP refuses the connection."""
    with socket.socket() as port:
        port.bind(("127.0.0.1", 0))
        address = f"http://127.0.0.1:{port.getsockname()[1]}"
    with pytest.raises(Exception) as failure:
        asyncio.run(submit_to(address))
    assert_public_error(failure.value, "ServiceConnectionError")
    assert failure.value.request_not_sent is True
    assert isinstance(failure.value.__cause__, httpx.ConnectError)


def test_tls_handshake_timeout_leaves_submission_unsent(short_http_timeouts):
    """The default transport times out during TLS before sending any HTTP request."""
    handshakes = []

    async def stall(reader, writer):
        handshakes.append(await reader.read(65536))
        await reader.read()

    async def submit():
        async with backend_socket(stall) as port:
            with pytest.raises(Exception) as failure:
                await submit_to(f"https://127.0.0.1:{port}")
            assert_public_error(failure.value, "ServiceConnectionError")
            assert failure.value.request_not_sent is True
            assert isinstance(failure.value.__cause__, httpx.ConnectTimeout)

    asyncio.run(submit())
    assert len(handshakes) == 1 and handshakes[0].startswith(b"\x16")
    assert SUBMIT not in handshakes[0]


def test_pool_timeout_leaves_submission_unsent(short_http_timeouts):
    """A busy default connection pool times out before writing a second request."""
    requests = []

    async def submit():
        occupied = asyncio.Event()
        release = asyncio.Event()

        async def hold(reader, writer):
            requests.append(await read_request(reader))
            writer.write(
                b"HTTP/1.1 200 OK\r\nContent-Length: 100\r\n"
                b"Content-Type: text/event-stream\r\n\r\ndata: {}\n\n"
            )
            await writer.drain()
            await release.wait()

        async with backend_socket(hold) as port, Client(f"http://127.0.0.1:{port}") as client:

            async def hold_connection():
                async with aclosing(client.iter_events("hold")) as events:
                    await anext(events)
                    occupied.set()
                    await release.wait()

            holding = asyncio.create_task(hold_connection())
            try:
                await asyncio.wait_for(occupied.wait(), 2)
                with pytest.raises(Exception) as failure:
                    await client.submit_job("sample", {})
                assert_public_error(failure.value, "ServiceConnectionError")
                assert failure.value.request_not_sent is True
                assert isinstance(failure.value.__cause__, httpx.PoolTimeout)
            finally:
                release.set()
                await holding

    asyncio.run(submit())
    assert requests == [(b"GET /api/jobs/hold/events HTTP/1.1", b"")]


@pytest.mark.parametrize(
    ("reply", "cause_type"),
    [
        (b"", httpx.RemoteProtocolError),
        (None, httpx.ReadTimeout),
        (b"HTTP/1.1 202 Accepted\r\nContent-Length: 20\r\n\r\n{", httpx.RemoteProtocolError),
        (b"HTTP/1.1 409 Conflict\r\nContent-Length: 20\r\n\r\n{", httpx.RemoteProtocolError),
    ],
    ids=["closed-before-status", "timed-out-before-status", "truncated-success", "truncated-error"],
)
def test_submission_reports_the_phase_of_a_lost_response(short_http_timeouts, reply, cause_type):
    """A lost response after one POST retains a known error status or reports uncertain delivery."""
    requests = []

    async def respond(reader, writer):
        requests.append(await read_request(reader))
        if reply is None:
            await reader.read()
        else:
            writer.write(reply)
            await writer.drain()

    async def submit():
        async with backend_socket(respond) as port:
            with pytest.raises(Exception) as failure:
                await submit_to(f"http://127.0.0.1:{port}")
        error = failure.value
        if reply and b"409 Conflict" in reply:
            assert_public_error(error, "ServiceError")
            assert error.status_code == 409
            assert str(error) == "Service request failed (HTTP 409)"
        else:
            assert_public_error(error, "ServiceConnectionError")
            assert error.request_not_sent is False
        assert isinstance(error.__cause__, cause_type)

    asyncio.run(submit())
    assert requests == [(SUBMIT, b"{}")]


def test_sse_disconnect_after_delivering_an_event(short_http_timeouts):
    """SSE yields a received event before reporting a later disconnect."""
    requests = []

    async def respond(reader, writer):
        requests.append(await read_request(reader))
        writer.write(
            b"HTTP/1.1 200 OK\r\nContent-Length: 100\r\n"
            b'Content-Type: text/event-stream\r\n\r\ndata: {"status":"running"}\n\n'
        )
        await writer.drain()

    async def consume():
        async with (
            backend_socket(respond) as port,
            Client(f"http://127.0.0.1:{port}") as client,
            aclosing(client.iter_events("job")) as events,
        ):
            assert await anext(events) == {"status": "running"}
            with pytest.raises(Exception) as failure:
                await anext(events)
        assert_public_error(failure.value, "ServiceConnectionError")
        assert failure.value.request_not_sent is False
        assert isinstance(failure.value.__cause__, httpx.RemoteProtocolError)

    asyncio.run(consume())
    assert requests == [(b"GET /api/jobs/job/events HTTP/1.1", b"")]


def test_local_failures_and_cancellation_keep_their_types(tmp_path):
    """Input validation, missing files, invalid URLs and cancellation keep their original types."""
    requests = []

    def respond(request):
        requests.append((request.method, request.url.path))
        raise asyncio.CancelledError

    async def exercise():
        async with Client("http://127.0.0.1", transport=httpx.MockTransport(respond)) as client:
            with pytest.raises(ValueError, match="job ID"):
                await client.get_job("")
            with pytest.raises(FileNotFoundError):
                await client.upload_input(tmp_path / "missing")
            with pytest.raises(asyncio.CancelledError):
                await client.submit_job("sample", {})

    with pytest.raises(httpx.InvalidURL):
        Client("http://127.0.0.1:bad")
    asyncio.run(exercise())
    assert requests == [("POST", "/api/providers/sample/jobs")]
