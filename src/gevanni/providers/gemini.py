"""Gemini Interactions API request mapping and raw REST response interpretation."""

import base64
import mimetypes
import os
from pathlib import Path
from typing import Any, ClassVar, Literal
from urllib.parse import quote

from pydantic import Field

from gevanni.config import GeminiConfig
from gevanni.http import RestClient
from gevanni.jobs import Job
from gevanni.media import Media
from gevanni.parameters import (
    Flash25ImageParameters,
    FlashImageParameters,
    FlashLiteImageParameters,
    ImageParameters,
    MediaParameters,
    MusicParameters,
    ProImageParameters,
    TTSParameters,
)
from gevanni.providers.base import Interaction, Provider


class GeminiModel(MediaParameters):
    output_type: ClassVar[str]
    background: ClassVar[bool] = False
    generation_api: ClassVar[str] = "interactions"

    seed: int | None = Field(default=None, strict=True)


class NanoBanana(ImageParameters, GeminiModel):
    app_id = "gemini-nano-banana-2.1"
    output_type = "image"


class ProImage(ProImageParameters, NanoBanana):
    app_id = "gemini-3-pro-image"


class FlashImage(FlashImageParameters, NanoBanana):
    app_id = "gemini-3.1-flash-image"


class FlashLiteImage(FlashLiteImageParameters, NanoBanana):
    app_id = "gemini-3.1-flash-lite-image"


class Flash25Image(Flash25ImageParameters, NanoBanana):
    app_id = "gemini-2.5-flash-image"


class OmniFlash(GeminiModel):
    app_id = "gemini-omni-1.2-flash"
    output_type = "video"
    background = True

    aspect_ratio: Literal["16:9", "9:16"] | None = None
    resolution: Literal["360p", "720p", "1080p", "4k"] | None = None
    duration: str | None = Field(default=None, pattern=r"^(?:[3-9]|1[0-5])s$")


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

    images: list[Path] = Field(default_factory=list, max_length=10)


GeminiParameters = GeminiModel | FlashTTS | Lyria3Pro


class GeminiProvider(Provider):
    name = "gemini"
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
    interactions_path = "v1beta/interactions"

    def __init__(self, client: RestClient, *, config: GeminiConfig | None = None) -> None:
        super().__init__(client)
        self._config = config
        if config is not None and config.api_key:
            self.secrets.add(config.api_key)

    async def headers(self, method: str, url: str) -> dict[str, str]:
        if self._config is None:
            return await super().headers(method, url)
        return {"x-goog-api-key": self._config.api_key}

    @classmethod
    def known_secrets(cls) -> set[str]:
        key = os.environ.get("GEMINI_API_KEY", "")
        return {key} if key else set()

    @classmethod
    def connection(cls) -> tuple[str, dict[str, str]]:
        from gevanni.auth import gemini_connection

        return gemini_connection()

    @staticmethod
    def _speech_body(parameters: FlashTTS) -> dict[str, Any]:
        config = {}
        if parameters.prompt is not None:
            part = {"type": "text", "text": parameters.prompt}
            if parameters.style is not None:
                part["annotations"] = [{"type": "speech_metadata", "style": parameters.style}]
            content = [part]
            if parameters.voice is not None:
                config["speech_config"] = [{"voice": parameters.voice}]
        else:
            content = [
                {
                    "type": "text",
                    "text": turn.text,
                    "annotations": [
                        {
                            "type": "speech_metadata",
                            "speaker": turn.speaker,
                            **({"style": turn.style} if turn.style is not None else {}),
                        }
                    ],
                }
                for turn in parameters.turns
            ]
            config["speech_config"] = {
                "speakers": [
                    {"speaker": speaker.name, "voice": speaker.voice}
                    for speaker in parameters.speakers
                ]
            }
        body = {
            "model": parameters.app_id,
            "input": [{"type": "user_input", "content": content}],
            "response_format": {"type": "audio"},
        }
        if config:
            body["generation_config"] = config
        return body

    def _request_body(self, parameters: GeminiParameters) -> dict[str, Any]:
        if isinstance(parameters, FlashTTS):
            return self._speech_body(parameters)
        content = [{"type": "text", "text": parameters.prompt}]
        inputs = [("image", parameters.images)]
        if isinstance(parameters, GeminiModel):
            inputs.append(("video", parameters.videos))
        for kind, paths in inputs:
            content.extend(
                {
                    "type": kind,
                    "mime_type": mimetypes.guess_type(path.name)[0],
                    "data": base64.b64encode(path.read_bytes()).decode("ascii"),
                }
                for path in paths
            )
        body = {
            "model": parameters.app_id,
            "input": [{"type": "user_input", "content": content}],
        }
        if isinstance(parameters, Lyria3Pro):
            return body
        fields = parameters.model_dump(exclude_none=True)
        output = {"type": parameters.output_type}
        output.update(
            {
                key: fields[key]
                for key in ("aspect_ratio", "image_size", "resolution", "duration")
                if key in fields
            }
        )
        body["response_format"] = output
        if parameters.seed is not None:
            body["generation_config"] = {"seed": parameters.seed}
        if parameters.background:
            body.update(background=True, store=True)
        return body

    @classmethod
    def _interpret(cls, payload: Any) -> Interaction:
        if not isinstance(payload, dict):
            raise ValueError("Gemini response must be an interaction object")
        request_id, status = payload.get("id"), payload.get("status")
        if not isinstance(request_id, str) or not request_id:
            raise ValueError("Gemini response has no interaction ID")
        if status not in {
            "in_progress",
            "completed",
            "failed",
            "cancelled",
            "incomplete",
            "requires_action",
            "requires_continuation",
        }:
            raise ValueError("Gemini response has an unknown interaction status")
        media = []
        if status == "completed":
            model = cls.models.get(payload.get("model"))
            music = model is not None and issubclass(model, MusicParameters)
            has_audio = False
            for step in payload.get("steps", []):
                if step.get("type") != "model_output":
                    continue
                for part in step.get("content", []):
                    kind = part.get("type")
                    if kind == "text" and music:
                        text = part.get("text")
                        if not isinstance(text, str):
                            raise ValueError("Gemini returned music text without text data")
                        media.append(Media(mime_type="text/plain", data=text.encode("utf-8")))
                        continue
                    if kind not in {"image", "video", "audio"}:
                        continue
                    if not isinstance(part.get("data"), str):
                        raise ValueError("Gemini returned media without inline data")
                    data = base64.b64decode(part["data"], validate=True)
                    if kind == "audio":
                        if not data:
                            raise ValueError("Gemini returned empty audio output")
                        has_audio = True
                    media.append(Media(mime_type=part["mime_type"], data=data))
            if music and not has_audio:
                raise ValueError("Gemini music completed without audio output")
        return Interaction(request_id=request_id, status=status, media=tuple(media))

    async def create(self, job: Job, parameters: GeminiParameters) -> Interaction:
        response = await self.client.request(
            "POST", self.interactions_path, json=self._request_body(parameters)
        )
        return self._interpret(response.json())

    async def fetch(self, request_id: str) -> Interaction:
        response = await self.client.request(
            "GET", f"{self.interactions_path}/{quote(request_id, safe='')}", retry=True
        )
        return self._interpret(response.json())

    async def cancel(self, request_id: str) -> Interaction:
        response = await self.client.request(
            "POST", f"{self.interactions_path}/{quote(request_id, safe='')}/cancel"
        )
        return self._interpret(response.json())
