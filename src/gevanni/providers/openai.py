"""OpenAI Responses API models, background operations and HTTP failures."""

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote

import httpx

from gevanni.errors import HTTPErrorDetails
from gevanni.jobs import Job
from gevanni.models import Model
from gevanni.providers.base import Interaction, Provider
from gevanni.results import InteractionReference


@dataclass(frozen=True)
class OpenAIConfig:
    api_key: str | None = field(default=None, repr=False)
    base_url: str | None = None

    def resolved(self) -> "OpenAIConfig":
        key = self.api_key if self.api_key is not None else os.environ.get("OPENAI_API_KEY", "")
        if not key.strip():
            raise ValueError("OPENAI_API_KEY is required")
        url = (
            self.base_url
            if self.base_url is not None
            else os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1")
        )
        return OpenAIConfig(key, url.rstrip("/") + "/")


class ResponsesModel(Model):
    input: str

    def _request(self) -> tuple[str, dict[str, Any]]:
        """Select an endpoint and body from one validated model instance.

        A model shared by multiple APIs can extend its single parameter schema
        and select its route here without registering the model ID twice.
        """
        return "responses", {"model": self.app_id, "input": self.input, "background": True}


class GPT62Astra(ResponsesModel):
    app_id = "gpt-6.2-astra"


class GPT62Sol(ResponsesModel):
    app_id = "gpt-6.2-sol"


class GPT61Terra(ResponsesModel):
    app_id = "gpt-6.1-terra"


class GPT6Luna(ResponsesModel):
    app_id = "gpt-6-luna"


class GPT6Astra(ResponsesModel):
    app_id = "gpt-6-astra"


class GPT6Sol(ResponsesModel):
    app_id = "gpt-6-sol"


class GPT61Sol(ResponsesModel):
    app_id = "gpt-6.1-sol"


class GPT6Cyber(ResponsesModel):
    app_id = "gpt-6-cyber"


class OpenAIProvider(Provider):
    name = "openai"
    config_type = OpenAIConfig
    accepts_request_id = True
    models = {
        model.app_id: model
        for model in (
            GPT62Astra,
            GPT62Sol,
            GPT61Terra,
            GPT6Luna,
            GPT6Astra,
            GPT6Sol,
            GPT61Sol,
            GPT6Cyber,
        )
    }
    status_map = {
        "queued": "in_progress",
        "in_progress": "in_progress",
        "completed": "completed",
        "failed": "failed",
        "cancelled": "cancelled",
        "incomplete": "incomplete",
    }

    @classmethod
    def known_secrets(cls) -> set[str]:
        key = os.environ.get("OPENAI_API_KEY", "")
        return {key} if key else set()

    @classmethod
    def config_secrets(cls, config: Any) -> set[str]:
        return {config.api_key} if isinstance(config, OpenAIConfig) and config.api_key else set()

    async def headers(self, method: str, url: str) -> dict[str, str]:
        config = self._config if self._config is not None else OpenAIConfig().resolved()
        return {"Authorization": f"Bearer {config.api_key}"}

    @staticmethod
    def parse_error(status_code: int, body: Any, headers: Mapping[str, str]) -> HTTPErrorDetails:
        detail = body.get("error") if isinstance(body, dict) else None
        detail = detail if isinstance(detail, dict) else {}
        code = detail.get("code")
        code = code if type(code) in (str, int) and code != "" else None
        message = detail.get("message")
        message = message if isinstance(message, str) else None
        limits = {
            "credit_balance_exhausted",
            "organization_spend_limit_exceeded",
            "project_spend_limit_exceeded",
            "organization_usage_limit_exceeded",
            "insufficient_quota",
        }
        limited = any(
            isinstance(value, str) and value in limits for value in (code, detail.get("type"))
        )
        headers = {key.lower(): value for key, value in headers.items()}
        return HTTPErrorDetails(
            code=code,
            message=message,
            request_id=headers.get("x-request-id"),
            retryable=status_code in {429, 500, 503} and not limited,
        )

    @classmethod
    def _interpret(cls, response: httpx.Response, *, model: str | None = None) -> Interaction:
        payload = response.json()
        if not isinstance(payload, dict):
            raise ValueError("OpenAI response must be a response object")
        request_id, raw_status = payload.get("id"), payload.get("status")
        if not isinstance(request_id, str) or not request_id:
            raise ValueError("OpenAI response has no response ID")
        status = cls.normalize_status(raw_status)
        metadata = {
            key: value for key, value in payload.items() if key not in {"id", "status", "output"}
        }
        if "x-request-id" in response.headers:
            metadata["request_id"] = response.headers["x-request-id"]
        return Interaction(
            request_id,
            status,
            reference=InteractionReference(request_id, model=payload.get("model") or model),
            provider_status=raw_status,
            metadata=metadata,
            value=payload,
        )

    async def create(self, job: Job, parameters: ResponsesModel) -> Interaction:
        path, body = parameters._request()
        response = await self.client.request("POST", path, json=body, create=True)
        return self._interpret(response, model=job.app_id)

    async def fetch(self, request_id: InteractionReference | str) -> Interaction:
        reference = self.operation_reference(request_id, "fetch")
        response = await self.client.request(
            "GET", f"responses/{quote(reference.request_id, safe='')}", retry=True
        )
        return self._interpret(response, model=reference.model)

    async def cancel(self, request_id: InteractionReference | str) -> Interaction:
        reference = self.operation_reference(request_id, "cancel")
        response = await self.client.request(
            "POST", f"responses/{quote(reference.request_id, safe='')}/cancel"
        )
        return self._interpret(response, model=reference.model)
