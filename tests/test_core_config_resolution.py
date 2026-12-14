import asyncio

import httpx
import pytest

import gevanni.core as core


@pytest.mark.req("SP-GEVANNI-37")
@pytest.mark.req("SP-GEVANNI-137")
@pytest.mark.req("SP-GEVANNI-147")
@pytest.mark.req("SP-GEVANNI-168")
def test_caller_settings_are_resolved_the_same_way_for_detection_and_execution(monkeypatch):
    """An explicit key and an environment URL are used for both detection and generation."""
    monkeypatch.setenv("LITELLM_API_KEY", "")
    monkeypatch.setenv("LITELLM_BASE_URL", "gateway.test/route")
    config = core.LiteLLMConfig(api_key="caller-key")
    assert not core.credentials_configured("litellm")
    assert core.credentials_configured("litellm", config)
    assert core.provider_credentials(configs={"litellm": config})["litellm"]
    resolved = core.resolve_provider_config("litellm", config)
    assert resolved.base_url == "https://gateway.test/route/"

    seen = []

    def respond(request):
        seen.append(request)
        return httpx.Response(401)

    async def execute():
        async with core.Session(
            "litellm", config=config, transport=httpx.MockTransport(respond)
        ) as session:
            await session.run(
                core.Job(app_id="gemini-nano-banana-2.1", parameters={"prompt": "Draw"})
            )

    with pytest.raises(core.APIError):
        asyncio.run(execute())
    [request] = seen
    assert str(request.url) == "https://gateway.test/route/v1/images/generations"
    assert request.headers["authorization"] == "Bearer caller-key"
