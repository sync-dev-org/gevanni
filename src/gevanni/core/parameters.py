"""Provider-independent JSON input contracts for image, speech and music models."""

from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator, model_validator

from gevanni.core.errors import FieldRuleError, reject_repeats
from gevanni.core.inputs import LocalFile, input_mime, resolve_local
from gevanni.core.models import Model

ImageAspectRatio = Literal[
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
ImageSize = Literal["1K", "2K", "4K"]
NanoBanana3ImageSize = Literal["1K", "2K", "4K", "8K"]
FlashLiteImageSize = Literal["1K"]


_MEDIA_KINDS = {
    "images": "{0} is not an image file. Use an image file, such as .png or .jpg, in {0}.",
    "videos": "{0} is not a video file. Use a video file, such as .mp4 or .mov, in {0}.",
    "documents": "{0} is not a PDF file. Use a .pdf file in {0}.",
}


def _existing_files(paths: list[LocalFile], info: ValidationInfo) -> list[LocalFile]:
    base_dir = (info.context or {}).get("base_dir", Path.cwd())
    resolved = [resolve_local(path, base_dir) for path in paths]
    for path in resolved:
        if not path.is_file():
            raise ValueError(f"Local input file does not exist: {path}")
    return resolved


def _check_media_kinds(model: BaseModel, *fields: str) -> None:
    """Each local input of an image, video or document field is a file of that kind."""
    for field in fields:
        for index, path in enumerate(getattr(model, field)):
            mime = input_mime(path) or ""
            matches = (
                mime == "application/pdf"
                if field == "documents"
                else mime.split("/", 1)[0] == field.removesuffix("s")
            )
            if not matches:
                raise FieldRuleError(_MEDIA_KINDS[field], (field, index))


class MediaParameters(Model):
    prompt: str = Field(min_length=1, json_schema_extra={"ui": {"field": "textarea"}})
    images: list[LocalFile] = Field(
        default_factory=list, json_schema_extra={"ui": {"important": True}}
    )
    videos: list[LocalFile] = Field(
        default_factory=list, json_schema_extra={"ui": {"important": True}}
    )

    @field_validator("images", "videos")
    @classmethod
    def local_media(cls, paths: list[LocalFile], info: ValidationInfo) -> list[LocalFile]:
        return _existing_files(paths, info)

    @model_validator(mode="after")
    def media_kinds(self) -> Self:
        _check_media_kinds(self, "images", "videos")
        return self


class GoogleSearchTool(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    type: Literal["google_search"]
    search_types: list[Literal["web_search", "image_search"]] | None = None


ContentSafetyCategory = Literal[
    "hate_speech", "dangerous_content", "harassment", "sexually_explicit"
]


class SafetySetting(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    type: Literal[ContentSafetyCategory, "jailbreak"]
    threshold: Literal["block_low_and_above", "block_medium_and_above", "block_only_high", "off"]
    method: Literal["severity", "probability"] | None = None


class ProGoogleSearchTool(GoogleSearchTool):
    search_types: list[Literal["web_search"]] | None = None


class ImageParameters(MediaParameters):
    thinking_level: Literal["minimal", "medium", "high"] | None = None
    tools: list[GoogleSearchTool] = Field(default_factory=list)
    system_instruction: str | None = Field(
        default=None, json_schema_extra={"ui": {"field": "textarea"}}
    )
    documents: list[LocalFile] = Field(default_factory=list)
    safety_settings: list[SafetySetting] | None = None

    aspect_ratio: ImageAspectRatio | None = Field(
        default=None, json_schema_extra={"ui": {"important": True}}
    )
    image_size: ImageSize | None = Field(
        default=None, json_schema_extra={"ui": {"important": True}}
    )

    @field_validator("documents")
    @classmethod
    def local_pdfs(cls, paths: list[LocalFile], info: ValidationInfo) -> list[LocalFile]:
        return _existing_files(paths, info)

    @model_validator(mode="after")
    def document_kinds(self) -> Self:
        _check_media_kinds(self, "documents")
        return self


class NanoBanana3Parameters(ImageParameters):
    image_size: NanoBanana3ImageSize | None = Field(
        default=None, json_schema_extra={"ui": {"important": True}}
    )
    background: Literal["auto", "transparent", "opaque"] | None = Field(
        default=None, description="Set to transparent for a PNG with an alpha channel."
    )


class ProImageParameters(ImageParameters):
    # The model card contradicts itself about video input, so do not accept it.
    videos: list[LocalFile] = Field(default_factory=list, max_length=0)
    thinking_level: Literal["high"] | None = None
    tools: list[ProGoogleSearchTool] = Field(default_factory=list)


class FlashImageParameters(ImageParameters):
    image_size: Literal["512", "1K", "2K", "4K"] | None = Field(
        default=None, json_schema_extra={"ui": {"important": True}}
    )
    thinking_level: Literal["minimal", "high"] | None = None


class FlashLiteImageParameters(ImageParameters):
    image_size: FlashLiteImageSize | None = None
    thinking_level: Literal["minimal", "high"] | None = None
    tools: list[GoogleSearchTool] = Field(default_factory=list, max_length=0)


class Flash25ImageParameters(ImageParameters):
    aspect_ratio: (
        Literal["1:1", "2:3", "3:2", "3:4", "4:3", "4:5", "5:4", "9:16", "16:9", "21:9"] | None
    ) = Field(default=None, json_schema_extra={"ui": {"important": True}})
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
    text: str = Field(min_length=1, json_schema_extra={"ui": {"field": "textarea"}})
    style: str | None = Field(
        default=None, min_length=1, json_schema_extra={"ui": {"field": "textarea"}}
    )


class TTSParameters(Model):
    prompt: str | None = Field(
        default=None,
        min_length=1,
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    voice: str | None = Field(
        default=None, min_length=1, json_schema_extra={"ui": {"important": True}}
    )
    style: str | None = Field(
        default=None, min_length=1, json_schema_extra={"ui": {"field": "textarea"}}
    )
    speakers: list[TTSSpeaker] | None = Field(default=None, min_length=2, max_length=2)
    turns: list[TTSTurn] | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def speech_mode(self) -> Self:
        dialogue = [name for name in ("speakers", "turns") if getattr(self, name) is not None]
        if self.prompt is not None:
            if len(dialogue) == 2:
                raise FieldRuleError(
                    "{0} cannot be combined with {1} and {2}. "
                    "Leave {0} empty, or leave {1} and {2} empty.",
                    "prompt",
                    *dialogue,
                )
            if dialogue:
                raise FieldRuleError.conflict("prompt", dialogue[0])
            return self
        if not dialogue:
            raise FieldRuleError(
                "{0} is required when {1} and {2} are empty. "
                "Write a value in {0}, or give both {1} and {2}.",
                "prompt",
                "speakers",
                "turns",
            )
        if len(dialogue) == 1:
            raise FieldRuleError.together("speakers", "turns")
        if self.voice is not None:
            raise FieldRuleError(
                "{0} cannot be combined with {1}. "
                "Leave {0} empty, and set each speaker's voice in {1}.",
                "voice",
                "speakers",
            )
        if self.style is not None:
            raise FieldRuleError(
                "{0} cannot be combined with {1}. "
                "Leave {0} empty, and set each turn's style in {1}.",
                "style",
                "turns",
            )
        reject_repeats("speakers", [speaker.name for speaker in self.speakers], "name")
        names = {speaker.name for speaker in self.speakers}
        for index, turn in enumerate(self.turns):
            if turn.speaker not in names:
                raise FieldRuleError(
                    '{0} is "{name}", but no entry of {1} has that name. '
                    "Use a name from {1} in {0}, or add that speaker to {1}.",
                    ("turns", index, "speaker"),
                    "speakers",
                    name=turn.speaker,
                )
        return self


class MusicParameters(Model):
    prompt: str = Field(min_length=1, json_schema_extra={"ui": {"field": "textarea"}})
    images: list[LocalFile] = Field(
        default_factory=list, json_schema_extra={"ui": {"important": True}}
    )

    @field_validator("images")
    @classmethod
    def local_images(cls, paths: list[LocalFile], info: ValidationInfo) -> list[LocalFile]:
        return _existing_files(paths, info)

    @model_validator(mode="after")
    def image_kinds(self) -> Self:
        _check_media_kinds(self, "images")
        return self
