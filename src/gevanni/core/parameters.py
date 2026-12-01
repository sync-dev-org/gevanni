"""Provider-independent JSON input contracts for image, speech and music models."""

from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator, model_validator

from gevanni.core.inputs import LocalFile, input_mime, resolve_local
from gevanni.core.models import Model


class MediaParameters(Model):
    prompt: str = Field(min_length=1)
    images: list[LocalFile] = Field(default_factory=list)
    videos: list[LocalFile] = Field(default_factory=list)

    @field_validator("images", "videos")
    @classmethod
    def local_media(cls, paths: list[LocalFile], info: ValidationInfo) -> list[LocalFile]:
        base_dir = (info.context or {}).get("base_dir", Path.cwd())
        resolved = [resolve_local(path, base_dir) for path in paths]
        media_type = "image" if info.field_name == "images" else "video"
        for path in resolved:
            mime = input_mime(path)
            if not path.is_file():
                raise ValueError(f"Local input file does not exist: {path}")
            if mime is None or mime.split("/", 1)[0] != media_type:
                raise ValueError(f"Input file must have a known {media_type} MIME type: {path}")
        return resolved


class GoogleSearchTool(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    type: Literal["google_search"]
    search_types: list[Literal["web_search", "image_search"]] | None = None


class SafetySetting(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    type: Literal[
        "hate_speech", "dangerous_content", "harassment", "sexually_explicit", "jailbreak"
    ]
    threshold: Literal["block_low_and_above", "block_medium_and_above", "block_only_high", "off"]
    method: Literal["severity", "probability"] | None = None


class ImageParameters(MediaParameters):
    thinking_level: Literal["minimal", "medium", "high"] | None = None
    tools: list[GoogleSearchTool] = Field(default_factory=list)
    system_instruction: str | None = None
    documents: list[LocalFile] = Field(default_factory=list)
    safety_settings: list[SafetySetting] | None = None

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

    @field_validator("documents")
    @classmethod
    def local_pdfs(cls, paths: list[LocalFile], info: ValidationInfo) -> list[LocalFile]:
        base_dir = (info.context or {}).get("base_dir", Path.cwd())
        resolved = [resolve_local(path, base_dir) for path in paths]
        for path in resolved:
            if not path.is_file():
                raise ValueError(f"Local input file does not exist: {path}")
            if input_mime(path) != "application/pdf":
                raise ValueError(f"Input file must have application/pdf MIME type: {path}")
        return resolved


class ProImageParameters(ImageParameters):
    # The model card contradicts itself about video input, so do not accept it.
    videos: list[LocalFile] = Field(default_factory=list, max_length=0)
    thinking_level: Literal["high"] | None = None

    @field_validator("tools")
    @classmethod
    def web_search_only(cls, tools: list[GoogleSearchTool]) -> list[GoogleSearchTool]:
        if any("image_search" in (tool.search_types or []) for tool in tools):
            raise ValueError("Image Search is not supported for gemini-3-pro-image")
        return tools


class FlashImageParameters(ImageParameters):
    image_size: Literal["512", "1K", "2K", "4K"] | None = None
    thinking_level: Literal["minimal", "high"] | None = None


class FlashLiteImageParameters(ImageParameters):
    image_size: Literal["1K"] | None = None
    thinking_level: Literal["minimal", "high"] | None = None
    tools: list[GoogleSearchTool] = Field(default_factory=list, max_length=0)


class Flash25ImageParameters(ImageParameters):
    aspect_ratio: (
        Literal["1:1", "2:3", "3:2", "3:4", "4:3", "4:5", "5:4", "9:16", "16:9", "21:9"] | None
    ) = None
    image_size: None = None
    videos: list[LocalFile] = Field(default_factory=list, max_length=0)
    thinking_level: None = None
    tools: list[GoogleSearchTool] = Field(default_factory=list, max_length=0)


class TTSSpeaker(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(min_length=1)
    voice: str = Field(min_length=1)


class TTSTurn(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    speaker: str = Field(min_length=1)
    text: str = Field(min_length=1)
    style: str | None = Field(default=None, min_length=1)


class TTSParameters(Model):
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


class MusicParameters(Model):
    prompt: str = Field(min_length=1)
    images: list[LocalFile] = Field(default_factory=list)

    @field_validator("images")
    @classmethod
    def local_images(cls, paths: list[LocalFile], info: ValidationInfo) -> list[LocalFile]:
        return MediaParameters.local_media(paths, info)
