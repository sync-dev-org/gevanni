import asyncio
import json

import httpx
import pytest
from task_support import artifact_bytes, run_task

from gevanni.core import (
    AcceptedInteractionError,
    APIError,
    GevanniError,
    JobValidationError,
    Session,
    default_registry,
)
from gevanni.core.http import RestClient, RetryPolicy
from gevanni.core.results import InteractionReference
from gevanni.core.runner import Runner
from gevanni.server import Job

BASELINE_MODEL = "gpt-6.2-astra"
ASTRA_MODELS = ("gpt-6.3-astra", BASELINE_MODEL)
MODELS = (
    *ASTRA_MODELS,
    "gpt-6.2-sol",
    "gpt-6.1-terra",
    "gpt-6-luna",
    "gpt-6-astra",
    "gpt-6-sol",
    "gpt-6.1-sol",
    "gpt-6-cyber",
)


@pytest.fixture(autouse=True)
def openai_environment(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "openai-test-secret")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://openai.test/v1/")


def response(status="completed", **overrides):
    return {
        "id": "resp-1",
        "object": "response",
        "model": BASELINE_MODEL,
        "status": status,
        "output": [
            {"type": "reasoning", "summary": []},
            {
                "type": "message",
                "role": "assistant",
                "content": [
                    {"type": "output_text", "text": "答えです。", "annotations": []},
                    {"type": "output_text", "text": "続きです。", "annotations": []},
                ],
            },
        ],
        "usage": {"input_tokens": 11, "output_tokens": 7},
        "error": None,
        "incomplete_details": None,
        **overrides,
    }


def question(model=BASELINE_MODEL):
    return Job(app_id=model, parameters={"input": "日本語で答えてください。"})


@pytest.mark.req("SP-GEVANNI-35")
@pytest.mark.req("SP-GEVANNI-77")
@pytest.mark.parametrize("model", MODELS)
def test_text_models_validate_without_credentials_or_requests(monkeypatch, model):
    """Documented text models accept a question without loading authentication or connecting."""
    monkeypatch.delenv("OPENAI_API_KEY")
    monkeypatch.delenv("OPENAI_BASE_URL")

    def no_requests(request):
        pytest.fail("Validation sent an HTTP request")

    session = Session("openai", transport=httpx.MockTransport(no_requests))
    assert session.validate(question(model)).app_id == model


@pytest.mark.req("SP-GEVANNI-25")
@pytest.mark.req("SP-GEVANNI-77")
@pytest.mark.parametrize("model", ASTRA_MODELS)
@pytest.mark.parametrize(
    "parameters", [{}, {"input": 7}, {"input": []}, {"input": "Question", "not_a_parameter": True}]
)
def test_invalid_question_parameters_are_rejected_before_http(model, parameters):
    """Missing, nontext and unknown parameters fail the model's job validation."""
    session = Session("openai", transport=httpx.MockTransport(lambda request: pytest.fail()))
    with pytest.raises(JobValidationError):
        session.validate(Job(app_id=model, parameters=parameters))


@pytest.mark.req("SP-GEVANNI-77")
@pytest.mark.req("SP-GEVANNI-75")
@pytest.mark.req("SP-GEVANNI-36")
@pytest.mark.req("SP-GEVANNI-49")
@pytest.mark.parametrize("model", ASTRA_MODELS)
def test_background_response_polls_then_preserves_the_complete_answer(tmp_path, model):
    """Queued and running responses become a complete JSON artifact with all answer metadata."""
    requests, events = ([], [])
    job = question(model)
    payloads = [
        response("queued", model=model, output=[]),
        response("in_progress", model=model, output=[]),
        response(model=model),
    ]

    def respond(request):
        requests.append(request)
        return httpx.Response(
            200, json=payloads[len(requests) - 1], headers={"X-Request-ID": "http-request-1"}
        )

    async def exercise():
        async with Session(
            "openai", transport=httpx.MockTransport(respond), poll_interval=0
        ) as session:
            return await run_task(session, job, on_event=events.append)

    result = asyncio.run(exercise())
    assert [(r.method, r.url.path) for r in requests] == [
        ("POST", "/v1/responses"),
        ("GET", "/v1/responses/resp-1"),
        ("GET", "/v1/responses/resp-1"),
    ]
    assert json.loads(requests[0].content) == {
        "model": model,
        "input": job.parameters["input"],
        "background": True,
    }
    assert all(r.headers["Authorization"] == "Bearer openai-test-secret" for r in requests)
    assert (result.request_id, result.status, result.provider_status) == (
        "resp-1",
        "completed",
        "completed",
    )
    assert result.reference.model == model
    assert result.metadata["usage"] == payloads[-1]["usage"]
    assert result.metadata["request_id"] == "http-request-1"
    assert [(e.kind, e.result.provider_status) for e in events] == [
        ("accepted", "queued"),
        ("submitted", "queued"),
        ("finished", "completed"),
    ]
    (artifact,) = result.artifacts
    assert artifact.mime_type == "application/json"
    assert json.loads(asyncio.run(artifact_bytes(artifact))) == payloads[-1]
    assert not (tmp_path / "output").exists()


@pytest.mark.req("SP-GEVANNI-77")
@pytest.mark.req("SP-GEVANNI-46")
@pytest.mark.req("SP-GEVANNI-75")
@pytest.mark.parametrize("status", ["failed", "cancelled", "incomplete"])
def test_terminal_response_states_stop_polling_and_keep_partial_answers(tmp_path, status):
    """Truncation preserves the returned answer, and failure and cancellation omit artifacts."""
    requests = []
    payload = response(status, error={"code": "model_error", "message": "stopped"})

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json=payload)

    async def exercise():
        async with Session("openai", transport=httpx.MockTransport(respond)) as session:
            return await run_task(session, question())

    result = asyncio.run(exercise())
    assert (result.status, result.provider_status, result.request_id) == (status, status, "resp-1")
    assert result.metadata["error"] == payload["error"]
    if status == "incomplete":
        (artifact,) = result.artifacts
        assert artifact.mime_type == "application/json"
        assert (
            asyncio.run(artifact_bytes(artifact))
            == (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode()
        )
    else:
        assert result.artifacts == ()
    assert len(requests) == 1
    assert not (tmp_path / "output").exists()


@pytest.mark.req("SP-GEVANNI-46")
@pytest.mark.req("SP-GEVANNI-75")
@pytest.mark.parametrize("output", [[], [{"type": "reasoning", "summary": []}]])
def test_incomplete_response_without_an_answer_has_no_artifact(output):
    """A response that stops before answering keeps its state without an artifact."""
    payload = response(
        "incomplete", output=output, incomplete_details={"reason": "max_output_tokens"}
    )

    async def exercise():
        async with Session(
            "openai",
            transport=httpx.MockTransport(lambda request: httpx.Response(200, json=payload)),
        ) as session:
            return await session.fetch("resp-1")

    result = asyncio.run(exercise())
    assert (result.status, result.provider_status) == ("incomplete", "incomplete")
    assert result.metadata["incomplete_details"] == payload["incomplete_details"]
    assert result.artifacts == ()


@pytest.mark.req("SP-GEVANNI-46")
@pytest.mark.req("SP-GEVANNI-75")
@pytest.mark.parametrize(
    "item,has_output",
    [
        pytest.param({"type": "message", "content": []}, False, id="empty-content"),
        pytest.param(
            {"type": "message", "content": [{"type": "output_text", "text": ""}]},
            False,
            id="empty-text",
        ),
        pytest.param(
            {"type": "message", "content": [{"type": "refusal", "refusal": ""}]},
            False,
            id="empty-refusal",
        ),
        pytest.param(
            {"type": "message", "content": [{"type": "output_text", "text": "Partial"}]},
            True,
            id="answer",
        ),
        pytest.param(
            {"type": "message", "content": [{"type": "refusal", "refusal": "I cannot answer."}]},
            True,
            id="refusal",
        ),
        pytest.param({"type": "function_call", "name": "lookup"}, True, id="tool-call"),
    ],
)
def test_incomplete_response_keeps_the_payload_when_it_contains_output(item, has_output):
    """Only visible message content or another output item makes the response worth saving."""
    payload = response("incomplete", output=[{"type": "reasoning", "summary": []}, item])

    async def exercise():
        async with Session(
            "openai",
            transport=httpx.MockTransport(lambda request: httpx.Response(200, json=payload)),
        ) as session:
            return await session.fetch("resp-1")

    result = asyncio.run(exercise())
    assert (result.status, result.provider_status) == ("incomplete", "incomplete")
    if has_output:
        (artifact,) = result.artifacts
        assert artifact.mime_type == "application/json"
        assert json.loads(asyncio.run(artifact_bytes(artifact))) == payload
    else:
        assert result.artifacts == ()


@pytest.mark.req("SP-GEVANNI-77")
@pytest.mark.req("SP-GEVANNI-47")
@pytest.mark.req("SP-GEVANNI-48")
@pytest.mark.parametrize("model", ASTRA_MODELS)
@pytest.mark.parametrize("retained", [False, True])
def test_retrieval_and_cancellation_work_in_a_fresh_session(model, retained):
    """Accepted IDs and retained references fetch results and cancel via the configured API."""
    requests = []
    reference = InteractionReference("resp-1", model=model) if retained else "resp-1"

    def respond(request):
        requests.append(request)
        return httpx.Response(
            200, json=response("queued" if request.method == "GET" else "cancelled", model=model)
        )

    async def exercise():
        async with Session("openai", transport=httpx.MockTransport(respond)) as session:
            fetched = await session.fetch(reference)
            cancelled = await session.cancel(reference)
        assert (fetched.status, fetched.provider_status) == ("in_progress", "queued")
        assert (cancelled.status, cancelled.provider_status) == ("cancelled", "cancelled")
        assert fetched.request_id == cancelled.request_id == "resp-1"

    asyncio.run(exercise())
    assert [(r.method, r.url.path, r.content) for r in requests] == [
        ("GET", "/v1/responses/resp-1", b""),
        ("POST", "/v1/responses/resp-1/cancel", b""),
    ]


@pytest.mark.req("SP-GEVANNI-48")
def test_cancel_does_not_claim_cancellation_when_response_has_already_completed():
    """The cancellation operation reports the state returned by OpenAI, including completion."""

    async def exercise():
        async with Session(
            "openai",
            transport=httpx.MockTransport(lambda request: httpx.Response(200, json=response())),
        ) as session:
            return await session.cancel("resp-1")

    result = asyncio.run(exercise())
    assert (result.status, result.provider_status) == ("completed", "completed")


@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.req("SP-GEVANNI-37")
@pytest.mark.parametrize("explicit", ["none", "key", "url", "both"])
def test_connection_settings_override_only_supplied_environment_fields(explicit):
    """Supplied key and base URL independently override their environment defaults."""
    from gevanni.core import OpenAIConfig
    from gevanni.core.providers.openai import OpenAIConfig as Settings

    assert OpenAIConfig is Settings
    config = OpenAIConfig(
        api_key="explicit-key" if explicit in {"key", "both"} else None,
        base_url="https://override.test/proxy/v1" if explicit in {"url", "both"} else None,
    )
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json=response())

    async def exercise():
        async with Session(
            "openai", config=config, transport=httpx.MockTransport(respond)
        ) as session:
            await run_task(session, question())

    asyncio.run(exercise())
    expected_url = (
        "https://override.test/proxy/v1/"
        if explicit in {"url", "both"}
        else "https://openai.test/v1/"
    )
    expected_key = "explicit-key" if explicit in {"key", "both"} else "openai-test-secret"
    assert str(requests[0].url) == expected_url + "responses"
    assert requests[0].headers["Authorization"] == f"Bearer {expected_key}"
    assert expected_key not in repr(config)


@pytest.mark.req("SP-GEVANNI-6")
def test_default_connection_uses_the_openai_api_version_path(monkeypatch):
    """Without a URL override, OpenAI settings retain the documented /v1 base URL."""
    from gevanni.core.providers.openai import OpenAIConfig

    monkeypatch.delenv("OPENAI_BASE_URL")
    assert OpenAIConfig().resolved().base_url == "https://api.openai.com/v1/"


@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.parametrize("key", [None, "", "   "])
def test_missing_key_fails_without_http(monkeypatch, key):
    """Missing and blank keys prevent generation before the HTTP transport is used."""
    if key is None:
        monkeypatch.delenv("OPENAI_API_KEY")
    else:
        monkeypatch.setenv("OPENAI_API_KEY", key)

    async def exercise():
        async with Session(
            "openai", transport=httpx.MockTransport(lambda request: pytest.fail())
        ) as session:
            with pytest.raises(GevanniError, match="OPENAI_API_KEY is required"):
                await run_task(session, question())

    asyncio.run(exercise())


ERRORS = [
    (429, "rate_limit_exceeded", True),
    (429, "slow_down", True),
    (503, "server_is_overloaded", True),
    (500, "server_error", True),
    (502, "bad_gateway", True),
    (504, "gateway_timeout", True),
    (429, "credit_balance_exhausted", False),
    (429, "organization_spend_limit_exceeded", False),
    (429, "project_spend_limit_exceeded", False),
    (429, "organization_usage_limit_exceeded", False),
    (429, "insufficient_quota", False),
    (401, "invalid_api_key", False),
    (400, "invalid_request", False),
]


@pytest.mark.req("SP-GEVANNI-81")
@pytest.mark.req("SP-GEVANNI-52")
@pytest.mark.req("SP-GEVANNI-53")
@pytest.mark.parametrize("status,code,retryable", ERRORS)
def test_status_retries_follow_openai_errors_and_retain_the_public_details(status, code, retryable):
    """Only recoverable status failures retry, keeping code, message and server request ID."""
    from gevanni.core.providers.openai import OpenAIConfig, OpenAIProvider

    requests, delays = ([], [])

    async def sleep(delay):
        delays.append(delay)

    def respond(request):
        requests.append(request)
        return httpx.Response(
            status,
            json={"error": {"code": code, "message": "provider failure"}},
            headers={"Retry-After": "2", "X-Request-ID": "failed-request"},
        )

    async def exercise():
        async with RestClient(
            "https://openai.test/v1/",
            error_parser=OpenAIProvider.parse_error,
            transport=httpx.MockTransport(respond),
            retry_policy=RetryPolicy(attempts=3, delay=0, jitter=0.5),
            sleep=sleep,
            random=lambda: 0.5,
        ) as client:
            runner = Runner(OpenAIProvider(client, config=OpenAIConfig().resolved()))
            with pytest.raises(httpx.HTTPStatusError) as caught:
                await runner.fetch("resp-1")
            from gevanni.core.errors import _operation_error

            error = _operation_error(caught.value)
            assert isinstance(error, APIError)
            assert (error.status_code, error.code, error.message, error.request_id) == (
                status,
                code,
                "provider failure",
                "failed-request",
            )
            assert error.retryable is retryable

    asyncio.run(exercise())
    assert len(requests) == (3 if retryable else 1)
    assert delays == ([2.25, 2.25] if retryable else [])


@pytest.mark.req("SP-GEVANNI-52")
@pytest.mark.req("SP-GEVANNI-53")
@pytest.mark.parametrize("status", [502, 504])
def test_polling_continues_after_one_gateway_failure(status):
    """One gateway error page during polling does not end an accepted generation."""
    from gevanni.core.providers.openai import OpenAIConfig, OpenAIProvider

    replies = [
        httpx.Response(200, json=response("queued", output=[])),
        httpx.Response(status, text="<html>gateway failure</html>"),
        httpx.Response(200, json=response()),
    ]
    methods = []

    def respond(request):
        methods.append(request.method)
        return replies[len(methods) - 1]

    async def exercise():
        async with RestClient(
            "https://openai.test/v1/",
            error_parser=OpenAIProvider.parse_error,
            transport=httpx.MockTransport(respond),
            retry_policy=RetryPolicy(delay=0),
        ) as client:
            provider = OpenAIProvider(client, config=OpenAIConfig().resolved())
            job = question()
            return await Runner(provider, poll_interval=0).run(job, provider.validate(job))

    result = asyncio.run(exercise())
    assert (result.status, result.request_id) == ("completed", "resp-1")
    assert methods == ["POST", "GET", "GET"]


@pytest.mark.req("SP-GEVANNI-81")
@pytest.mark.req("SP-GEVANNI-53")
@pytest.mark.parametrize(
    "failure", ["rate_limit", "overload", "bad_gateway", "gateway_timeout", "transport"]
)
def test_creation_is_never_retried(failure):
    """An unsafe creation is submitted once even for a recoverable HTTP or connection failure."""
    requests = []

    def respond(request):
        requests.append(request)
        if failure == "transport":
            raise httpx.ConnectError("lost connection", request=request)
        return httpx.Response(
            {"rate_limit": 429, "overload": 503, "bad_gateway": 502, "gateway_timeout": 504}[
                failure
            ],
            json={"error": {"code": "slow_down", "message": "busy"}},
        )

    async def exercise():
        from gevanni.core import TransportError

        async with Session("openai", transport=httpx.MockTransport(respond)) as session:
            with pytest.raises(TransportError if failure == "transport" else APIError):
                await run_task(session, question())

    asyncio.run(exercise())
    assert len(requests) == 1
    assert "Idempotency-Key" not in requests[0].headers


@pytest.mark.req("SP-GEVANNI-81")
@pytest.mark.parametrize(
    "body,code,message,retryable",
    [
        (None, None, None, True),
        ({"error": "wrong shape"}, None, None, True),
        ({"error": {"code": True, "message": []}}, None, None, True),
        ({"error": {"code": None, "message": "busy"}}, None, "busy", True),
        ({"error": {"code": "new_code", "message": "new error"}}, "new_code", "new error", True),
        ({"error": {"type": "insufficient_quota", "code": None}}, None, None, False),
    ],
)
def test_optional_or_unknown_error_fields_are_safe(body, code, message, retryable):
    """Missing and malformed error fields keep HTTP facts; quota types prevent retries."""
    from gevanni.core.providers.openai import OpenAIProvider

    details = OpenAIProvider.parse_error(429, body, {"X-Request-ID": "request-id"})
    assert (details.code, details.message, details.request_id, details.retryable) == (
        code,
        message,
        "request-id",
        retryable,
    )


@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.req("SP-GEVANNI-49")
@pytest.mark.parametrize("kind", ["completed", "http_error", "accepted_error"])
def test_provider_facts_are_preserved_in_results_exceptions_and_json(tmp_path, kind):
    """Provider-supplied facts keep their original values in results, exceptions and JSON."""
    from gevanni.core.providers.openai import OpenAIConfig

    secrets = ("openai-test-secret", "explicit-key")
    echoed = " ".join(secrets)

    def respond(request):
        if kind == "accepted_error" and request.method == "POST":
            return httpx.Response(200, json=response("queued", metadata={"echo": echoed}))
        if kind in {"http_error", "accepted_error"}:
            return httpx.Response(
                401,
                json={"error": {"code": f"code-{echoed}", "message": echoed}},
                headers={"X-Request-ID": f"request-{echoed}"},
            )
        return httpx.Response(
            200, json=response(extra={echoed: [echoed]}), headers={"X-Request-ID": echoed}
        )

    async def exercise():
        async with Session(
            "openai",
            config=OpenAIConfig(api_key="explicit-key"),
            transport=httpx.MockTransport(respond),
            poll_interval=0,
        ) as session:
            if kind == "completed":
                result = await run_task(session, question())
                assert echoed in repr(result.metadata)
                for artifact in result.artifacts:
                    data = (await artifact_bytes(artifact)).decode()
                    assert echoed in data
                return
            with pytest.raises(
                AcceptedInteractionError if kind == "accepted_error" else APIError
            ) as caught:
                await run_task(session, question())
            error = caught.value
            if kind == "accepted_error":
                assert error.request_id == "resp-1"
                assert error.status == "in_progress"
                assert echoed in repr(error.result.metadata)
                error = error.cause
            assert isinstance(error, APIError)
            assert (error.code, error.message, error.request_id) == (
                f"code-{echoed}",
                echoed,
                f"request-{echoed}",
            )
            assert echoed not in str(error)
            assert not (tmp_path / "output").exists()

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-64")
def test_rest_discovery_exposes_openai_models_and_parameter_schemas(tmp_path, monkeypatch):
    """REST lists all OpenAI models and their validated input schema without authentication."""
    TestClient = pytest.importorskip("fastapi.testclient").TestClient
    from server_fixtures import standard_app as create_server

    monkeypatch.delenv("OPENAI_API_KEY")
    with TestClient(create_server(tmp_path)) as client:
        assert "openai" in client.get("/api/providers").json()["providers"]
        models = client.get("/api/providers/openai/models").json()["models"]
        assert models[: len(MODELS)] == list(MODELS)
        provider = next(p for p in default_registry().all() if p.name == "openai")
        for model in MODELS:
            res = client.get("/api/providers/openai/schema", params={"model": model})
            assert res.status_code == 200
            assert res.json() == provider.model_for(model).model_json_schema()
            assert "input" in res.json()["required"]
            assert res.json()["properties"]["input"]["type"] == "string"
