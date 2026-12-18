"""Shared Google Interactions models, requests and response interpretation."""

import base64
from collections.abc import Mapping
from dataclasses import replace
from typing import Annotated, Any, ClassVar, Literal
from urllib.parse import quote

import httpx
from pydantic import Field

from gevanni.core.errors import AcceptedInteractionError, HTTPErrorDetails
from gevanni.core.inputs import LocalFile, input_mime
from gevanni.core.jobs import Job
from gevanni.core.media import Media
from gevanni.core.models import Model
from gevanni.core.parameters import (
    FlashLiteImageParameters,
    ImageParameters,
    MediaParameters,
    MusicParameters,
    NanoBanana3Parameters,
    ProImageParameters,
    TTSParameters,
)
from gevanni.core.providers.base import NO_VALUE, Interaction, Provider
from gevanni.core.results import InteractionReference


class GeminiModel(MediaParameters):
    output_type: ClassVar[str]
    generation_api: ClassVar[str] = "interactions"

    seed: int | None = Field(default=None, strict=True)


GeminiReferenceImages = Annotated[
    list[LocalFile], Field(max_length=14, json_schema_extra={"ui": {"important": True}})
]


class GeminiImage(ImageParameters, GeminiModel):
    output_type = "image"


class NanoBanana(GeminiImage):
    app_id = "gemini-nano-banana-2.1"

    images: GeminiReferenceImages = Field(default_factory=list)


class NanoBanana3(NanoBanana3Parameters, GeminiImage):
    app_id = "gemini-nano-banana-3"

    images: GeminiReferenceImages = Field(default_factory=list)


class ProImage(ProImageParameters, GeminiImage):
    app_id = "gemini-3-pro-image"

    images: GeminiReferenceImages = Field(default_factory=list)


class FlashLiteImage(FlashLiteImageParameters, GeminiImage):
    app_id = "gemini-3.1-flash-lite-image"


class OmniFlash(GeminiModel):
    app_id = "gemini-omni-1.2-flash"
    output_type = "video"
    background: ClassVar[bool] = True

    aspect_ratio: Literal["16:9", "9:16"] | None = Field(
        default=None, json_schema_extra={"ui": {"important": True}}
    )
    resolution: Literal["360p", "720p", "1080p", "4k"] | None = Field(
        default=None, json_schema_extra={"ui": {"important": True}}
    )
    duration: str | None = Field(
        default=None, pattern=r"^(?:[3-9]|1[0-5])s$", json_schema_extra={"ui": {"important": True}}
    )


class GoogleInteractionsProvider(Provider):
    """Compose the shared Interactions protocol with provider-specific authentication."""

    accepts_request_id = True
    interactions_path = "v1beta/interactions"
    _video_delivery_uri = False
    status_map = {
        "in_progress": "in_progress",
        "queued": "in_progress",
        "completed": "completed",
        "failed": "failed",
        "cancelled": "cancelled",
        "canceled": "cancelled",
        "incomplete": "incomplete",
        "requires_action": "requires_action",
        "requires_continuation": "requires_continuation",
        "rejected": "rejected",
    }

    @staticmethod
    def parse_error(status_code: int, body: Any, headers: Mapping[str, str]) -> HTTPErrorDetails:
        details = body.get("error") if isinstance(body, dict) else None
        details = details if isinstance(details, dict) else {}
        code = details.get("code")
        if type(code) not in (str, int) or code == "":
            code = None
        message = details.get("message")
        message = message if isinstance(message, str) and message else None
        return HTTPErrorDetails(
            code=code,
            message=message,
            request_id=headers.get("x-goog-request-id") or headers.get("x-request-id"),
            retryable=(status_code == 429 or 500 <= status_code < 600)
            and code not in {"quota_exceeded", "unimplemented", "deadline_exceeded"},
        )

    def operation_headers(self, reference: InteractionReference) -> dict[str, str]:
        """Return headers that route retrieval and cancellation of one generation."""
        return {}

    def operation_url(self, reference: InteractionReference, operation: str) -> str:
        """Build the Interactions path on the configured host from the interaction ID.

        URLs held in a reference are never followed, so credentials stay on the configured host.
        """
        path = f"{self.interactions_path}/{quote(reference.request_id, safe='')}"
        return path + "/cancel" if operation == "cancel" else path

    @staticmethod
    def _speech_body(parameters: TTSParameters) -> dict[str, Any]:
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

    def _request_body(
        self, parameters: GeminiModel | TTSParameters | MusicParameters
    ) -> dict[str, Any]:
        if isinstance(parameters, TTSParameters):
            return self._speech_body(parameters)
        content = [{"type": "text", "text": parameters.prompt}]
        inputs = [("image", parameters.images)]
        if isinstance(parameters, MediaParameters):
            inputs.append(("video", parameters.videos))
        if isinstance(parameters, ImageParameters):
            inputs.append(("document", parameters.documents))
        for kind, paths in inputs:
            content.extend(
                {
                    "type": kind,
                    "mime_type": input_mime(path),
                    "data": base64.b64encode(path.read_bytes()).decode("ascii"),
                }
                for path in paths
            )
        body = {
            "model": parameters.app_id,
            "input": [{"type": "user_input", "content": content}],
        }
        if isinstance(parameters, MusicParameters):
            return body
        fields = parameters.model_dump(exclude_none=True)
        output = {"type": parameters.output_type}
        if parameters.output_type == "video" and self._video_delivery_uri:
            output["delivery"] = "uri"
        output.update(
            {
                key: fields[key]
                for key in (
                    "aspect_ratio",
                    "image_size",
                    "resolution",
                    "duration",
                    "background",
                )
                if key in fields
            }
        )
        body["response_format"] = output
        config = {}
        if parameters.seed is not None:
            config["seed"] = parameters.seed
        if isinstance(parameters, ImageParameters):
            if parameters.thinking_level is not None:
                config["thinking_level"] = parameters.thinking_level
            if parameters.tools:
                body["tools"] = [tool.model_dump(exclude_none=True) for tool in parameters.tools]
            if parameters.system_instruction is not None:
                body["system_instruction"] = parameters.system_instruction
            if parameters.safety_settings is not None:
                body["safety_settings"] = [
                    setting.model_dump(exclude_none=True) for setting in parameters.safety_settings
                ]
        if config:
            body["generation_config"] = config
        if isinstance(parameters, OmniFlash) and parameters.background:
            body.update(background=True, store=True)
        return body

    @classmethod
    def _interpret(
        cls, response: httpx.Response, *, model: str | None = None, creating: bool = False
    ) -> Interaction:
        payload = response.json()
        if not isinstance(payload, dict):
            raise ValueError("Gemini response must be an interaction object")
        request_id, status = payload.get("id"), payload.get("status")
        provider_status = status
        if not isinstance(request_id, str) or not request_id:
            raise ValueError("Gemini response has no interaction ID")
        try:
            status = cls.normalize_status(status)
        except ValueError:
            raise ValueError("Gemini response has an unknown interaction status") from None
        reference = cls._response_reference(response, request_id, model, payload.get("model"))
        interaction = Interaction(
            request_id=request_id,
            status=status,
            reference=reference,
            provider_status=provider_status,
            metadata={
                key: value
                for key, value in payload.items()
                if key
                not in {
                    "id",
                    "status",
                    "model",
                    "steps",
                    "status_url",
                    "cancel_url",
                }
            },
        )
        if status != "completed":
            return interaction
        try:
            media, value = cls._outputs(payload)
        except Exception as error:
            if not creating:
                raise
            raise AcceptedInteractionError(
                request_id,
                status,
                error,
                reference=reference,
                provider_status=provider_status,
                metadata=interaction.metadata,
            ) from None
        return replace(interaction, media=media, value=value)

    @classmethod
    def _response_reference(cls, response, request_id, model, reported_model):
        return InteractionReference(request_id, model=reported_model or model)

    @classmethod
    def _outputs(cls, payload):
        response_model = cls.models.get(payload.get("model"))
        music = response_model is not None and issubclass(response_model, MusicParameters)
        media = []
        has_audio = False
        output_steps = [
            step for step in payload.get("steps", []) if step.get("type") == "model_output"
        ]
        for step in output_steps:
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
                uri = part.get("uri")
                if kind == "video" and cls._video_delivery_uri and isinstance(uri, str) and uri:
                    media.append(Media(part["mime_type"], url=uri, _authenticated_download=True))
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
            if any(item.mime_type != "text/plain" for item in media):
                raise ValueError("Gemini music completed without audio output")
            media.clear()
        if not media and any(
            part.keys() - {"type"} for step in output_steps for part in step.get("content", [])
        ):
            return (), {"steps": output_steps}
        return tuple(media), NO_VALUE

    async def create(self, job: Job, parameters: Model) -> Interaction:
        response = await self.client.request(
            "POST",
            self.interactions_path,
            json=self._request_body(parameters),
            create=True,
            generation=True,
        )
        return self._interpret(response, model=job.app_id, creating=True)

    async def fetch(self, request_id: InteractionReference | str) -> Interaction:
        reference = self.operation_reference(request_id, "fetch")
        response = await self.client.request(
            "GET",
            self.operation_url(reference, "fetch"),
            headers=self.operation_headers(reference),
            retry=True,
        )
        return self._interpret(response, model=reference.model)

    async def cancel(self, request_id: InteractionReference | str) -> Interaction | None:
        reference = self.operation_reference(request_id, "cancel")
        response = await self.client.request(
            "POST",
            self.operation_url(reference, "cancel"),
            headers=self.operation_headers(reference),
        )
        if not response.content:
            return None
        return self._interpret(response, model=reference.model)
