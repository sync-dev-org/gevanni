"""Core provider extensions exercised through the shared CLI and service."""

import json

import httpx
import pytest
from test_cli import json_output
from typer.testing import CliRunner


@pytest.mark.req("SP-GEVANNI-25")
@pytest.mark.req("SP-GEVANNI-26")
def test_added_provider_uses_common_validation_runner_and_storage(
    tmp_path, write_job, raw_response, monkeypatch, create_cli
):
    """A new provider with different parameters runs beside Gemini through the common commands."""
    from gevanni.core import Media, default_registry
    from gevanni.core.models import Model
    from gevanni.core.providers.base import Interaction, Provider

    class Stamp(Model):
        app_id = "stamp-v1"
        caption_count: int

    class StampProvider(Provider):
        name = "stamp"
        models = {Stamp.app_id: Stamp}

        @classmethod
        def connection(cls):
            return ("https://stamp.test/", {"X-Stamp-Key": "stamp-key"})

        async def create(self, job, parameters):
            response = await self.client.request("POST", "stamp", json=parameters.model_dump())
            data = response.json()
            return Interaction(
                data["task"], "completed", (Media(mime_type="image/png", url=data["asset_url"]),)
            )

        async def fetch(self, request_id):
            raise AssertionError("The stamp request finishes synchronously")

        async def cancel(self, request_id):
            raise AssertionError("Cancellation is not used in this test")

    registry = default_registry()
    registry.register(StampProvider)
    requests = []
    monkeypatch.setenv("GEMINI_API_KEY", "gemini-key")
    monkeypatch.delenv("GOOGLE_GEMINI_BASE_URL", raising=False)

    def respond(request):
        requests.append(request)
        if request.url.host == "stamp.test":
            assert json.loads(request.content) == {"caption_count": 2}
            return httpx.Response(
                200, json={"task": "stamp-001", "asset_url": "https://cdn.test/stamp.png"}
            )
        if request.url.host == "cdn.test":
            assert "X-Stamp-Key" not in request.headers
            return httpx.Response(200, content=b"stamp image")
        return httpx.Response(200, json=raw_response("image_create"))

    app = create_cli(registry=registry, transport=httpx.MockTransport(respond))
    runner = CliRunner()
    gemini_path = write_job()
    gemini_result = runner.invoke(app, ["gemini", "run", "-c", str(gemini_path)])
    assert gemini_result.exit_code == 0, gemini_result.output
    stamp_path = write_job("stamp-v1", {"caption_count": 2})
    stamp_result = runner.invoke(app, ["stamp", "run", "-c", str(stamp_path)])
    assert stamp_result.exit_code == 0, stamp_result.output
    gemini_artifact = json_output(gemini_result)["tasks"][0]["artifacts"][0]
    stamp_payload = json_output(stamp_result)
    stamp_artifact = stamp_payload["tasks"][0]["artifacts"][0]
    assert create_cli.service().client.get(gemini_artifact["url"]).content == b"generated image"
    assert create_cli.service().client.get(stamp_artifact["url"]).content == b"stamp image"
    assert stamp_payload["tasks"][0]["provider_result"]["request_id"] == "stamp-001"
    assert stamp_payload["status"] == "completed"
    assert [request.method for request in requests] == ["POST", "POST", "GET"]
    invalid_path = write_job("stamp-v1", {"prompt": "wrong provider parameters"})
    invalid = runner.invoke(app, ["stamp", "run", "-c", str(invalid_path)])
    assert invalid.exit_code != 0
    assert "caption_count" in invalid.stderr
    assert len(requests) == 3
