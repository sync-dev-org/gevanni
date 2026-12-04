"""OpenAI Responses, Images, Transcriptions and Decisions API operations."""

import base64
import mimetypes
import os
from collections.abc import Mapping
from contextlib import ExitStack
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Any, Literal, Self
from urllib.parse import quote

import httpx
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    ValidationInfo,
    field_validator,
    model_validator,
)
from pydantic.json_schema import SkipJsonSchema

from gevanni.core.errors import HTTPErrorDetails
from gevanni.core.inputs import InputFile, LocalFile, input_mime, materialize, resolve_local
from gevanni.core.jobs import Job
from gevanni.core.media import Media
from gevanni.core.models import Model
from gevanni.core.providers.base import Interaction, Provider
from gevanni.core.results import InteractionReference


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


class RequestFields(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class PredicateQuestion(RequestFields):
    type: Literal["predicate"]
    instructions: str
    name: str | None = None


class DecisionChoice(RequestFields):
    value: str | Annotated[bool, Field(strict=True)]
    description: str | None = None


class ChoiceQuestion(PredicateQuestion):
    type: Literal["choice"]
    choices: list[DecisionChoice] = Field(min_length=2, max_length=255)

    @model_validator(mode="after")
    def unique_choices(self) -> Self:
        values = [(type(choice.value), choice.value) for choice in self.choices]
        if len(set(values)) != len(values):
            raise ValueError("Decision choice values must be unique")
        return self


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
    app_id = "gpt-6-luna"

    questions: (
        Annotated[list[DecisionQuestion], Field(min_length=1, max_length=400)]
        | SkipJsonSchema[None]
    ) = Field(
        default=None,
        json_schema_extra=lambda schema: schema.pop("default", None),
    )

    @model_validator(mode="after")
    def require_questions_when_supplied(self) -> Self:
        if "questions" in self.model_fields_set and self.questions is None:
            raise ValueError("Decisions requires a nonempty questions list")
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


def _local_file(path: LocalFile, info: ValidationInfo) -> LocalFile:
    base_dir = (info.context or {}).get("base_dir", Path.cwd())
    path = resolve_local(path, base_dir)
    if not path.is_file():
        raise ValueError(f"Local input file does not exist: {path}")
    return path


class ImageURL(RequestFields):
    image_url: HttpUrl


class GPTImageModel(Model):
    """A single schema selects generation or editing from the API's source fields.

    File inputs use multipart's image field; URL references use JSON's images
    field. Only the static PNG, JPEG and WebP output formats are enabled here.
    """

    prompt: str = Field(min_length=1, max_length=32000)
    image: LocalFile | list[LocalFile] | SkipJsonSchema[None] = Field(
        default=None, json_schema_extra=lambda schema: schema.pop("default", None)
    )
    images: Annotated[list[ImageURL], Field(min_length=1, max_length=16)] | SkipJsonSchema[None] = (
        Field(
            default=None,
            json_schema_extra=lambda schema: schema.pop("default", None),
        )
    )
    n: int = Field(default=1, ge=1, le=10, strict=True)
    output_format: Literal["png", "jpeg", "webp"] = "png"
    size: Literal["auto", "1024x1024", "1536x1024", "1024x1536"] | None = None
    quality: Literal["auto", "low", "medium", "high"] | None = None
    background: Literal["auto", "transparent", "opaque"] | None = None
    output_compression: int | None = Field(default=None, ge=0, le=100, strict=True)
    moderation: Literal["auto", "low"] | None = None

    @field_validator("image")
    @classmethod
    def local_images(
        cls, value: LocalFile | list[LocalFile] | None, info: ValidationInfo
    ) -> LocalFile | list[LocalFile] | None:
        if value is None:
            return None
        paths = value if isinstance(value, list) else [value]
        if not 1 <= len(paths) <= 16:
            raise ValueError("Image editing requires 1 to 16 local files")
        for path in paths:
            mime = input_mime(path)
            if mime not in {"image/png", "image/jpeg", "image/webp"}:
                raise ValueError("Image inputs must be PNG, JPEG or WebP files")
        resolved = [_local_file(path, info) for path in paths]
        return resolved if isinstance(value, list) else resolved[0]

    @model_validator(mode="after")
    def valid_image_request(self) -> Self:
        if self.image is not None and self.images is not None:
            raise ValueError("Use either multipart image files or JSON images references")
        for name in ("image", "images"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} must contain edit inputs when supplied")
        if self.background == "transparent" and self.output_format == "jpeg":
            raise ValueError("Transparent backgrounds require PNG or WebP output")
        if self.output_compression is not None and self.output_format not in {"jpeg", "webp"}:
            raise ValueError("Output compression requires JPEG or WebP output")
        return self

    def _request(self) -> tuple[str, dict[str, Any]]:
        body = {
            "model": self.app_id,
            **self.model_dump(mode="json", exclude_none=True, exclude={"image"}),
        }
        path = (
            "images/edits"
            if self.image is not None or self.images is not None
            else "images/generations"
        )
        return path, body


class GPTImage26Sunburst(GPTImageModel):
    app_id = "gpt-image-2.6-sunburst"


class GPTImage26Flare(GPTImageModel):
    app_id = "gpt-image-2.6-flare"


class GPTImage25Sunburst(GPTImageModel):
    app_id = "gpt-image-2.5-sunburst"


class GPTImage25Flare(GPTImageModel):
    app_id = "gpt-image-2.5-flare"


class GPTImage25SunburstSnapshot(GPTImageModel):
    app_id = "gpt-image-2.5-sunburst-2026-09-08"


class GPTImage25FlareSnapshot(GPTImageModel):
    app_id = "gpt-image-2.5-flare-2026-09-08"


class GPTImage2(GPTImageModel):
    app_id = "gpt-image-2"


class GPTImage2Snapshot(GPTImageModel):
    app_id = "gpt-image-2-2026-04-21"


class GPTTranscribe(Model):
    app_id = "gpt-transcribe"

    file: LocalFile
    response_format: Literal["json"] = "json"

    @field_validator("file")
    @classmethod
    def local_audio(cls, path: LocalFile, info: ValidationInfo) -> LocalFile:
        supported = {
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
        if (
            isinstance(path, InputFile)
            and mimetypes.guess_extension(path.mime_type) not in supported
        ):
            raise ValueError("Transcription input must be a supported local audio file")
        with materialize(path) as source:
            if source.suffix.lower() not in supported:
                raise ValueError("Transcription input must be a supported local audio file")
        return _local_file(path, info)

    def _request(self) -> tuple[str, dict[str, Any]]:
        return "audio/transcriptions", {
            "model": self.app_id,
            **self.model_dump(exclude={"file"}, exclude_unset=True),
        }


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
            GPTImage26Sunburst,
            GPTImage26Flare,
            GPTImage25Sunburst,
            GPTImage25Flare,
            GPTImage25SunburstSnapshot,
            GPTImage25FlareSnapshot,
            GPTImage2,
            GPTImage2Snapshot,
            GPTTranscribe,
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
    def credentials_configured(cls) -> bool:
        return bool(cls.known_secrets())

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

    async def create(
        self, job: Job, parameters: ResponsesModel | GPTImageModel | GPTTranscribe
    ) -> Interaction:
        path, body = parameters._request()
        files = []
        if isinstance(parameters, GPTTranscribe):
            files = [("file", parameters.file)]
        elif isinstance(parameters, GPTImageModel) and parameters.image is not None:
            images = parameters.image if isinstance(parameters.image, list) else [parameters.image]
            files = [("image[]", image) for image in images]
        if files:
            with ExitStack() as stack:
                parts = [
                    (
                        name,
                        (
                            source.name,
                            stack.enter_context(source.open("rb")),
                            input_mime(source) or "application/octet-stream",
                        ),
                    )
                    for name, source in files
                ]
                response = await self.client.request(
                    "POST",
                    path,
                    data={key: str(value) for key, value in body.items()},
                    files=parts,
                    create=True,
                )
        else:
            response = await self.client.request("POST", path, json=body, create=True)
        if path == "responses":
            return self._interpret(response, model=job.app_id)
        payload = response.json()
        metadata = {
            key: value for key, value in payload.items() if key not in {"data", "answers", "text"}
        }
        if "x-request-id" in response.headers:
            metadata["request_id"] = response.headers["x-request-id"]
        common = {
            "request_id": None,
            "status": "completed",
            "reference": InteractionReference(None, model=job.app_id),
            "metadata": metadata,
        }
        if isinstance(parameters, GPTImageModel):
            fmt = payload.get("output_format") or parameters.output_format
            mime = {"png": "image/png", "jpeg": "image/jpeg", "webp": "image/webp"}[fmt]
            media = tuple(
                Media(mime, data=base64.b64decode(item["b64_json"], validate=True))
                for item in payload.get("data", [])
            )
            return Interaction(**common, media=media)
        return Interaction(**common, value=payload)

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
