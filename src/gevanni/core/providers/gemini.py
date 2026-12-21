"""Gemini Interactions API request mapping and raw REST response interpretation."""

import os
from dataclasses import dataclass, field
from typing import Any, ClassVar

from pydantic import Field

from gevanni.core.http import BaseURL
from gevanni.core.inputs import LocalFile
from gevanni.core.parameters import (
    Flash25ImageParameters,
    FlashImageParameters,
    MusicParameters,
    TTSParameters,
)
from gevanni.core.providers._google import (
    FlashLiteImage,
    GeminiImage,
    GeminiModel,
    GeminiReferenceImages,
    GoogleInteractionsProvider,
    Lyria4,
    NanoBanana,
    NanoBanana3,
    OmniFlash,
    ProImage,
)

_CONTENT_BLOCK_CODES = (
    "prohibited_content",
    "recitation",
    "safety",
    "blocklist",
    "content_blocked",
)


@dataclass(frozen=True)
class GeminiConfig:
    api_key: str | None = field(default=None, repr=False)
    base_url: str | None = None

    def resolved(self) -> "GeminiConfig":
        key = self.api_key if self.api_key is not None else os.environ.get("GEMINI_API_KEY", "")
        if not key.strip():
            raise ValueError("GEMINI_API_KEY is required")
        base_url = BaseURL.from_env(
            "GOOGLE_GEMINI_BASE_URL",
            "https://generativelanguage.googleapis.com",
            override=self.base_url,
        )
        return GeminiConfig(api_key=key, base_url=base_url)


class FlashImage(FlashImageParameters, GeminiImage):
    app_id = "gemini-3.1-flash-image"
    seed_field = "seed"

    images: GeminiReferenceImages = Field(default_factory=list)


class Flash25Image(Flash25ImageParameters, GeminiImage):
    app_id = "gemini-2.5-flash-image"


class FlashTTS(TTSParameters):
    app_id = "gemini-3.8-flash-tts"
    generation_api: ClassVar[str] = "interactions"


class FlashLiteTTS(FlashTTS):
    app_id = "gemini-3.8-flash-lite-tts"


class Lyria3Pro(MusicParameters):
    app_id = "lyria-3-pro-preview"
    generation_api: ClassVar[str] = "interactions"


class Lyria3Clip(Lyria3Pro):
    app_id = "lyria-3-clip-preview"


class Lyria35(Lyria3Pro):
    app_id = "lyria-3.5"

    images: list[LocalFile] = Field(
        default_factory=list, max_length=10, json_schema_extra={"ui": {"important": True}}
    )


class GeminiProvider(GoogleInteractionsProvider):
    name = "gemini"
    config_type = GeminiConfig
    _video_delivery_uri = True
    models = {
        model.app_id: model
        for model in (
            NanoBanana,
            NanoBanana3,
            OmniFlash,
            ProImage,
            FlashImage,
            FlashLiteImage,
            Flash25Image,
            FlashTTS,
            FlashLiteTTS,
            Lyria3Pro,
            Lyria3Clip,
            Lyria35,
            Lyria4,
        )
    }

    def _request_body(
        self, parameters: GeminiModel | TTSParameters | MusicParameters | Lyria4
    ) -> dict[str, Any]:
        if not isinstance(parameters, Lyria4):
            return super()._request_body(parameters)
        content = [{"type": "text", "text": parameters.prompt}]
        if parameters.reference_audio is not None:
            audio = self._inline_content("audio", parameters.reference_audio)
            if audio["mime_type"] == "audio/x-wav":
                audio["mime_type"] = "audio/wav"
            content.append(audio)
        body = {
            "model": parameters.app_id,
            "input": [{"type": "user_input", "content": content}],
        }
        if parameters.previous_interaction_id is not None:
            body["previous_interaction_id"] = parameters.previous_interaction_id
        if parameters.output_format == "wav":
            body["response_format"] = {"type": "audio", "mime_type": "audio/wav"}
        return body

    @classmethod
    def _response_status(cls, payload: dict[str, Any]) -> str:
        status = super()._response_status(payload)
        errors = payload.get("errors")
        if (
            status == "failed"
            and isinstance(errors, list)
            and any(
                isinstance(error, dict) and error.get("code") in _CONTENT_BLOCK_CODES
                for error in errors
            )
        ):
            return "rejected"
        return status

    async def headers(self, method: str, url: str) -> dict[str, str]:
        if self._config is None:
            return await super().headers(method, url)
        return {"x-goog-api-key": self._config.api_key}

    @classmethod
    def connection(cls) -> tuple[str, dict[str, str]]:
        config = GeminiConfig().resolved()
        return config.base_url, {"x-goog-api-key": config.api_key}
