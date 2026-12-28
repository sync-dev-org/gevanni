"""OpenAI Responses, Images, Transcriptions and Decisions API operations."""

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Annotated, Any, Literal, Self
from urllib.parse import quote

import httpx
from pydantic import (
    Field,
    field_validator,
    model_validator,
)
from pydantic.json_schema import SkipJsonSchema

from gevanni.core.errors import FieldRuleError, HTTPErrorDetails, reject_repeats
from gevanni.core.http import BaseURL
from gevanni.core.inputs import InputFile, LocalFile, resolve_local
from gevanni.core.jobs import Job
from gevanni.core.models import Model
from gevanni.core.providers._openai import (
    GPTImage2,
    GPTImage2Edit,
    GPTImage25Flare,
    GPTImage25FlareEdit,
    GPTImage25Sunburst,
    GPTImage25SunburstEdit,
    GPTImage26Flare,
    GPTImage26FlareEdit,
    GPTImage26Sunburst,
    GPTImage26SunburstEdit,
    GPTImageEditModel,
    GPTImageModel,
    RequestFields,
    _important_without_default,
    completed_interaction,
    create_image,
    send_request,
)
from gevanni.core.providers.base import NO_VALUE, Interaction, Provider
from gevanni.core.results import InteractionReference


@dataclass(frozen=True)
class OpenAIConfig:
    api_key: str | None = field(default=None, repr=False)
    base_url: str | None = None

    def resolved(self) -> "OpenAIConfig":
        key = self.api_key if self.api_key is not None else os.environ.get("OPENAI_API_KEY", "")
        if not key.strip():
            raise ValueError("OPENAI_API_KEY is required")
        url = BaseURL.from_env(
            "OPENAI_BASE_URL", "https://api.openai.com/v1", override=self.base_url
        )
        return OpenAIConfig(key, url)


class ResponsesModel(Model):
    output_modalities = ("text",)
    input: str = Field(json_schema_extra={"ui": {"field": "textarea"}})

    def _request(self) -> tuple[str, dict[str, Any]]:
        """Select an endpoint and body from one validated model instance.

        A model shared by multiple APIs can extend its single parameter schema
        and select its route here without registering the model ID twice.
        """
        return "responses", {"model": self.app_id, "input": self.input, "background": True}


class GPT63Astra(ResponsesModel):
    app_id = "gpt-6.3-astra"


class GPT62Astra(ResponsesModel):
    app_id = "gpt-6.2-astra"


class GPT62Sol(ResponsesModel):
    app_id = "gpt-6.2-sol"


class GPT61Terra(ResponsesModel):
    app_id = "gpt-6.1-terra"


class PredicateQuestion(RequestFields):
    type: Literal["predicate"]
    instructions: str = Field(json_schema_extra={"ui": {"field": "textarea"}})
    name: str | None = None


class DecisionChoice(RequestFields):
    value: str | Annotated[bool, Field(strict=True)]
    description: str | None = None


class ChoiceQuestion(PredicateQuestion):
    type: Literal["choice"]
    choices: list[DecisionChoice] = Field(min_length=2, max_length=255)


class ScoreLevel(RequestFields):
    label: str
    description: str | None = None


class ScoreQuestion(PredicateQuestion):
    type: Literal["score"]
    levels: list[ScoreLevel] = Field(min_length=2, max_length=10)


DecisionQuestion = Annotated[
    PredicateQuestion | ChoiceQuestion | ScoreQuestion, Field(discriminator="type")
]


class GPT6Luna(ResponsesModel):
    output_modalities = ("text", "data")
    app_id = "gpt-6-luna"

    questions: (
        Annotated[list[DecisionQuestion], Field(min_length=1, max_length=400)]
        | SkipJsonSchema[None]
    ) = Field(
        default=None,
        json_schema_extra=_important_without_default,
    )

    @model_validator(mode="after")
    def require_questions_when_supplied(self) -> Self:
        if "questions" in self.model_fields_set and self.questions is None:
            raise FieldRuleError(
                "{0} is null, but it must hold at least one question when it is given. "
                "Write questions in {0}, or leave {0} out of the job.",
                "questions",
            )
        for number, question in enumerate(self.questions or []):
            if isinstance(question, ChoiceQuestion):
                values = [choice.value for choice in question.choices]
                reject_repeats(("questions", number, "choices"), values, "value")
        return self

    def _request(self) -> tuple[str, dict[str, Any]]:
        if self.questions is None:
            return super()._request()
        return "decisions", {"model": self.app_id, **self.model_dump(exclude_none=True)}


class GPT6Astra(ResponsesModel):
    app_id = "gpt-6-astra"


class GPT6Sol(ResponsesModel):
    app_id = "gpt-6-sol"


class GPT61Sol(ResponsesModel):
    app_id = "gpt-6.1-sol"


class GPT6Cyber(ResponsesModel):
    app_id = "gpt-6-cyber"


class GPTImage25SunburstSnapshot(GPTImageModel):
    app_id = "gpt-image-2.5-sunburst-2026-09-08"


class GPTImage25FlareSnapshot(GPTImageModel):
    app_id = "gpt-image-2.5-flare-2026-09-08"


class GPTImage2Snapshot(GPTImageModel):
    app_id = "gpt-image-2-2026-04-21"


class GPTImage25SunburstSnapshotEdit(GPTImageEditModel):
    app_id = GPTImage25SunburstSnapshot.app_id + "/edit"


class GPTImage25FlareSnapshotEdit(GPTImageEditModel):
    app_id = GPTImage25FlareSnapshot.app_id + "/edit"


class GPTImage2SnapshotEdit(GPTImageEditModel):
    app_id = GPTImage2Snapshot.app_id + "/edit"


_TRANSCRIPTION_EXTENSIONS = {
    ".flac",
    ".mp3",
    ".mp4",
    ".mpeg",
    ".mpga",
    ".m4a",
    ".ogg",
    ".wav",
    ".webm",
}
_TRANSCRIPTION_MIME_TYPES = {
    "audio/flac",
    "audio/mp3",
    "audio/mp4",
    "audio/mpeg",
    "audio/ogg",
    "audio/vnd.wave",
    "audio/wav",
    "audio/webm",
    "audio/x-flac",
    "audio/x-m4a",
    "audio/x-wav",
    "video/mp4",
    "video/mpeg",
    "video/webm",
    # An input whose format was not identified, such as an uploaded .mpga file.
    "application/octet-stream",
}


class GPTTranscribe(Model):
    output_modalities = ("text",)
    app_id = "gpt-transcribe"

    file: LocalFile = Field(json_schema_extra={"ui": {"media": ["audio", "video"]}})
    response_format: Literal["json"] = "json"

    local_audio = field_validator("file", mode="wrap")(resolve_local)

    @model_validator(mode="after")
    def supported_audio(self) -> Self:
        supported = self.file.suffix.lower() in _TRANSCRIPTION_EXTENSIONS
        if isinstance(self.file, InputFile):
            mime_type = self.file.mime_type.partition(";")[0].lower()
            supported = supported and mime_type in _TRANSCRIPTION_MIME_TYPES
        if not supported:
            raise FieldRuleError(
                "{0} is not a supported audio file. Use a file ending in {extensions} in {0}.",
                "file",
                extensions=", ".join(sorted(_TRANSCRIPTION_EXTENSIONS)),
            )
        return self

    def _request(self) -> tuple[str, dict[str, Any]]:
        return "audio/transcriptions", {
            "model": self.app_id,
            **self.model_dump(exclude={"file"}, exclude_unset=True),
        }


def _has_response_output(output: Any) -> bool:
    if not isinstance(output, list):
        return False
    for item in output:
        match item:
            case {"type": "message", "content": list(parts)}:
                for part in parts:
                    match part:
                        case {"type": "output_text", "text": str(text)} | {
                            "type": "refusal",
                            "refusal": str(text),
                        } if text:
                            return True
            case {"type": str(kind)} if kind not in {"message", "reasoning"}:
                return True
    return False


class OpenAIProvider(Provider):
    name = "openai"
    config_type = OpenAIConfig
    accepts_request_id = True
    models = {
        model.app_id: model
        for model in (
            GPT63Astra,
            GPT62Astra,
            GPT62Sol,
            GPT61Terra,
            GPT6Luna,
            GPT6Astra,
            GPT6Sol,
            GPT61Sol,
            GPT6Cyber,
            GPTImage26Sunburst,
            GPTImage26Flare,
            GPTImage25Sunburst,
            GPTImage25Flare,
            GPTImage25SunburstSnapshot,
            GPTImage25FlareSnapshot,
            GPTImage2,
            GPTImage2Snapshot,
            GPTTranscribe,
            GPTImage26SunburstEdit,
            GPTImage26FlareEdit,
            GPTImage25SunburstEdit,
            GPTImage25FlareEdit,
            GPTImage25SunburstSnapshotEdit,
            GPTImage25FlareSnapshotEdit,
            GPTImage2Edit,
            GPTImage2SnapshotEdit,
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
        # Moderation also blocks finished images. Only the input stage precedes generation.
        moderation = detail.get("moderation_details")
        stage = moderation.get("moderation_stage") if isinstance(moderation, dict) else None
        may_follow_generation = code == "moderation_blocked" and stage != "input"
        headers = {key.lower(): value for key, value in headers.items()}
        return HTTPErrorDetails(
            code=code,
            message=message,
            request_id=headers.get("x-request-id"),
            retryable=status_code in {429, 500, 502, 503, 504} and not limited,
            refused_before_acceptance=False if may_follow_generation else None,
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
        value = payload
        if status == "incomplete" and not _has_response_output(payload.get("output")):
            value = NO_VALUE
        return Interaction(
            request_id,
            status,
            reference=InteractionReference(request_id, model=payload.get("model") or model),
            provider_status=raw_status,
            metadata=metadata,
            value=value,
        )

    async def create(
        self, job: Job, parameters: ResponsesModel | GPTImageModel | GPTTranscribe
    ) -> Interaction:
        if isinstance(parameters, GPTImageModel):
            return await create_image(self.client, parameters, job.app_id)
        path, body = parameters._request()
        files = [("file", parameters.file)] if isinstance(parameters, GPTTranscribe) else []
        response = await send_request(self.client, path, body, files)
        if path == "responses":
            return self._interpret(response, model=job.app_id)
        return completed_interaction(response, parameters, job.app_id)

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
