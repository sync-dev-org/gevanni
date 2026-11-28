"""Gemini Interactions API request mapping and raw REST response interpretation."""

import base64
import mimetypes
import os
from pathlib import Path
from typing import Any, ClassVar, Literal
from urllib.parse import quote

from pydantic import Field, ValidationInfo, field_validator

from gevanni.jobs import Job
from gevanni.media import Media
from gevanni.models import Model
from gevanni.providers.base import Interaction, Provider


class GeminiModel(Model):
    output_type: ClassVar[str]
    background: ClassVar[bool] = False
    generation_api: ClassVar[str] = "interactions"

    prompt: str = Field(min_length=1)
    images: list[Path] = Field(default_factory=list)
    videos: list[Path] = Field(default_factory=list)
    seed: int | None = Field(default=None, strict=True)

    @field_validator("images", "videos")
    @classmethod
    def local_media(cls, paths: list[Path], info: ValidationInfo) -> list[Path]:
        base_dir = (info.context or {}).get("base_dir", Path.cwd())
        resolved = [(base_dir / path).resolve() for path in paths]
        media_type = "image" if info.field_name == "images" else "video"
        for path in resolved:
            mime = mimetypes.guess_type(path.name)[0]
            if not path.is_file():
                raise ValueError(f"Local input file does not exist: {path}")
            if mime is None or mime.split("/", 1)[0] != media_type:
                raise ValueError(f"Input file must have a known {media_type} MIME type: {path}")
        return resolved


class NanoBanana(GeminiModel):
    app_id = "gemini-nano-banana-2.1"
    output_type = "image"

    aspect_ratio: (
        Literal[
            "1:1",
            "2:3",
            "3:2",
            "3:4",
            "4:3",
            "4:5",
            "5:4",
            "9:16",
            "16:9",
            "21:9",
            "1:8",
            "8:1",
            "1:4",
            "4:1",
        ]
        | None
    ) = None
    image_size: Literal["1K", "2K", "4K"] | None = None


class OmniFlash(GeminiModel):
    app_id = "gemini-omni-1.2-flash"
    output_type = "video"
    background = True

    aspect_ratio: Literal["16:9", "9:16"] | None = None
    resolution: Literal["360p", "720p", "1080p", "4k"] | None = None
    duration: str | None = Field(default=None, pattern=r"^(?:[3-9]|1[0-5])s$")


class GeminiProvider(Provider):
    name = "gemini"
    models = {model.app_id: model for model in (NanoBanana, OmniFlash)}
    interactions_path = "v1beta/interactions"

    @classmethod
    def known_secrets(cls) -> set[str]:
        key = os.environ.get("GEMINI_API_KEY", "")
        return {key} if key else set()

    @classmethod
    def connection(cls) -> tuple[str, dict[str, str]]:
        from gevanni.auth import gemini_connection

        return gemini_connection()

    def _request_body(self, parameters: GeminiModel) -> dict[str, Any]:
        content = [{"type": "text", "text": parameters.prompt}]
        for kind, paths in (("image", parameters.images), ("video", parameters.videos)):
            content.extend(
                {
                    "type": kind,
                    "mime_type": mimetypes.guess_type(path.name)[0],
                    "data": base64.b64encode(path.read_bytes()).decode("ascii"),
                }
                for path in paths
            )
        fields = parameters.model_dump(exclude_none=True)
        output = {"type": parameters.output_type}
        output.update(
            {
                key: fields[key]
                for key in ("aspect_ratio", "image_size", "resolution", "duration")
                if key in fields
            }
        )
        body = {
            "model": parameters.app_id,
            "input": [{"type": "user_input", "content": content}],
            "response_format": output,
        }
        if parameters.seed is not None:
            body["generation_config"] = {"seed": parameters.seed}
        if parameters.background:
            body.update(background=True, store=True)
        return body

    @staticmethod
    def _interpret(payload: Any) -> Interaction:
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
            for step in payload.get("steps", []):
                if step.get("type") != "model_output":
                    continue
                for part in step.get("content", []):
                    if part.get("type") not in {"image", "video"}:
                        continue
                    if not isinstance(part.get("data"), str):
                        raise ValueError("Gemini returned media without inline data")
                    media.append(
                        Media(
                            mime_type=part["mime_type"],
                            data=base64.b64decode(part["data"], validate=True),
                        )
                    )
        return Interaction(request_id=request_id, status=status, media=tuple(media))

    async def create(self, job: Job, parameters: GeminiModel) -> Interaction:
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
