"""A provider declared independently of the library and its CLI."""

import base64
import os
from dataclasses import dataclass, field

from pydantic import field_validator

from gevanni.core.models import Model
from gevanni.core.providers.base import Interaction, Provider
from gevanni.server.media import Media


@dataclass(frozen=True)
class ExampleConfig:
    api_key: str | None = field(default=None, repr=False)
    base_url: str | None = None

    def resolved(self):
        key = self.api_key if self.api_key is not None else os.environ.get("EXAMPLE_API_KEY", "")
        if not key:
            raise ValueError("EXAMPLE_API_KEY is required")
        url = (
            self.base_url
            if self.base_url is not None
            else os.environ.get("EXAMPLE_BASE_URL", "https://example.test/")
        )
        return ExampleConfig(key, url.rstrip("/") + "/")


class ExampleModel(Model):
    app_id = "example-image"
    prompt: str

    @field_validator("prompt")
    @classmethod
    def supported_prompt(cls, value):
        if value.startswith("invalid:"):
            raise ValueError(value)
        return value


class ExampleProvider(Provider):
    name = "example"
    config_type = ExampleConfig
    models = {ExampleModel.app_id: ExampleModel}
    accepts_request_id = True
    status_map = {
        "waiting": "in_progress",
        "ready": "completed",
        "stopped": "cancelled",
        "blocked": "rejected",
    }

    @staticmethod
    def parse_error(status_code, body, headers):
        from gevanni.core.errors import HTTPErrorDetails

        detail = body.get("error", {}) if isinstance(body, dict) else {}
        return HTTPErrorDetails(
            code=detail.get("code"),
            message=detail.get("message"),
            retryable=status_code == 429 or 500 <= status_code < 600,
        )

    @classmethod
    def known_secrets(cls):
        key = os.environ.get("EXAMPLE_API_KEY", "")
        return {key} if key else set()

    @classmethod
    def config_secrets(cls, config):
        return {config.api_key} if isinstance(config, ExampleConfig) and config.api_key else set()

    async def headers(self, method, url):
        return {"X-Example-Key": self._config.api_key}

    def interpret(self, payload):
        return Interaction(
            request_id=payload.get("id"),
            status=self.normalize_status(payload["state"]),
            media=tuple(
                Media("image/png", data=base64.b64decode(item["data"]), url=item.get("url"))
                if "data" in item
                else Media("image/png", url=item["url"])
                for item in payload.get("images", [])
            ),
            provider_status=payload["state"],
        )

    async def create(self, job, parameters):
        response = await self.client.request("POST", "generate", json=parameters.model_dump())
        return self.interpret(response.json())

    async def fetch(self, request_id):
        reference = self.operation_reference(request_id, "fetch")
        response = await self.client.request("GET", f"generations/{reference.request_id}")
        return self.interpret(response.json())

    async def cancel(self, request_id):
        reference = self.operation_reference(request_id, "cancel")
        response = await self.client.request("POST", f"generations/{reference.request_id}/cancel")
        return self.interpret(response.json())
