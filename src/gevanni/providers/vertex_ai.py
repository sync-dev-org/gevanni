"""Agent Platform generation APIs using shared jobs, storage and Google ADC."""

import asyncio
import base64
import mimetypes
import os
from pathlib import Path
from typing import Any, ClassVar, Literal, Self
from urllib.parse import quote

import google.auth
from google.auth.credentials import Credentials
from google.auth.transport.requests import Request
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from gevanni.http import RestClient
from gevanni.jobs import Job
from gevanni.media import Media
from gevanni.models import Model
from gevanni.providers.base import Interaction
from gevanni.providers.gemini import GeminiModel, GeminiProvider, NanoBanana, OmniFlash


class VertexImage(NanoBanana):
    generation_api = "generateContent"

    @field_validator("seed")
    @classmethod
    def unsupported_seed(cls, value: int | None) -> None:
        if value is not None:
            raise ValueError(f"seed is not supported for {cls.app_id} on vertex-ai")
        return None


class VertexNanoBanana(VertexImage):
    app_id = "gemini-nano-banana-2.1"


class VertexProImage(VertexImage):
    app_id = "gemini-3-pro-image"

    # The model card contradicts itself about video input, so do not accept it.
    videos: list[Path] = Field(default_factory=list, max_length=0)


class VertexFlashImage(VertexImage):
    app_id = "gemini-3.1-flash-image"

    image_size: Literal["512", "1K", "2K", "4K"] | None = None


class VertexFlashLiteImage(VertexImage):
    app_id = "gemini-3.1-flash-lite-image"

    image_size: Literal["1K"] | None = None


class Vertex25FlashImage(VertexImage):
    app_id = "gemini-2.5-flash-image"

    aspect_ratio: (
        Literal["1:1", "2:3", "3:2", "3:4", "4:3", "4:5", "5:4", "9:16", "16:9", "21:9"] | None
    ) = None
    image_size: None = None
    videos: list[Path] = Field(default_factory=list, max_length=0)


class TTSSpeaker(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(min_length=1)
    voice: str = Field(min_length=1)


class TTSTurn(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    speaker: str = Field(min_length=1)
    text: str = Field(min_length=1)
    style: str | None = Field(default=None, min_length=1)


class VertexFlashTTS(Model):
    app_id = "gemini-3.8-flash-tts"
    generation_api: ClassVar[str] = "generateContent"

    prompt: str | None = Field(default=None, min_length=1)
    voice: str | None = Field(default=None, min_length=1)
    style: str | None = Field(default=None, min_length=1)
    speakers: list[TTSSpeaker] | None = Field(default=None, min_length=2, max_length=2)
    turns: list[TTSTurn] | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def speech_mode(self) -> Self:
        if self.prompt is not None:
            if self.speakers is not None or self.turns is not None:
                raise ValueError("prompt and (speakers, turns) are mutually exclusive")
            return self
        if self.speakers is None or self.turns is None:
            raise ValueError("Provide prompt or both speakers and turns")
        if self.voice is not None or self.style is not None:
            raise ValueError("For dialogue, set voice in speakers and style in turns")
        names = {speaker.name for speaker in self.speakers}
        if len(names) != len(self.speakers):
            raise ValueError("Speaker names must be unique")
        if any(turn.speaker not in names for turn in self.turns):
            raise ValueError("Every turns speaker must match a name in speakers")
        return self


class VertexFlashLiteTTS(VertexFlashTTS):
    app_id = "gemini-3.8-flash-lite-tts"


class VertexLyria(Model):
    app_id = "lyria-002"
    generation_api: ClassVar[str] = "predict"

    prompt: str = Field(min_length=1)
    negative_prompt: str | None = None
    seed: int | None = Field(default=None, strict=True)
    sample_count: int | None = Field(default=None, ge=1, le=4, strict=True)

    @model_validator(mode="after")
    def exclusive_sample_controls(self) -> Self:
        if self.seed is not None and self.sample_count is not None:
            raise ValueError("seed and sample_count are mutually exclusive")
        return self


class VertexAIProvider(GeminiProvider):
    name = "vertex-ai"
    models = {
        model.app_id: model
        for model in (
            VertexNanoBanana,
            VertexProImage,
            VertexFlashImage,
            VertexFlashLiteImage,
            Vertex25FlashImage,
            OmniFlash,
            VertexFlashTTS,
            VertexFlashLiteTTS,
            VertexLyria,
        )
    }

    def __init__(self, client: RestClient) -> None:
        super().__init__(client)
        project = os.environ.get("GOOGLE_CLOUD_PROJECT", "").strip()
        if not project:
            raise ValueError("GOOGLE_CLOUD_PROJECT is required")
        location = os.environ.get("GOOGLE_CLOUD_LOCATION", "global").strip()
        if not location:
            raise ValueError("GOOGLE_CLOUD_LOCATION must not be empty")
        self._location_path = (
            f"v1/projects/{quote(project, safe='')}/locations/{quote(location, safe='')}"
        )
        self.interactions_path = f"{self._location_path}/interactions"
        self._credentials: Credentials | None = None

    @staticmethod
    def _generate_speech_body(parameters: VertexFlashTTS) -> dict[str, Any]:
        config: dict[str, Any] = {"responseModalities": ["AUDIO"]}
        if parameters.prompt is not None:
            part: dict[str, Any] = {"text": parameters.prompt}
            if parameters.style is not None:
                part["speechMetadata"] = {"style": parameters.style}
            parts = [part]
            if parameters.voice is not None:
                config["speechConfig"] = {"voiceConfig": {"voice": parameters.voice}}
        else:
            parts = [
                {
                    "text": turn.text,
                    "speechMetadata": {
                        "speaker": turn.speaker,
                        **({"style": turn.style} if turn.style is not None else {}),
                    },
                }
                for turn in parameters.turns
            ]
            config["speechConfig"] = {
                "multiSpeakerVoiceConfig": {
                    "speakerVoiceConfigs": [
                        {"speaker": speaker.name, "voiceConfig": {"voice": speaker.voice}}
                        for speaker in parameters.speakers
                    ]
                }
            }
        return {
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": config,
        }

    @staticmethod
    def _generate_content_body(parameters: VertexImage | VertexFlashTTS) -> dict[str, Any]:
        if isinstance(parameters, VertexFlashTTS):
            return VertexAIProvider._generate_speech_body(parameters)
        parts = [{"text": parameters.prompt}]
        for path in (*parameters.images, *parameters.videos):
            parts.append(
                {
                    "inlineData": {
                        "mimeType": mimetypes.guess_type(path.name)[0],
                        "data": base64.b64encode(path.read_bytes()).decode("ascii"),
                    }
                }
            )
        config: dict[str, Any] = {"responseModalities": ["IMAGE"]}
        image_config = {
            key: value
            for key, value in (
                ("aspectRatio", parameters.aspect_ratio),
                ("imageSize", parameters.image_size),
            )
            if value is not None
        }
        if image_config:
            config["imageConfig"] = image_config
        return {
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": config,
        }

    @staticmethod
    def _interpret_generate_content(payload: Any) -> Interaction:
        if not isinstance(payload, dict):
            raise ValueError("Agent Platform response must be a generateContent object")
        media = []
        for candidate in payload.get("candidates", []):
            for part in candidate.get("content", {}).get("parts", []):
                if "inlineData" not in part:
                    continue
                inline = part["inlineData"]
                media.append(
                    Media(
                        mime_type=inline["mimeType"],
                        data=base64.b64decode(inline["data"], validate=True),
                    )
                )
        return Interaction(request_id=None, status="completed", media=tuple(media))

    @staticmethod
    def _predict_body(parameters: VertexLyria) -> dict[str, Any]:
        instance = parameters.model_dump(exclude_none=True, exclude={"sample_count"})
        config = (
            {} if parameters.sample_count is None else {"sample_count": parameters.sample_count}
        )
        return {"instances": [instance], "parameters": config}

    @staticmethod
    def _interpret_predict(payload: Any) -> Interaction:
        if not isinstance(payload, dict):
            raise ValueError("Agent Platform response must be a predict object")
        media = []
        for prediction in payload.get("predictions", []):
            audio = prediction.get("bytesBase64Encoded")
            if audio is None:
                audio = prediction.get("audioContent")
            if not isinstance(audio, str) or not audio:
                raise ValueError(
                    "Lyria prediction has no audio data (bytesBase64Encoded or audioContent)"
                )
            media.append(
                Media(
                    mime_type=prediction.get("mimeType", "audio/wav"),
                    data=base64.b64decode(audio, validate=True),
                )
            )
        return Interaction(request_id=None, status="completed", media=tuple(media))

    async def create(
        self, job: Job, parameters: GeminiModel | VertexFlashTTS | VertexLyria
    ) -> Interaction:
        if parameters.generation_api == "generateContent":
            response = await self.client.request(
                "POST",
                f"{self._location_path}/publishers/google/models/"
                f"{quote(parameters.app_id, safe='')}:generateContent",
                json=self._generate_content_body(parameters),
            )
            return self._interpret_generate_content(response.json())
        if parameters.generation_api == "predict":
            response = await self.client.request(
                "POST",
                f"{self._location_path}/publishers/google/models/"
                f"{quote(parameters.app_id, safe='')}:predict",
                json=self._predict_body(parameters),
            )
            return self._interpret_predict(response.json())
        return await super().create(job, parameters)

    @classmethod
    def known_secrets(cls) -> set[str]:
        return set()

    @classmethod
    def connection(cls) -> tuple[str, dict[str, str]]:
        base_url = os.environ.get("GOOGLE_VERTEX_BASE_URL", "https://aiplatform.googleapis.com")
        return base_url.rstrip("/") + "/", {}

    def _authentication_headers(self, method: str, url: str) -> dict[str, str]:
        if self._credentials is None:
            self._credentials, _ = google.auth.default(
                scopes=["https://www.googleapis.com/auth/cloud-platform"]
            )
        credentials = self._credentials
        if credentials.token:
            self.secrets.add(credentials.token)
        headers: dict[str, str] = {}
        try:
            credentials.before_request(Request(), method, url, headers)
        finally:
            if credentials.token:
                self.secrets.add(credentials.token)
        return headers

    async def headers(self, method: str, url: str) -> dict[str, str]:
        return await asyncio.to_thread(self._authentication_headers, method, url)
