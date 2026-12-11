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
    GoogleInteractionsProvider,
    NanoBanana,
    OmniFlash,
    ProImage,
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


class FlashImage(FlashImageParameters, NanoBanana):
    app_id = "gemini-3.1-flash-image"


class Flash25Image(Flash25ImageParameters, NanoBanana):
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
    models = {
        model.app_id: model
        for model in (
            NanoBanana,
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
        )
    }

    @classmethod
    def resolve_config(cls, config: Any = None) -> GeminiConfig | None:
        # Keep connection() overrides usable when callers supply no settings.
        if config is None:
            return None
        return super().resolve_config(config)

    @classmethod
    def config_secrets(cls, config: Any) -> set[str]:
        return {config.api_key} if isinstance(config, GeminiConfig) and config.api_key else set()

    async def headers(self, method: str, url: str) -> dict[str, str]:
        if self._config is None:
            return await super().headers(method, url)
        return {"x-goog-api-key": self._config.api_key}

    @classmethod
    def known_secrets(cls) -> set[str]:
        key = os.environ.get("GEMINI_API_KEY", "")
        return {key} if key else set()

    @classmethod
    def credentials_configured(cls) -> bool:
        return bool(cls.known_secrets()) and BaseURL.environment_valid("GOOGLE_GEMINI_BASE_URL")

    @classmethod
    def connection(cls) -> tuple[str, dict[str, str]]:
        config = GeminiConfig().resolved()
        return config.base_url, {"x-goog-api-key": config.api_key}
