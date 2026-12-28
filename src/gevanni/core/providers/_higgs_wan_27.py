"""Wan 2.7 video generation."""

from typing import ClassVar, Literal, Self

from pydantic import Field, model_validator

from gevanni.core.errors import FieldRuleError
from gevanni.core.providers._higgs_models import HiggsfieldModel, HiggsfieldURL

_PROMPT_UI = {"ui": {"important": True, "field": "textarea"}}


class _Wan27(HiggsfieldModel):
    output_modalities = ("video",)
    seed_field = "seed"

    seed: int = Field(default_factory=lambda: None, ge=1, le=2147483646)
    duration: int = Field(default=5, ge=2, le=15)
    resolution: Literal["720p", "1080p"] = "720p"
    prompt_extend: bool = False
    negative_prompt: str = Field(default="", json_schema_extra={"ui": {"field": "textarea"}})


class Wan27TextToVideo(_Wan27):
    """Generate a video from text, optionally driven by audio, with Wan 2.7."""

    app_id = "wan/v2.7/text-to-video"

    prompt: str = Field(pattern=r"\S", json_schema_extra=_PROMPT_UI)
    audio_url: HiggsfieldURL = Field(default_factory=lambda: None)
    aspect_ratio: Literal["16:9", "9:16", "1:1", "4:3", "3:4"] = "16:9"


class Wan27ImageToVideo(_Wan27):
    """Animate a first frame with optional last frame and audio using Wan 2.7."""

    app_id = "wan/v2.7/image-to-video"

    prompt: str = Field(default_factory=lambda: None, json_schema_extra=_PROMPT_UI)
    audio_url: HiggsfieldURL = Field(default_factory=lambda: None)
    image_url: HiggsfieldURL = Field(json_schema_extra={"ui": {"important": True}})
    end_image_url: HiggsfieldURL = Field(default_factory=lambda: None)


class Wan27ReferenceToVideo(_Wan27):
    """Generate a video from up to five image and video references with Wan 2.7."""

    app_id = "wan/v2.7/reference-to-video"
    _reference_fields: ClassVar = ("image_urls", "video_urls")
    _input_choices = (("at_least_one_of", _reference_fields),)

    prompt: str = Field(json_schema_extra=_PROMPT_UI)
    duration: int = Field(default=5, ge=2, le=10)
    image_urls: list[HiggsfieldURL] = Field(
        default_factory=list, json_schema_extra={"ui": {"important": True}}
    )
    video_urls: list[HiggsfieldURL] = Field(
        default_factory=list, json_schema_extra={"ui": {"important": True}}
    )
    aspect_ratio: Literal["16:9", "9:16"] = "16:9"

    @model_validator(mode="after")
    def _check_references(self) -> Self:
        total = len(self.image_urls) + len(self.video_urls)
        if total == 0:
            raise FieldRuleError.one_of(*self._reference_fields)
        if total > 5:
            raise FieldRuleError(
                "{all_fields} allow at most 5 references in total. "
                "Remove references from {any_field}.",
                "image_urls",
                "video_urls",
            )
        return self
