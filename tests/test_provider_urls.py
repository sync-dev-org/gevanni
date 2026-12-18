"""core: provider endpoint environment values are resolved before any HTTP request."""

import asyncio

import google.auth
import httpx
import pytest
from google.auth.credentials import AnonymousCredentials

import gevanni.core as core
from gevanni.core.providers.vertex_ai import VertexAIProvider

ENDPOINTS = [
    ("gemini", "GOOGLE_GEMINI_BASE_URL"),
    ("vertex-ai", "GOOGLE_VERTEX_BASE_URL"),
    ("fal", "FAL_QUEUE_RUN_HOST"),
    ("fal", "FAL_RUN_HOST"),
    ("topaz", "TOPAZ_BASE_URL"),
    ("openai", "OPENAI_BASE_URL"),
    ("litellm", "LITELLM_BASE_URL"),
    ("higgs", "HIGGSFIELD_BASE_URL"),
]
CONFIGS = {
    "gemini": core.GeminiConfig,
    "vertex-ai": core.VertexAIConfig,
    "fal": core.FalConfig,
    "topaz": core.TopazConfig,
    "openai": core.OpenAIConfig,
    "litellm": core.LiteLLMConfig,
    "higgs": core.HiggsfieldConfig,
}
JOBS = {
    "gemini": ("gemini-nano-banana-2.1", {"prompt": "Draw"}),
    "vertex-ai": ("gemini-nano-banana-2.1", {"prompt": "Draw"}),
    "fal": ("alibaba/qwen-image-3/text-to-image", {"prompt": "Draw"}),
    "openai": ("gpt-6.2-sol", {"input": "Draw"}),
    "litellm": ("gemini-nano-banana-2.1", {"prompt": "Draw"}),
    "higgs": ("xai/grok-imagine-image-2.0", {"prompt": "Draw"}),
}


@pytest.fixture(autouse=True)
def endpoint_environment(monkeypatch):
    for _, name in ENDPOINTS:
        monkeypatch.delenv(name, raising=False)
    for name in ("GEMINI_API_KEY", "FAL_KEY", "TOPAZ_API_KEY", "OPENAI_API_KEY", "LITELLM_API_KEY"):
        monkeypatch.setenv(name, "synthetic-api-key")
    monkeypatch.setenv("LITELLM_BASE_URL", "https://litellm.test")
    monkeypatch.setenv("HF_KEY", "synthetic:key")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "test-project")
    monkeypatch.setenv("GOOGLE_CLOUD_LOCATION", "global")
    credentials = AnonymousCredentials()
    credentials.token = "synthetic-api-key"
    monkeypatch.setattr(google.auth, "default", lambda **kwargs: (credentials, None))


async def call_provider(provider, respond, config=None):
    async with core.Session(
        provider, config=config, transport=httpx.MockTransport(respond)
    ) as session:
        if provider == "topaz":
            return await session.credits()
        model, parameters = JOBS[provider]
        return await session.run(core.Job(app_id=model, parameters=parameters))


@pytest.mark.req("SP-GEVANNI-168")
@pytest.mark.parametrize(("provider", "variable"), ENDPOINTS)
@pytest.mark.parametrize("scheme", ["", "http://", "https://"])
def test_endpoint_environment_reaches_http_with_an_explicit_or_default_scheme(
    monkeypatch, provider, variable, scheme
):
    """Every endpoint accepts a host and port, preserving explicit HTTP and HTTPS and its path."""
    monkeypatch.setenv(variable, scheme + "gateway.test:8443/proxy")
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(401)

    with pytest.raises(core.APIError):
        asyncio.run(call_provider(provider, respond))
    [request] = requests
    host = "queue.gateway.test" if variable == "FAL_RUN_HOST" else "gateway.test"
    assert str(request.url).startswith(f"{scheme or 'https://'}{host}:8443/proxy/")


@pytest.mark.req("SP-GEVANNI-168")
@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.parametrize(("provider", "variable"), ENDPOINTS)
@pytest.mark.parametrize(
    "invalid",
    [
        "https://",
        "http:///missing-host?token=private-endpoint-value",
        "ftp://user:private-endpoint-value@gateway.test",
        "https:gateway.test",
        "gateway.test:not-a-port",
        "gateway.test:99999",
        "gateway with spaces.test",
        "https://[broken-ipv6",
        "",
    ],
)
def test_invalid_endpoint_environment_is_rejected_without_a_provider_request(
    monkeypatch, provider, variable, invalid
):
    """Malformed endpoints name the environment variable and a fix without exposing its value."""
    monkeypatch.setenv(variable, invalid)
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(401)

    with pytest.raises(core.GevanniError) as caught:
        asyncio.run(call_provider(provider, respond))
    assert requests == []
    message = str(caught.value)
    assert variable in message
    assert "http://" in message and "https://" in message and "host" in message.lower()
    assert "private-endpoint-value" not in message
    assert "synthetic-api-key" not in message


@pytest.mark.req("SP-GEVANNI-168")
@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.parametrize(("provider", "variable"), ENDPOINTS)
@pytest.mark.parametrize("failure", [httpx.ConnectError, httpx.ConnectTimeout])
def test_inferred_https_connection_failure_explains_how_to_use_an_http_endpoint(
    monkeypatch, provider, variable, failure
):
    """Connection failures after scheme completion identify the variable and explicit HTTP fix."""
    monkeypatch.setenv(variable, "gateway.test/proxy")

    def respond(request):
        raise failure("Connection failed with synthetic-api-key", request=request)

    with pytest.raises(core.TransportError) as caught:
        asyncio.run(call_provider(provider, respond))
    assert caught.value.kind == failure.__name__
    assert variable in str(caught.value)
    assert "http://" in str(caught.value)
    assert "synthetic-api-key" not in str(caught.value)


@pytest.mark.req("SP-GEVANNI-168")
@pytest.mark.parametrize("scheme", ["http://", "https://"])
def test_explicit_scheme_connection_failure_does_not_suggest_an_inferred_scheme_fix(
    monkeypatch, scheme
):
    """An explicitly selected scheme retains the original connection diagnostic."""
    monkeypatch.setenv("LITELLM_BASE_URL", scheme + "gateway.test")

    def respond(request):
        raise httpx.ConnectError("Connection failed", request=request)

    with pytest.raises(core.TransportError) as caught:
        asyncio.run(call_provider("litellm", respond))
    assert caught.value.detail == "Connection failed"


@pytest.mark.req("SP-GEVANNI-168")
@pytest.mark.req("SP-GEVANNI-37")
@pytest.mark.parametrize(("provider", "variable"), ENDPOINTS)
def test_explicit_endpoint_overrides_malformed_environment(monkeypatch, provider, variable):
    """Supplied endpoints keep precedence over environment normalization and validation."""
    monkeypatch.setenv(variable, "ftp://invalid.test")
    config = CONFIGS[provider](base_url="http://explicit.test/proxy")
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(401)

    with pytest.raises(core.APIError):
        asyncio.run(call_provider(provider, respond, config))
    [request] = requests
    assert str(request.url).startswith("http://explicit.test/proxy/")


@pytest.mark.req("SP-GEVANNI-168")
@pytest.mark.parametrize("scheme", ["", "http://", "https://"])
def test_vertex_connection_and_supplied_partial_config_share_endpoint_rules(monkeypatch, scheme):
    """Both Vertex's connection entry point and partial settings resolve the environment URL."""
    monkeypatch.setenv("GOOGLE_VERTEX_BASE_URL", scheme + "gateway.test/proxy")
    expected = (scheme or "https://") + "gateway.test/proxy/"
    assert VertexAIProvider.connection() == (expected, {})
    assert core.VertexAIConfig().resolved().base_url == expected


@pytest.mark.req("SP-GEVANNI-168")
def test_fal_validates_both_environment_values_before_using_an_explicit_queue(monkeypatch):
    """An invalid run host is reported even when a queue host is configured separately."""
    monkeypatch.setenv("FAL_RUN_HOST", "ftp://invalid.test")
    monkeypatch.setenv("FAL_QUEUE_RUN_HOST", "https://queue.test")
    with pytest.raises(ValueError, match="FAL_RUN_HOST"):
        core.FalConfig().resolved()


@pytest.mark.req("SP-GEVANNI-168")
@pytest.mark.parametrize("queue", ["queue.test", "https://queue.test"])
def test_fal_uses_an_explicit_queue_with_a_valid_ipv6_run_url(monkeypatch, queue):
    """A separately configured queue is used without deriving a queue host from an IPv6 run URL."""
    monkeypatch.setenv("FAL_RUN_HOST", "https://[::1]:8443/proxy")
    monkeypatch.setenv("FAL_QUEUE_RUN_HOST", queue)
    assert core.provider_credentials()["fal"] is True
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(401)

    with pytest.raises(core.APIError):
        asyncio.run(call_provider("fal", respond))
    [request] = requests
    assert str(request.url) == "https://queue.test/alibaba/qwen-image-3/text-to-image"


@pytest.mark.req("SP-GEVANNI-168")
@pytest.mark.req("SP-GEVANNI-137")
@pytest.mark.req("SP-GEVANNI-39")
def test_fal_requires_an_explicit_queue_when_the_run_url_cannot_supply_a_queue_host(monkeypatch):
    """An underivable queue is unconfigured and names the run variable and explicit queue fix."""
    monkeypatch.setenv("FAL_RUN_HOST", "https://[::1]:8443/proxy?token=private-endpoint-value")
    monkeypatch.delenv("FAL_QUEUE_RUN_HOST", raising=False)
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(401)

    with pytest.raises(core.GevanniError) as caught:
        asyncio.run(call_provider("fal", respond))
    assert requests == []
    message = str(caught.value)
    assert "FAL_RUN_HOST" in message and "FAL_QUEUE_RUN_HOST" in message
    assert "http://" in message and "https://" in message and "host" in message.lower()
    assert "private-endpoint-value" not in message
    assert core.provider_credentials()["fal"] is False
