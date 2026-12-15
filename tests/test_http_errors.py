import asyncio

import httpx
import pytest
from provider_example import ExampleConfig, ExampleModel
from task_support import run_task
from test_provider_declarations import ExampleProvider

from gevanni.core import APIError, Session
from gevanni.server import Job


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
                await run_task(
                    session, Job(app_id=ExampleModel.app_id, parameters={"prompt": "draw"})
                )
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
    from gevanni.core.errors import _operation_error
    from gevanni.core.http import RestClient, RetryPolicy

    (requests, calls, delays) = ([], [], [])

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
            error = _operation_error(caught.value)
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
@pytest.mark.req("SP-GEVANNI-200")
def test_accepted_failure_preserves_provider_error_details_and_request_ids(monkeypatch):
    """An ordinary character in an API key does not change an accepted failure's facts."""
    from gevanni.core import AcceptedInteractionError
    from gevanni.core.errors import HTTPErrorDetails

    key = "a"

    class SampleProvider(ExampleProvider):
        @staticmethod
        def parse_error(status, body, headers):
            return HTTPErrorDetails("data_denied", "Data unavailable", "status-a", False, 2)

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
                await run_task(
                    session, Job(app_id=ExampleModel.app_id, parameters={"prompt": "draw"})
                )
        cause = caught.value.cause
        assert isinstance(cause, APIError)
        assert caught.value.reference.request_id == "accepted"
        assert (cause.code, cause.message, cause.request_id) == (
            "data_denied",
            "Data unavailable",
            "status-a",
        )
        assert (cause.retryable, cause.retry_after) == (False, 2)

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
    from gevanni.core.errors import _operation_error
    from gevanni.core.http import RestClient, RetryPolicy
    from gevanni.core.providers.gemini import GeminiProvider
    from gevanni.core.providers.vertex_ai import VertexAIProvider

    provider = GeminiProvider if provider_name == "gemini" else VertexAIProvider
    (requests, waits) = ([], [])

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
            error = _operation_error(caught.value)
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
def test_connection_failure_message_names_the_cause():
    """A certificate failure identifies its cause without including the request."""
    from ssl import SSLCertVerificationError

    from gevanni.core import TransportError
    from gevanni.core.errors import _operation_error

    request = httpx.Request("POST", "https://gateway.test/v1beta/interactions")
    error = httpx.ConnectError(
        "[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed",
        request=request,
    )
    error.__cause__ = SSLCertVerificationError("certificate verify failed")
    result = _operation_error(error)
    assert isinstance(result, TransportError)
    assert result.kind == "ConnectError"
    assert "Certificate verification failed" in str(result)
    assert "gateway.test" not in str(result)
