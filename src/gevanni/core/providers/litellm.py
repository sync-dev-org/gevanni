"""litellm proxy routes for the Gemini Interactions and OpenAI Images models it relays."""

import base64
import os
from dataclasses import dataclass, field, replace
from typing import Any, Self
from urllib.parse import quote

import httpx
from pydantic import Field, ValidationInfo, field_validator, model_validator

from gevanni.core.http import BaseURL
from gevanni.core.inputs import LocalFile
from gevanni.core.jobs import Job
from gevanni.core.media import Media
from gevanni.core.models import Model
from gevanni.core.parameters import FlashLiteImageSize, ImageAspectRatio, ImageSize
from gevanni.core.providers._google import GoogleInteractionsProvider, OmniFlash
from gevanni.core.providers._openai import (
    GPTImage2,
    GPTImage2Edit,
    GPTImage25Flare,
    GPTImage25FlareEdit,
    GPTImage25Sunburst,
    GPTImage25SunburstEdit,
    GPTImageModel,
    check_edit_images,
    create_image,
    local_file,
    send_request,
)
from gevanni.core.providers.base import Interaction
from gevanni.core.results import InteractionReference


class GeminiImage(Model):
    """A Gemini image model that litellm lists as image_generation behind the Images API."""

    prompt: str = Field(
        min_length=1, max_length=32000, json_schema_extra={"ui": {"field": "textarea"}}
    )
    n: int = Field(
        default=1, ge=1, le=10, strict=True, json_schema_extra={"ui": {"important": True}}
    )
    aspect_ratio: ImageAspectRatio | None = Field(
        default=None, json_schema_extra={"ui": {"important": True}}
    )
    image_size: ImageSize | None = Field(
        default=None, json_schema_extra={"ui": {"important": True}}
    )


class GeminiImageEdit(GeminiImage):
    """Edit images through litellm with one to sixteen required local image files."""

    image: LocalFile | list[LocalFile]

    @field_validator("image")
    @classmethod
    def reference_images(
        cls, value: LocalFile | list[LocalFile], info: ValidationInfo
    ) -> LocalFile | list[LocalFile]:
        paths = value if isinstance(value, list) else [value]
        resolved = [local_file(path, info) for path in paths]
        return resolved if isinstance(value, list) else resolved[0]

    @model_validator(mode="after")
    def edit_images(self) -> Self:
        check_edit_images(self)
        return self

    def references(self) -> list[LocalFile]:
        return self.image if isinstance(self.image, list) else [self.image]


class NanoBanana(GeminiImage):
    app_id = "gemini-nano-banana-2.1"


class ProImage(GeminiImage):
    app_id = "gemini-3-pro-image"


class FlashLiteImage(GeminiImage):
    app_id = "gemini-3.1-flash-lite-image"
    image_size: FlashLiteImageSize | None = None


class NanoBananaEdit(GeminiImageEdit):
    app_id = NanoBanana.app_id + "/edit"


class ProImageEdit(GeminiImageEdit):
    app_id = ProImage.app_id + "/edit"


class FlashLiteImageEdit(GeminiImageEdit):
    app_id = FlashLiteImage.app_id + "/edit"
    image_size: FlashLiteImageSize | None = None


_SIGNATURES = (
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"RIFF", "image/webp"),
)


def _image_mime(data: bytes) -> str:
    return next((mime for prefix, mime in _SIGNATURES if data.startswith(prefix)), "image/png")


@dataclass(frozen=True)
class LiteLLMConfig:
    api_key: str | None = field(default=None, repr=False)
    base_url: str | None = None

    def resolved(self) -> "LiteLLMConfig":
        key = self.api_key if self.api_key is not None else os.environ.get("LITELLM_API_KEY", "")
        if not key.strip():
            raise ValueError("LITELLM_API_KEY is required")
        if self.base_url is not None and not self.base_url.strip():
            raise ValueError("LITELLM_BASE_URL is required")
        base_url = BaseURL.from_env("LITELLM_BASE_URL", override=self.base_url)
        return LiteLLMConfig(api_key=key, base_url=base_url)


# Omni through litellm waits for the video in the creating request. A litellm proxy before
# v1.111.0 sends ``GET v1beta/interactions/{id}`` to Google AI Studio without the accepted
# deployment's credentials, so a background interaction cannot be polled; a synchronous
# interaction returns its outputs in the create response instead. The schema stays Omni's.
class LiteLLMOmniFlash(OmniFlash):
    model_config = {**OmniFlash.model_config, "title": "OmniFlash"}
    background = False


class LiteLLMProvider(GoogleInteractionsProvider):
    """Send Omni as an Interaction and image models to the OpenAI Images paths.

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
            LiteLLMOmniFlash,
            GPTImage25Sunburst,
            GPTImage25Flare,
            GPTImage2,
            NanoBananaEdit,
            ProImageEdit,
            FlashLiteImageEdit,
            GPTImage25SunburstEdit,
            GPTImage25FlareEdit,
            GPTImage2Edit,
        )
    }

    @classmethod
    def known_secrets(cls) -> set[str]:
        key = os.environ.get("LITELLM_API_KEY", "")
        return {key} if key else set()

    @classmethod
    def credentials_configured(cls) -> bool:
        return (
            bool(cls.known_secrets())
            and bool(os.environ.get("LITELLM_BASE_URL", ""))
            and BaseURL.environment_valid("LITELLM_BASE_URL")
        )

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
        return {"x-litellm-model": self._operation_model(reference)}

    @staticmethod
    def _operation_model(reference: InteractionReference) -> str:
        for url in (reference.status_url, reference.cancel_url):
            if url and (model := httpx.URL(url).params.get("model")):
                return model
        return reference.model

    def operation_url(self, reference: InteractionReference, operation: str) -> str:
        url = super().operation_url(reference, operation)
        return str(httpx.URL(url).copy_merge_params({"model": self._operation_model(reference)}))

    @classmethod
    def _interpret(cls, response: httpx.Response, *, model: str | None = None) -> Interaction:
        interaction = super()._interpret(response, model=model)
        reference = replace(interaction.reference, model=model or interaction.reference.model)
        if deployment := response.headers.get("x-litellm-model-id"):
            path = f"{cls.interactions_path}/{quote(reference.request_id, safe='')}"
            reference = replace(
                reference,
                status_url=str(httpx.URL(path).copy_merge_params({"model": deployment})),
                cancel_url=str(
                    httpx.URL(path + "/cancel").copy_merge_params({"model": deployment})
                ),
            )
        return replace(interaction, reference=reference)

    async def create(self, job: Job, parameters: Model) -> Interaction:
        if isinstance(parameters, GeminiImage):
            body = {
                "model": job.app_id.removesuffix("/edit"),
                "prompt": parameters.prompt,
                "n": parameters.n,
                **parameters.model_dump(include={"aspect_ratio", "image_size"}, exclude_none=True),
            }
            if isinstance(parameters, GeminiImageEdit):
                path = "images/edits"
                files = [("image[]", image) for image in parameters.references()]
            else:
                path = "images/generations"
                files = []
            response = await send_request(self.client, self.images_path + path, body, files)
            payload = response.json()
            images = [base64.b64decode(item["b64_json"]) for item in payload.get("data", [])]
            metadata = {key: value for key, value in payload.items() if key != "data"}
            return Interaction(
                request_id=None,
                status="completed",
                reference=InteractionReference(None, model=job.app_id),
                metadata=metadata,
                media=tuple(Media(_image_mime(data), data=data) for data in images),
            )
        if isinstance(parameters, GPTImageModel):
            return await create_image(
                self.client, parameters, job.app_id, path_prefix=self.images_path
            )
        return await super().create(job, parameters)
