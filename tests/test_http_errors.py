import asyncio

import httpx
import pytest
from provider_example import ExampleConfig, ExampleModel, ExampleProvider

from gevanni.core import APIError
from gevanni.server import Job, Session


def sample_parser(shape, calls):
    def parse(status, body, headers):
        from gevanni.core.errors import HTTPErrorDetails

        calls.append((status, body, dict(headers)))
        request_id = headers.get("x-request-id")
        if shape in {"google", "openai"}:
            detail = body["error"]
            return HTTPErrorDetails(
                code=detail["code"],
                message=detail["message"],
                request_id=request_id,
                retryable=status == 429 and detail["code"] != "insufficient_quota",
            )
        if shape == "topaz":
            return HTTPErrorDetails(body["errorCode"], body["message"], request_id, False)
        detail = body["detail"]
        if shape == "fal":
            return HTTPErrorDetails(
                detail[0]["type"],
                detail[0]["msg"],
                request_id,
                headers.get("x-fal-needs-retry") == "1",
            )
        return HTTPErrorDetails(
            detail["code"],
            detail["message"],
            request_id,
            detail["retryable"],
            detail["retry_after_seconds"],
        )

    return parse


SAMPLES = [
    ("google", 429, {"error": {"code": 429, "message": "busy"}}, {}, 429, "busy", True, None),
    (
        "openai",
        429,
        {"error": {"code": "insufficient_quota", "message": "billing limit"}},
        {},
        "insufficient_quota",
        "billing limit",
        False,
        None,
    ),
    (
        "topaz",
        400,
        {"errorCode": "INVALID_INPUT", "message": "invalid image", "errors": []},
        {},
        "INVALID_INPUT",
        "invalid image",
        False,
        None,
    ),
    (
        "fal",
        422,
        {"detail": [{"type": "overloaded", "msg": "worker busy"}]},
        {"X-Fal-Needs-Retry": "1"},
        "overloaded",
        "worker busy",
        True,
        None,
    ),
    (
        "higgsfield",
        503,
        {
            "detail": {
                "code": "temporarily_unavailable",
                "message": "try later",
                "retryable": True,
                "retry_after_seconds": 3,
            }
        },
        {},
        "temporarily_unavailable",
        "try later",
        True,
        3,
    ),
]


@pytest.mark.req("SP-GEVANNI-52")
@pytest.mark.parametrize("shape,status,body,headers,code,message,retryable,wait", SAMPLES)
def test_declared_error_formats_become_typed_session_failures(
    shape, status, body, headers, code, message, retryable, wait
):
    """Provider declarations expose each error format through the same safe exception fields."""
    calls = []

    class SampleProvider(ExampleProvider):
        parse_error = staticmethod(sample_parser(shape, calls))

    def respond(request):
        return httpx.Response(status, json=body, headers={**headers, "X-Request-ID": "provider-id"})

    async def exercise():
        async with Session(
            SampleProvider,
            config=ExampleConfig(api_key="test-key"),
            transport=httpx.MockTransport(respond),
        ) as session:
            with pytest.raises(APIError) as caught:
                await session.run(Job(app_id=ExampleModel.app_id, parameters={"prompt": "draw"}))
        error = caught.value
        assert (error.status_code, error.code, error.message) == (status, code, message)
        assert (error.request_id, error.retryable, error.retry_after) == (
            "provider-id",
            retryable,
            wait,
        )

    asyncio.run(exercise())
    assert len(calls) == 1
    assert calls[0][:2] == (status, body)


@pytest.mark.req("SP-GEVANNI-52")
@pytest.mark.req("SP-GEVANNI-53")
@pytest.mark.parametrize("shape,status,body,headers,code,message,retryable,wait", SAMPLES)
def test_same_parsed_error_controls_retries_and_final_public_attributes(
    shape, status, body, headers, code, message, retryable, wait
):
    """A parsed provider failure controls retry eligibility and is reused for the public error."""
    from gevanni.core.errors import public_error
    from gevanni.core.http import RestClient, RetryPolicy

    requests, calls, delays = [], [], []

    async def sleep(delay):
        delays.append(delay)

    def respond(request):
        requests.append(request)
        return httpx.Response(status, json=body, headers={**headers, "X-Request-ID": "provider-id"})

    async def exercise():
        async with RestClient(
            "https://api.test/",
            error_parser=sample_parser(shape, calls),
            retry_policy=RetryPolicy(attempts=2, delay=0.1, jitter=0.5),
            random=lambda: 0.5,
            sleep=sleep,
            transport=httpx.MockTransport(respond),
        ) as client:
            with pytest.raises(httpx.HTTPStatusError) as caught:
                await client.request("GET", "status", retry=True)
            error = public_error(caught.value, ())
            assert isinstance(error, APIError)
            assert (
                error.code,
                error.message,
                error.request_id,
                error.retryable,
                error.retry_after,
            ) == (code, message, "provider-id", retryable, wait)

    asyncio.run(exercise())
    assert len(calls) == len(requests) == (2 if retryable else 1)
    assert delays == ([max(0.1, wait or 0) + 0.25] if retryable else [])


@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.req("SP-GEVANNI-52")
def test_parsed_error_attributes_and_accepted_causes_redact_provider_secrets(monkeypatch):
    """New request IDs and provider details are redacted even inside accepted failures."""
    from gevanni.core import AcceptedInteractionError
    from gevanni.core.errors import HTTPErrorDetails

    key = "synthetic-private-key"

    class SampleProvider(ExampleProvider):
        @staticmethod
        def parse_error(status, body, headers):
            return HTTPErrorDetails(key, key, key, False, 2)

    def respond(request):
        if request.method == "POST":
            return httpx.Response(200, json={"id": "accepted", "state": "waiting"})
        return httpx.Response(401)

    async def sleep(delay):
        pass

    monkeypatch.setattr(asyncio, "sleep", sleep)

    async def exercise():
        async with Session(
            SampleProvider,
            config=ExampleConfig(api_key=key),
            transport=httpx.MockTransport(respond),
        ) as session:
            with pytest.raises(AcceptedInteractionError) as caught:
                await session.run(Job(app_id=ExampleModel.app_id, parameters={"prompt": "draw"}))
        cause = caught.value.cause
        assert isinstance(cause, APIError)
        assert (cause.code, cause.message, cause.request_id) == ("[REDACTED]",) * 3
        assert (cause.retryable, cause.retry_after) == (False, 2)
        assert key not in str(caught.value)

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-52")
@pytest.mark.parametrize("provider_name", ["gemini", "vertex-ai"])
@pytest.mark.parametrize(
    "body,code,message",
    [
        ({"error": {"code": "DENIED", "message": "no access"}}, "DENIED", "no access"),
        ({"error": {"code": True, "message": 7}}, None, None),
        ({"error": "wrong shape"}, None, None),
        (None, None, None),
    ],
)
def test_google_declarations_preserve_existing_error_details(provider_name, body, code, message):
    """Both Google providers preserve code and message and expose provider request IDs."""
    from gevanni.core.providers.gemini import GeminiProvider
    from gevanni.core.providers.vertex_ai import VertexAIProvider

    provider = GeminiProvider if provider_name == "gemini" else VertexAIProvider
    details = provider.parse_error(401, body, httpx.Headers({"x-request-id": "google-id"}))
    assert (details.code, details.message, details.request_id, details.retryable) == (
        code,
        message,
        "google-id",
        False,
    )


@pytest.mark.req("SP-GEVANNI-52")
@pytest.mark.req("SP-GEVANNI-53")
@pytest.mark.parametrize("provider_name", ["gemini", "vertex-ai"])
@pytest.mark.parametrize(
    "status,code,retryable",
    [
        (429, "quota_exceeded", False),
        (429, "rate_limit_exceeded", True),
        (501, "unimplemented", False),
        (504, "deadline_exceeded", False),
    ],
)
def test_google_error_codes_control_retries_and_public_failure_details(
    provider_name, status, code, retryable
):
    """Google parsers retry rate limits and reject quota, capability and deadline failures."""
    from gevanni.core.errors import public_error
    from gevanni.core.http import RestClient, RetryPolicy
    from gevanni.core.providers.gemini import GeminiProvider
    from gevanni.core.providers.vertex_ai import VertexAIProvider

    provider = GeminiProvider if provider_name == "gemini" else VertexAIProvider
    requests, waits = [], []

    async def sleep(delay):
        waits.append(delay)

    def respond(request):
        requests.append(request)
        return httpx.Response(
            status,
            json={"error": {"code": code, "message": "provider failure"}},
            headers={"Retry-After": "2", "X-Request-ID": "google-request"},
        )

    async def exercise():
        async with RestClient(
            "https://api.test/",
            error_parser=provider.parse_error,
            transport=httpx.MockTransport(respond),
            retry_policy=RetryPolicy(attempts=3, delay=0, jitter=0),
            sleep=sleep,
        ) as client:
            with pytest.raises(httpx.HTTPStatusError) as caught:
                await client.request("GET", "status", retry=True)
            error = public_error(caught.value, ())
            assert isinstance(error, APIError)
            assert (error.status_code, error.code, error.message, error.request_id) == (
                status,
                code,
                "provider failure",
                "google-request",
            )
            assert error.retryable is retryable

    asyncio.run(exercise())
    assert len(requests) == (3 if retryable else 1)
    assert waits == ([2, 2] if retryable else [])


@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.parametrize("accepted", [False, True])
def test_batch_transport_failures_keep_single_generation_types_and_other_results(accepted):
    """Communication failures retain their typed cause alongside other completed generations."""
    import base64

    from gevanni.core import AcceptedInteractionError, TransportError
    from gevanni.server import GenerationBatchError

    key = "synthetic-private-key"

    async def run(batch):
        submitted = 0

        def respond(request):
            nonlocal submitted
            if request.method == "GET":
                raise httpx.ConnectError(f"poll failed with {key}", request=request)
            submitted += 1
            if submitted == 1:
                if accepted:
                    return httpx.Response(200, json={"id": f"accepted-{key}", "state": "waiting"})
                raise httpx.ConnectError(f"submission failed with {key}", request=request)
            return httpx.Response(
                200,
                json={
                    "id": f"completed-{key}",
                    "state": "ready",
                    "images": [{"data": base64.b64encode(b"other generation").decode()}],
                },
            )

        async with Session(
            ExampleProvider,
            config=ExampleConfig(api_key=key),
            transport=httpx.MockTransport(respond),
            poll_interval=0,
        ) as session:
            job = Job(
                app_id=ExampleModel.app_id,
                parameters={"prompt": "draw"},
                iterations=2 if batch else 1,
                max_concurrency=1,
            )
            if batch:
                with pytest.raises(GenerationBatchError) as caught:
                    await session.run_all(job)
                error = caught.value
                assert submitted == 2
                assert error.results[0] is None
                assert error.errors[1] is None
                result = error.results[1]
                assert result.status == "completed"
                assert result.artifacts[0].data == b"other generation"
                assert result.request_id == "completed-[REDACTED]"
                assert key not in repr(result)
                return error.errors[0]
            with pytest.raises(AcceptedInteractionError if accepted else TransportError) as caught:
                await session.run(job)
            assert submitted == 1
            return caught.value

    async def exercise():
        single = await run(False)
        batched = await run(True)
        assert type(batched) is type(single)
        for error in (single, batched):
            if accepted:
                assert error.request_id == "accepted-[REDACTED]"
                assert error.status == "in_progress"
                assert key not in repr(error.result)
                cause = error.cause
            else:
                cause = error
            assert isinstance(cause, TransportError)
            assert cause.kind == "ConnectError"
            assert key not in str(cause)

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.parametrize("kind", ["transport", "api", "accepted", "batch"])
def test_repeated_public_error_redaction_preserves_types_attributes_and_secrets(kind):
    """Repeated redaction retains typed facts and removes secrets from nested outcomes."""
    from gevanni.core import AcceptedInteractionError, TransportError
    from gevanni.server import GenerationBatchError, Result
    from gevanni.server.errors import public_error

    key = "synthetic-private-key"
    transport = TransportError("ConnectError")
    errors = {
        "transport": transport,
        "api": APIError(
            429,
            f"code-{key}",
            f"message-{key}",
            request_id=f"request-{key}",
            retryable=True,
            retry_after=2,
        ),
        "accepted": AcceptedInteractionError(
            f"accepted-{key}", "in_progress", transport, metadata={"detail": [key]}
        ),
        "batch": GenerationBatchError(
            (None, Result(f"completed-{key}", "completed", metadata={"detail": [key]})),
            (transport, None),
        ),
    }

    def facts(value):
        if isinstance(value, Exception):
            return (
                type(value),
                value.args,
                {name: facts(item) for name, item in vars(value).items()},
            )
        if isinstance(value, tuple):
            return tuple(facts(item) for item in value)
        return value

    original = errors[kind]
    once = public_error(original, {key})
    twice = public_error(once, {key})
    assert type(once) is type(original)
    assert facts(twice) == facts(once)
    assert key not in repr(facts(once))
    if kind == "transport":
        assert twice.kind == "ConnectError"
    elif kind == "api":
        assert (twice.status_code, twice.code, twice.message, twice.request_id) == (
            429,
            "code-[REDACTED]",
            "message-[REDACTED]",
            "request-[REDACTED]",
        )
        assert (twice.retryable, twice.retry_after) == (True, 2)
    else:
        cause = twice.cause if kind == "accepted" else twice.errors[0]
        assert isinstance(cause, TransportError)
        assert cause.kind == "ConnectError"
