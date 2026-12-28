"""Higgsfield model definitions for Seedance 2.0."""

from typing import ClassVar, Literal, Self

from pydantic import Field, model_validator

from gevanni.core.errors import FieldRuleError
from gevanni.core.providers._higgs_models import HiggsfieldModel, HiggsfieldURL


class _Seedance2Parameters(HiggsfieldModel):
    output_modalities = ("video",)
    duration: int = Field(default=5, ge=4, le=15, json_schema_extra={"ui": {"important": True}})
    resolution: Literal["480p", "720p", "1080p", "4k"] = "720p"
    generate_audio: bool = True


class Seedance2ImageToVideo(_Seedance2Parameters):
    """Seedance 2.0 — Image to video."""

    app_id = "bytedance/seedance-2.0/image-to-video"

    prompt: str = Field(
        default_factory=lambda: None,
        min_length=1,
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    image_url: HiggsfieldURL = Field(json_schema_extra={"ui": {"important": True}})
    end_image_url: HiggsfieldURL = Field(
        default_factory=lambda: None, description="Public URL or local file for the closing frame."
    )


class Seedance2ReferenceToVideo(_Seedance2Parameters):
    """Seedance 2.0 — Reference to video."""

    app_id = "bytedance/seedance-2.0/reference-to-video"
    _reference_fields: ClassVar = ("image_urls", "video_urls")
    _input_choices = (("at_least_one_of", _reference_fields),)

    prompt: str = Field(
        default_factory=lambda: None,
        min_length=1,
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    audio_urls: list[HiggsfieldURL] = Field(
        default_factory=lambda: None,
        min_length=1,
        max_length=3,
        json_schema_extra={"ui": {"important": True}},
    )
    image_urls: list[HiggsfieldURL] = Field(
        default_factory=lambda: None,
        min_length=1,
        max_length=9,
        json_schema_extra={"ui": {"important": True}},
    )
    video_urls: list[HiggsfieldURL] = Field(
        default_factory=lambda: None,
        min_length=1,
        max_length=3,
        json_schema_extra={"ui": {"important": True}},
    )
    aspect_ratio: Literal["16:9", "4:3", "1:1", "3:4", "9:16", "21:9"] = "16:9"

    @model_validator(mode="after")
    def validate_references(self) -> Self:
        if not (self.image_urls or self.video_urls):
            raise FieldRuleError.one_of(*self._reference_fields)
        return self


class Seedance2TextToVideo(_Seedance2Parameters):
    """Seedance 2.0 — Text to video."""

    app_id = "bytedance/seedance-2.0/text-to-video"

    prompt: str = Field(
        min_length=1,
        pattern="\\S",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    aspect_ratio: Literal["16:9", "4:3", "1:1", "3:4", "9:16", "21:9"] = "16:9"
