"""litellm proxy routes for the Gemini Interactions and OpenAI Images models it relays."""

import os
from dataclasses import dataclass, field, replace
from typing import Any

import httpx

from gevanni.core.jobs import Job
from gevanni.core.models import Model
from gevanni.core.providers._google import (
    FlashLiteImage,
    GoogleInteractionsProvider,
    NanoBanana,
    OmniFlash,
    ProImage,
)
from gevanni.core.providers._openai import (
    GPTImage2,
    GPTImage25Flare,
    GPTImage25Sunburst,
    GPTImageModel,
    create_image,
)
from gevanni.core.providers.base import Interaction
from gevanni.core.results import InteractionReference


@dataclass(frozen=True)
class LiteLLMConfig:
    api_key: str | None = field(default=None, repr=False)
    base_url: str | None = None

    def resolved(self) -> "LiteLLMConfig":
        key = self.api_key if self.api_key is not None else os.environ.get("LITELLM_API_KEY", "")
        if not key.strip():
            raise ValueError("LITELLM_API_KEY is required")
        base_url = (
            self.base_url if self.base_url is not None else os.environ.get("LITELLM_BASE_URL", "")
        )
        if not base_url.strip():
            raise ValueError("LITELLM_BASE_URL is required")
        return LiteLLMConfig(api_key=key, base_url=base_url.rstrip("/") + "/")


class LiteLLMProvider(GoogleInteractionsProvider):
    """Send Gemini models as Interactions and GPT Image models to the OpenAI Images paths.

    litellm resolves an interaction by the model name it was created with, so bare IDs
    need a model and references keep the requested name rather than the response's.
    """

    name = "litellm"
    config_type = LiteLLMConfig
    accepts_request_id = False
    images_path = "v1/"
    models = {
        model.app_id: model
        for model in (
            NanoBanana,
            ProImage,
            FlashLiteImage,
            OmniFlash,
            GPTImage25Sunburst,
            GPTImage25Flare,
            GPTImage2,
        )
    }

    @classmethod
    def known_secrets(cls) -> set[str]:
        key = os.environ.get("LITELLM_API_KEY", "")
        return {key} if key else set()

    @classmethod
    def credentials_configured(cls) -> bool:
        return bool(cls.known_secrets()) and bool(os.environ.get("LITELLM_BASE_URL", ""))

    @classmethod
    def config_secrets(cls, config: Any) -> set[str]:
        return {config.api_key} if isinstance(config, LiteLLMConfig) and config.api_key else set()

    async def headers(self, method: str, url: str) -> dict[str, str]:
        config = self._config if self._config is not None else LiteLLMConfig().resolved()
        images = httpx.URL(config.base_url).path + self.images_path
        if httpx.URL(url).path.startswith(images):
            return {"Authorization": f"Bearer {config.api_key}"}
        return {"x-goog-api-key": config.api_key}

    def operation_headers(self, reference: InteractionReference) -> dict[str, str]:
        return {"x-litellm-model": reference.model}

    @classmethod
    def _interpret(cls, payload: Any, *, model: str | None = None) -> Interaction:
        interaction = super()._interpret(payload, model=model)
        if model is None:
            return interaction
        return replace(interaction, reference=replace(interaction.reference, model=model))

    async def create(self, job: Job, parameters: Model) -> Interaction:
        if isinstance(parameters, GPTImageModel):
            return await create_image(
                self.client, parameters, job.app_id, path_prefix=self.images_path
            )
        return await super().create(job, parameters)
