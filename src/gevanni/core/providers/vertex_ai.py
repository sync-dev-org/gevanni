"""Agent Platform generation APIs using shared jobs, storage and Google ADC."""

import asyncio
import base64
import binascii
import os
import threading
import warnings
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, ClassVar, Self
from urllib.parse import quote

import google.auth
import httpx
from google.auth import _cloud_sdk
from google.auth.credentials import Credentials, with_scopes_if_required
from google.auth.transport.requests import Request
from pydantic import Field, model_validator

from gevanni.core.errors import APIError, FieldRuleError, GevanniError
from gevanni.core.http import BaseURL, RestClient
from gevanni.core.inputs import LocalFile, input_mime
from gevanni.core.jobs import Job
from gevanni.core.media import Media
from gevanni.core.models import Model
from gevanni.core.parameters import (
    ContentSafetyCategory,
    Flash25ImageParameters,
    FlashImageParameters,
    FlashLiteImageParameters,
    ImageParameters,
    MusicParameters,
    NanoBanana3Parameters,
    ProImageParameters,
    SafetySetting,
    TTSParameters,
)
from gevanni.core.providers._google import GeminiModel, GoogleInteractionsProvider, OmniFlash
from gevanni.core.providers.base import NO_VALUE, Interaction
from gevanni.core.sse import json_events

# Candidate.FinishReason values that refuse or truncate the output. The others describe a
# natural stop, a malformed output or an unspecified reason.
# https://docs.cloud.google.com/gemini-enterprise-agent-platform/reference/rest/v1/GenerateContentResponse
_FINISH_REASON_STATUSES = {
    "SAFETY": "rejected",
    "RECITATION": "rejected",
    "BLOCKLIST": "rejected",
    "PROHIBITED_CONTENT": "rejected",
    "SPII": "rejected",
    "MODEL_ARMOR": "rejected",
    "IMAGE_SAFETY": "rejected",
    "IMAGE_PROHIBITED_CONTENT": "rejected",
    "IMAGE_RECITATION": "rejected",
    "MAX_TOKENS": "incomplete",
    "CONTINUATION": "incomplete",
}


@dataclass(frozen=True)
class VertexAIConfig:
    project: str | None = None
    location: str | None = None
    base_url: str | None = None
    credentials: Credentials | None = field(default=None, repr=False)

    def resolved(self) -> "VertexAIConfig":
        project = (
            self.project if self.project is not None else os.environ.get("GOOGLE_CLOUD_PROJECT", "")
        )
        location = (
            self.location
            if self.location is not None
            else os.environ.get("GOOGLE_CLOUD_LOCATION", "global")
        )
        if not location.strip():
            raise ValueError("GOOGLE_CLOUD_LOCATION must not be empty")
        base_url = BaseURL.from_env(
            "GOOGLE_VERTEX_BASE_URL", "https://aiplatform.googleapis.com", override=self.base_url
        )
        return VertexAIConfig(
            project=project.strip(),
            location=location.strip(),
            base_url=base_url,
            credentials=self.credentials,
        )


def _default_credentials() -> Credentials:
    """Find ADC as google.auth.default() does, without running gcloud for an unused project."""
    scopes = ["https://www.googleapis.com/auth/cloud-platform"]
    path = _cloud_sdk.get_application_default_credentials_path()
    explicit = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS", "")
    # default() runs gcloud only for the file at this path, matched as an unnormalized string.
    # Like default(), use os.path.isfile: Path.is_file raises if the directory is unreadable.
    if explicit in ("", path) and os.path.isfile(path):
        with warnings.catch_warnings():
            # The deprecation is about untrusted files; default() also silences it for this one.
            warnings.simplefilter("ignore", DeprecationWarning)
            # Passing scopes here would add them to the token requests of user credentials.
            credentials, _ = google.auth.load_credentials_from_file(path)
        return with_scopes_if_required(credentials, scopes)
    credentials, _ = google.auth.default(scopes=scopes)
    return credentials


class VertexNanoBanana3SafetySetting(SafetySetting):
    # Keep the definition name published by the Nano Banana 3 schema.
    type: ContentSafetyCategory


class VertexImage(Model):
    output_modalities = ("image",)
    generation_api: ClassVar[str] = "generateContent"

    seed: int | None = Field(default=None, strict=True)
    safety_settings: list[VertexNanoBanana3SafetySetting] | None = None

    @model_validator(mode="after")
    def unsupported_seed(self) -> Self:
        if self.seed is not None:
            raise FieldRuleError(
                "{0} is not supported by {model} on vertex-ai. Leave {0} empty.",
                "seed",
                model=self.app_id,
            )
        return self


class VertexImageWithVideo(VertexImage):
    videos: list[LocalFile] = Field(
        default_factory=list, max_length=10, json_schema_extra={"ui": {"important": True}}
    )


class VertexNanoBanana(VertexImageWithVideo, ImageParameters):
    app_id = "gemini-nano-banana-2.1"


class VertexNanoBanana3(VertexImageWithVideo, NanoBanana3Parameters):
    app_id = "gemini-nano-banana-3"


class VertexProImage(VertexImage, ProImageParameters):
    app_id = "gemini-3-pro-image"


class VertexFlashImage(VertexImageWithVideo, FlashImageParameters):
    app_id = "gemini-3.1-flash-image"


class VertexFlashLiteImage(VertexImageWithVideo, FlashLiteImageParameters):
    app_id = "gemini-3.1-flash-lite-image"


class Vertex25FlashImage(VertexImage, Flash25ImageParameters):
    app_id = "gemini-2.5-flash-image"


class VertexFlashTTS(TTSParameters):
    app_id = "gemini-3.8-flash-tts"
    generation_api: ClassVar[str] = "generateContent"


class VertexFlashLiteTTS(VertexFlashTTS):
    app_id = "gemini-3.8-flash-lite-tts"


class VertexLyria(Model):
    output_modalities = ("audio",)
    app_id = "lyria-002"
    seed_field = "seed"
    generation_api: ClassVar[str] = "predict"

    prompt: str = Field(min_length=1, json_schema_extra={"ui": {"field": "textarea"}})
    negative_prompt: str | None = Field(
        default=None, json_schema_extra={"ui": {"field": "textarea"}}
    )
    seed: int | None = Field(default=None, strict=True)
    sample_count: int | None = Field(default=None, ge=1, le=4, strict=True)

    def accepts_automatic_seed(self) -> bool:
        return self.sample_count is None

    @model_validator(mode="after")
    def exclusive_sample_controls(self) -> Self:
        if self.seed is not None and not self.accepts_automatic_seed():
            raise FieldRuleError.conflict("seed", "sample_count")
        return self


class VertexLyria3Pro(MusicParameters):
    app_id = "lyria-3-pro-preview"
    generation_api: ClassVar[str] = "interactions_stream"


class VertexLyria3Clip(VertexLyria3Pro):
    app_id = "lyria-3-clip-preview"


class VertexAIProvider(GoogleInteractionsProvider):
    name = "vertex-ai"
    config_type = VertexAIConfig
    models = {
        model.app_id: model
        for model in (
            VertexNanoBanana,
            VertexNanoBanana3,
            VertexProImage,
            VertexFlashImage,
            VertexFlashLiteImage,
            Vertex25FlashImage,
            OmniFlash,
            VertexFlashTTS,
            VertexFlashLiteTTS,
            VertexLyria,
            VertexLyria3Pro,
            VertexLyria3Clip,
        )
    }

    def __init__(self, client: RestClient, *, config: VertexAIConfig | None = None) -> None:
        config = (config if config is not None else VertexAIConfig()).resolved()
        project, location = config.project, config.location
        if not project:
            raise ValueError("GOOGLE_CLOUD_PROJECT is required")
        super().__init__(client, config=config)
        self._location = location
        self._location_path = (
            f"v1/projects/{quote(project, safe='')}/locations/{quote(location, safe='')}"
        )
        self.interactions_path = f"{self._location_path}/interactions"
        self._credentials: Credentials | None = config.credentials
        self._auth_lock = threading.Lock()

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
    def _generate_content_body(parameters: ImageParameters | VertexFlashTTS) -> dict[str, Any]:
        if isinstance(parameters, VertexFlashTTS):
            return VertexAIProvider._generate_speech_body(parameters)
        parts = [{"text": parameters.prompt}]
        for path in (*parameters.images, *parameters.videos, *parameters.documents):
            parts.append(
                {
                    "inlineData": {
                        "mimeType": input_mime(path),
                        "data": base64.b64encode(path.read_bytes()).decode("ascii"),
                    }
                }
            )
        config: dict[str, Any] = {"responseModalities": ["IMAGE"]}
        image_config: dict[str, Any] = {
            key: value
            for key, value in (
                ("aspectRatio", parameters.aspect_ratio),
                ("imageSize", parameters.image_size),
            )
            if value is not None
        }
        if isinstance(parameters, NanoBanana3Parameters) and parameters.background is not None:
            image_config["background"] = parameters.background.upper()
        if image_config:
            config["imageConfig"] = image_config
        if parameters.thinking_level is not None:
            config["thinkingConfig"] = {"thinkingLevel": parameters.thinking_level.upper()}
        body = {
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": config,
        }
        if parameters.tools:
            body["tools"] = []
            for tool in parameters.tools:
                search = {}
                if tool.search_types is not None:
                    search["searchTypes"] = {
                        {"web_search": "webSearch", "image_search": "imageSearch"}[kind]: {}
                        for kind in tool.search_types
                    }
                body["tools"].append({"googleSearch": search})
        if parameters.system_instruction is not None:
            body["systemInstruction"] = {"parts": [{"text": parameters.system_instruction}]}
        if parameters.safety_settings is not None:
            body["safetySettings"] = [
                {
                    "category": "HARM_CATEGORY_" + setting.type.upper(),
                    "threshold": setting.threshold.upper(),
                    **({"method": setting.method.upper()} if setting.method is not None else {}),
                }
                for setting in parameters.safety_settings
            ]
        return body

    @staticmethod
    def _interpret_generate_content(payload: Any) -> Interaction:
        if not isinstance(payload, dict):
            raise ValueError("Agent Platform response must be a generateContent object")
        media = []
        has_value = False
        reason = None
        for candidate in payload.get("candidates") or []:
            finish_reason = candidate.get("finishReason")
            if reason is None and finish_reason != "STOP":
                reason = finish_reason
            for part in (candidate.get("content") or {}).get("parts") or []:
                if "inlineData" not in part:
                    has_value = has_value or bool(part)
                    continue
                inline = part["inlineData"]
                media.append(
                    Media(
                        mime_type=inline["mimeType"],
                        data=base64.b64decode(inline["data"], validate=True),
                    )
                )
        status = "completed"
        if media and reason in _FINISH_REASON_STATUSES:
            # Deliver the media and report that the generation stopped early.
            status = "incomplete"
        elif not media:
            status = _FINISH_REASON_STATUSES.get(reason, status)
            if block_reason := (payload.get("promptFeedback") or {}).get("blockReason"):
                status, reason = "rejected", block_reason
        has_value = has_value and not media and status == "completed"
        # Without an output, the candidates hold only the provider's account of why.
        has_output = bool(media) or has_value
        return Interaction(
            request_id=None,
            status=status,
            media=tuple(media),
            provider_status=reason,
            value=payload if has_value else NO_VALUE,
            metadata={
                key: value
                for key, value in payload.items()
                if key != "candidates" or not has_output
            },
        )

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
        return Interaction(
            request_id=None,
            status="completed",
            media=tuple(media),
            metadata={key: value for key, value in payload.items() if key != "predictions"},
        )

    def _music_body(self, parameters: VertexLyria3Pro) -> dict[str, Any]:
        return {**self._request_body(parameters), "stream": True, "store": False}

    @classmethod
    async def _interpret_music_stream(cls, response: httpx.Response) -> Interaction:
        contents: dict[int, dict[str, Any]] = {}
        interaction: dict[str, Any] | None = None
        async for event in json_events(response, source="Lyria 3"):
            event_type = event["event_type"]
            if event_type in {"content.start", "content.delta"}:
                index = event.get("index")
                if type(index) is not int or index < 0:
                    raise ValueError("Lyria 3 SSE content has an invalid index")
                if event_type == "content.start":
                    content = event.get("content")
                    if not isinstance(content, dict) or content.get("type") not in {
                        "text",
                        "audio",
                    }:
                        raise ValueError("Lyria 3 SSE content has an unknown type")
                    if index in contents:
                        raise ValueError("Lyria 3 SSE content index started more than once")
                    contents[index] = {**content, "chunks": []}
                    continue
                content = contents.get(index)
                delta = event.get("delta")
                if content is None or not isinstance(delta, dict):
                    raise ValueError("Lyria 3 SSE delta has no content or data object")
                if content["type"] == "text":
                    text = delta.get("text")
                    if not isinstance(text, str):
                        raise ValueError("Lyria 3 SSE text delta has no text")
                    content["chunks"].append(text.encode("utf-8"))
                else:
                    mime_type = delta.get("mime_type", content.get("mime_type"))
                    if mime_type not in {"audio/mpeg", "audio/mp3"}:
                        raise ValueError("Lyria 3 audio delta has no supported MP3 MIME type")
                    if content.get("mime_type", mime_type) != mime_type:
                        raise ValueError("Lyria 3 audio MIME type changed within one content")
                    content["mime_type"] = mime_type
                    audio = delta.get("data")
                    if not isinstance(audio, str):
                        raise ValueError("Lyria 3 audio delta has no base64 data")
                    try:
                        content["chunks"].append(base64.b64decode(audio, validate=True))
                    except (ValueError, binascii.Error):
                        raise ValueError("Lyria 3 audio delta has invalid base64 data") from None
            elif event_type == "error":
                # The event carries the error object of an HTTP failure's body.
                details = cls.parse_error(response.status_code, event, response.headers)
                raise APIError(
                    response.status_code,
                    details.code,
                    details.message,
                    request_id=details.request_id,
                    retryable=details.retryable,
                )
            elif event_type == "interaction.complete":
                interaction = event.get("interaction")
                if not isinstance(interaction, dict):
                    raise ValueError("Lyria 3 interaction.complete has no interaction object")
        if interaction is None:
            raise ValueError("Lyria 3 stream ended before interaction.complete")
        status = cls._response_status(interaction)
        if status == "in_progress":
            raise ValueError("Lyria 3 interaction did not reach completed status")
        metadata = {
            key: value
            for key, value in interaction.items()
            if key not in {"status", "steps", "outputs"} and not (key == "id" and value == "")
        }
        if status not in {"completed", "incomplete"}:
            return Interaction(
                request_id=None,
                status=status,
                provider_status=interaction["status"],
                metadata=metadata,
            )
        media = []
        has_audio = False
        for _, content in sorted(contents.items()):
            data = b"".join(content["chunks"])
            if status == "incomplete" and not data:
                continue
            if content["type"] == "audio":
                if not data:
                    raise ValueError("Lyria 3 returned empty audio content")
                has_audio = True
                mime_type = content["mime_type"]
            else:
                mime_type = "text/plain"
            media.append(Media(mime_type=mime_type, data=data))
        if status == "completed" and not has_audio:
            raise ValueError("Lyria 3 completed without audio output")
        return Interaction(
            request_id=None,
            status=status,
            media=tuple(media),
            provider_status=interaction["status"] if status == "incomplete" else None,
            metadata=metadata,
        )

    async def create(
        self, job: Job, parameters: GeminiModel | VertexFlashTTS | VertexLyria | VertexLyria3Pro
    ) -> Interaction:
        if parameters.generation_api == "generateContent":
            response = await self.client.request(
                "POST",
                f"{self._location_path}/publishers/google/models/"
                f"{quote(parameters.app_id, safe='')}:generateContent",
                json=self._generate_content_body(parameters),
                create=True,
                generation=True,
            )
            return self._interpret_generate_content(response.json())
        if parameters.generation_api == "predict":
            response = await self.client.request(
                "POST",
                f"{self._location_path}/publishers/google/models/"
                f"{quote(parameters.app_id, safe='')}:predict",
                json=self._predict_body(parameters),
                create=True,
                generation=True,
            )
            return self._interpret_predict(response.json())
        if parameters.generation_api == "interactions_stream":
            if self._location != "global":
                raise ValueError("Lyria 3 requires GOOGLE_CLOUD_LOCATION=global")
            async with self.client.stream(
                "POST",
                f"{self.interactions_path}?alt=sse",
                json=self._music_body(parameters),
                create=True,
                generation=True,
            ) as response:
                return await self._interpret_music_stream(response)
        return await super().create(job, parameters)

    @classmethod
    def credentials_configured(cls, config: VertexAIConfig | None = None) -> bool:
        try:
            resolved = cls.resolve_config(config)
        except ValueError:
            return False
        if resolved.credentials is not None:
            return True
        explicit = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS", "")
        return (bool(explicit) and Path(explicit).is_file()) or Path(
            _cloud_sdk.get_application_default_credentials_path()
        ).is_file()

    @classmethod
    def connection(cls) -> tuple[str, dict[str, str]]:
        return BaseURL.from_env("GOOGLE_VERTEX_BASE_URL", "https://aiplatform.googleapis.com"), {}

    def _authentication_headers(self, method: str, url: str) -> dict[str, str]:
        # The worker thread retains this lock even if its awaiting task is cancelled.
        with self._auth_lock:
            return self._locked_authentication_headers(method, url)

    def _locked_authentication_headers(self, method: str, url: str) -> dict[str, str]:
        headers: dict[str, str] = {}
        try:
            if self._credentials is None:
                self._credentials = _default_credentials()
            self._credentials.before_request(Request(), method, url, headers)
        except Exception:
            # Authentication errors can include the credential service's response or tokens.
            raise GevanniError("Could not obtain Agent Platform credentials") from None
        return headers

    async def headers(self, method: str, url: str) -> dict[str, str]:
        return await asyncio.to_thread(self._authentication_headers, method, url)
