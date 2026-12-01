import asyncio
import json
from dataclasses import asdict

import httpx
import pytest
from typer.testing import CliRunner

from gevanni.core import AcceptedInteractionError, APIError, GevanniError, JobValidationError
from gevanni.core.http import RestClient, RetryPolicy
from gevanni.core.providers import default_registry
from gevanni.core.results import InteractionReference
from gevanni.core.runner import Runner
from gevanni.server import Job, Output, Session

MODELS = (
    "gpt-6.2-astra",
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
        "model": MODELS[0],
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


def question(model=MODELS[0]):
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
@pytest.mark.parametrize(
    "parameters",
    [{}, {"input": 7}, {"input": []}, {"input": "Question", "not_a_parameter": True}],
)
def test_invalid_question_parameters_are_rejected_before_http(parameters):
    """Missing, nontext and unknown parameters fail the model's job validation."""
    session = Session("openai", transport=httpx.MockTransport(lambda request: pytest.fail()))
    with pytest.raises(JobValidationError):
        session.validate(Job(app_id=MODELS[0], parameters=parameters))


@pytest.mark.req("SP-GEVANNI-77")
@pytest.mark.req("SP-GEVANNI-75")
@pytest.mark.req("SP-GEVANNI-36")
@pytest.mark.req("SP-GEVANNI-49")
@pytest.mark.parametrize("stored", [False, True])
def test_background_response_polls_then_preserves_the_complete_answer(tmp_path, stored):
    """Queued and running responses become a complete JSON artifact with all answer metadata."""
    requests, events = [], []
    payloads = [response("queued", output=[]), response("in_progress", output=[]), response()]

    def respond(request):
        requests.append(request)
        return httpx.Response(
            200, json=payloads[len(requests) - 1], headers={"X-Request-ID": "http-request-1"}
        )

    async def exercise():
        async with Session(
            "openai", transport=httpx.MockTransport(respond), poll_interval=0
        ) as session:
            return await session.run(
                question(),
                output=Output(output_dir=tmp_path / "output", slug="answer") if stored else None,
                on_event=events.append,
            )

    result = asyncio.run(exercise())
    assert [(r.method, r.url.path) for r in requests] == [
        ("POST", "/v1/responses"),
        ("GET", "/v1/responses/resp-1"),
        ("GET", "/v1/responses/resp-1"),
    ]
    assert json.loads(requests[0].content) == {
        "model": MODELS[0],
        "input": question().parameters["input"],
        "background": True,
    }
    assert all(r.headers["Authorization"] == "Bearer openai-test-secret" for r in requests)
    assert (result.request_id, result.status, result.provider_status) == (
        "resp-1",
        "completed",
        "completed",
    )
    assert result.reference.model == MODELS[0]
    assert result.metadata["usage"] == payloads[-1]["usage"]
    assert result.metadata["request_id"] == "http-request-1"
    assert [(e.kind, e.result.provider_status) for e in events] == [
        ("accepted", "queued"),
        ("submitted", "queued"),
        ("finished", "completed"),
    ]
    (artifact,) = result.artifacts
    assert artifact.mime_type == "application/json"
    if stored:
        assert artifact.data is None
        assert artifact.file_path == tmp_path / "output/v1-1/answer_v1-1-1.json"
        assert json.loads(artifact.file_path.read_bytes()) == payloads[-1]
        assert list((tmp_path / "output").rglob("*.*")) == [artifact.file_path]
    else:
        assert artifact.file_path is None
        assert json.loads(artifact.data) == payloads[-1]
        assert not (tmp_path / "output").exists()


@pytest.mark.req("SP-GEVANNI-77")
@pytest.mark.req("SP-GEVANNI-46")
@pytest.mark.parametrize("status", ["failed", "cancelled", "incomplete"])
def test_terminal_response_states_stop_polling_without_artifacts(tmp_path, status):
    """Provider failure, cancellation and truncation remain results and retain their details."""
    requests = []
    payload = response(status, error={"code": "model_error", "message": "stopped"})

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json=payload)

    async def exercise():
        async with Session("openai", transport=httpx.MockTransport(respond)) as session:
            return await session.run(
                question(), output=Output(output_dir=tmp_path / "output", slug="answer")
            )

    result = asyncio.run(exercise())
    assert (result.status, result.provider_status, result.request_id) == (status, status, "resp-1")
    assert result.metadata["error"] == payload["error"]
    assert result.artifacts == ()
    assert len(requests) == 1
    assert not (tmp_path / "output").exists()


@pytest.mark.req("SP-GEVANNI-77")
@pytest.mark.req("SP-GEVANNI-47")
@pytest.mark.req("SP-GEVANNI-48")
@pytest.mark.parametrize("reference", ["resp-1", InteractionReference("resp-1", model=MODELS[0])])
def test_retrieval_and_cancellation_work_in_a_fresh_session(reference):
    """Accepted IDs and retained references fetch results and cancel via the configured API."""
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(
            200, json=response("queued" if request.method == "GET" else "cancelled")
        )

    async def exercise():
        async with Session("openai", transport=httpx.MockTransport(respond)) as session:
            fetched = await session.fetch(reference)
            cancelled = await session.cancel(reference)
        assert (fetched.status, fetched.provider_status) == ("in_progress", "queued")
        assert (cancelled.status, cancelled.provider_status) == ("cancelled", "cancelled")
        assert fetched.request_id == cancelled.request_id == "resp-1"

    asyncio.run(exercise())
    assert [(r.method, r.url.path) for r in requests] == [
        ("GET", "/v1/responses/resp-1"),
        ("POST", "/v1/responses/resp-1/cancel"),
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
    from gevanni.core.config import OpenAIConfig as Settings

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
            await session.run(question())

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
                await session.run(question())

    asyncio.run(exercise())


ERRORS = [
    (429, "rate_limit_exceeded", True),
    (429, "slow_down", True),
    (503, "server_is_overloaded", True),
    (500, "server_error", True),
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

    requests, delays = [], []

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
            from gevanni.core.errors import public_error

            error = public_error(caught.value, ())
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


@pytest.mark.req("SP-GEVANNI-81")
@pytest.mark.req("SP-GEVANNI-53")
@pytest.mark.parametrize("failure", ["rate_limit", "overload", "transport"])
def test_creation_is_never_retried(failure):
    """An unsafe creation is submitted once even for a recoverable HTTP or connection failure."""
    requests = []

    def respond(request):
        requests.append(request)
        if failure == "transport":
            raise httpx.ConnectError("lost connection", request=request)
        return httpx.Response(
            429 if failure == "rate_limit" else 503,
            json={"error": {"code": "slow_down", "message": "busy"}},
        )

    async def exercise():
        from gevanni.core import TransportError

        async with Session("openai", transport=httpx.MockTransport(respond)) as session:
            with pytest.raises(TransportError if failure == "transport" else APIError):
                await session.run(question())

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
def test_credentials_are_removed_from_results_exceptions_and_saved_files(tmp_path, kind):
    """Both supplied and environment credentials are removed even when the API echoes them."""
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
            output = Output(output_dir=tmp_path / "output", slug="answer")
            if kind == "completed":
                result = await session.run(question(), output=output)
                assert "[REDACTED]" in repr(result.metadata)
                assert all(secret not in repr(asdict(result)) for secret in secrets)
                for artifact in result.artifacts:
                    data = artifact.file_path.read_text()
                    assert all(secret not in data for secret in secrets)
                    assert "[REDACTED]" in data
                return
            with pytest.raises(
                AcceptedInteractionError if kind == "accepted_error" else APIError
            ) as caught:
                await session.run(question(), output=output)
            error = caught.value
            if kind == "accepted_error":
                assert error.request_id == "resp-1"
                assert error.status == "in_progress"
                assert all(secret not in repr(asdict(error.result)) for secret in secrets)
                error = error.cause
            assert isinstance(error, APIError)
            assert "[REDACTED]" in error.message
            assert all(secret not in repr(vars(error)) + str(error) for secret in secrets)
            assert not output.output_dir.exists()

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-23")
@pytest.mark.req("SP-GEVANNI-77")
def test_openai_cli_runs_through_the_default_registry(write_job, tmp_path, create_cli):
    """The registered openai subcommand validates and generates a saved answer through the CLI."""
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json=response())

    path = write_job(MODELS[0], {"input": "Question"})
    app = create_cli(transport=httpx.MockTransport(respond))
    cli = CliRunner()
    assert "openai" in cli.invoke(app, ["--help"]).output
    valid = cli.invoke(app, ["openai", "validate", "--config", str(path)])
    assert valid.exit_code == 0, valid.output
    assert requests == []
    result = cli.invoke(app, ["openai", "run", "--config", str(path)])
    assert result.exit_code == 0, result.output
    assert len(requests) == 1
    assert (tmp_path / "output/v1-1/robot_v1-1-1.json").exists()
    assert "openai-test-secret" not in result.output


@pytest.mark.req("SP-GEVANNI-64")
def test_rest_discovery_exposes_openai_models_and_parameter_schemas(tmp_path, monkeypatch):
    """REST lists all OpenAI models and their validated input schema without authentication."""
    TestClient = pytest.importorskip("fastapi.testclient").TestClient
    from gevanni.server import create_app as create_server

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
