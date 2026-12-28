"""Higgsfield model definitions for Seedance 2.5."""

from typing import ClassVar, Literal, Self

from pydantic import Field, model_validator

from gevanni.core.errors import FieldRuleError
from gevanni.core.providers._higgs_models import HiggsfieldModel, HiggsfieldURL


class _Seedance25Parameters(HiggsfieldModel):
    output_modalities = ("video",)
    bitrate_mode: Literal["standard", "high"] = "high"
    generate_audio: bool = True
    resolution: Literal["480p", "720p", "1080p", "4k"] = "720p"
    draft: bool = Field(default=False, description="Produce a 480p draft for later finalization.")


class _Seedance25VideoInput(_Seedance25Parameters):
    prompt: str = Field(
        min_length=1, json_schema_extra={"ui": {"important": True, "field": "textarea"}}
    )
    video_url: HiggsfieldURL = Field(json_schema_extra={"ui": {"important": True}})
    audio_urls: list[HiggsfieldURL] = Field(
        default_factory=lambda: None,
        min_length=1,
        max_length=10,
        json_schema_extra={"ui": {"important": True}},
    )
    image_urls: list[HiggsfieldURL] = Field(
        default_factory=lambda: None,
        min_length=1,
        max_length=30,
        json_schema_extra={"ui": {"important": True}},
    )
    video_urls: list[HiggsfieldURL] = Field(
        default_factory=lambda: None,
        min_length=1,
        max_length=9,
        json_schema_extra={"ui": {"important": True}},
    )


class Seedance25ImageToVideo(_Seedance25Parameters):
    """Seedance 2.5 — Image to video."""

    app_id = "bytedance/seedance-2.5/image-to-video"

    prompt: str = Field(
        default_factory=lambda: None,
        min_length=1,
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    duration: int = Field(default=5, ge=4, le=30, json_schema_extra={"ui": {"important": True}})
    image_url: HiggsfieldURL = Field(json_schema_extra={"ui": {"important": True}})
    end_image_url: HiggsfieldURL = Field(
        default_factory=lambda: None, description="Public URL or local file for the closing frame."
    )


class Seedance25ReferenceToVideo(_Seedance25Parameters):
    """Seedance 2.5 — Reference to video."""

    app_id = "bytedance/seedance-2.5/reference-to-video"
    _reference_fields: ClassVar = ("image_urls", "video_urls", "audio_urls")
    _input_choices = (("at_least_one_of", _reference_fields),)

    prompt: str = Field(
        default_factory=lambda: None,
        min_length=1,
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    duration: int = Field(default=5, ge=4, le=30, json_schema_extra={"ui": {"important": True}})
    audio_urls: list[HiggsfieldURL] = Field(
        default_factory=lambda: None,
        min_length=1,
        max_length=10,
        json_schema_extra={"ui": {"important": True}},
    )
    image_urls: list[HiggsfieldURL] = Field(
        default_factory=lambda: None,
        min_length=1,
        max_length=30,
        json_schema_extra={"ui": {"important": True}},
    )
    video_urls: list[HiggsfieldURL] = Field(
        default_factory=lambda: None,
        min_length=1,
        max_length=10,
        json_schema_extra={"ui": {"important": True}},
    )
    aspect_ratio: Literal["16:9", "4:3", "1:1", "3:4", "9:16", "21:9"] = "16:9"

    @model_validator(mode="after")
    def validate_references(self) -> Self:
        if not (self.image_urls or self.video_urls or self.audio_urls):
            raise FieldRuleError.one_of(*self._reference_fields)
        return self


class Seedance25TextToVideo(_Seedance25Parameters):
    """Seedance 2.5 — Text to video."""

    app_id = "bytedance/seedance-2.5/text-to-video"

    prompt: str = Field(
        min_length=1,
        pattern="\\S",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    duration: int = Field(default=5, ge=4, le=30, json_schema_extra={"ui": {"important": True}})
    aspect_ratio: Literal["16:9", "4:3", "1:1", "3:4", "9:16", "21:9"] = "16:9"
    output_format: Literal["mp4", "mov"] = "mp4"


class Seedance25VideoEdit(_Seedance25VideoInput):
    """Seedance 2.5 — Video edit."""

    app_id = "bytedance/seedance-2.5/video-edit"


class Seedance25VideoExtend(_Seedance25VideoInput):
    """Seedance 2.5 — Video extend."""

    app_id = "bytedance/seedance-2.5/video-extend"

    duration: int = Field(default=5, ge=4, le=30, json_schema_extra={"ui": {"important": True}})
