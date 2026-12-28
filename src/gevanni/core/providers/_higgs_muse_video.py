"""Higgsfield model definitions for Muse Video 2.0."""

from typing import ClassVar, Literal, Self

from pydantic import Field, model_validator

from gevanni.core.errors import FieldRuleError
from gevanni.core.providers._higgs_models import HiggsfieldModel, HiggsfieldURL

_AspectRatio = Literal["16:9", "9:16", "4:3", "3:4", "1:1", "21:9"]


class _MuseVideo2(HiggsfieldModel):
    output_modalities = ("video",)

    prompt: str = Field(
        min_length=1,
        max_length=32_000,
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    duration: int = Field(default=10, ge=4, le=30, json_schema_extra={"ui": {"important": True}})
    resolution: Literal["720p"] = "720p"
    aspect_ratio: _AspectRatio = "16:9"


class MuseVideo2TextToVideo(_MuseVideo2):
    """Muse Video 2.0 — Text to video."""

    app_id = "meta/muse-video-2.0/text-to-video"


class MuseVideo2ReferenceToVideo(_MuseVideo2):
    """Muse Video 2.0 — Reference to video."""

    app_id = "meta/muse-video-2.0/reference-to-video"
    _reference_fields: ClassVar = ("image_urls", "video_urls", "audio_urls")
    _input_choices = (("at_least_one_of", _reference_fields),)

    image_urls: list[HiggsfieldURL] = Field(
        default_factory=lambda: None,
        max_length=20,
        description="Reference images. Write @Image1 in the prompt for the first one.",
        json_schema_extra={"ui": {"important": True}},
    )
    video_urls: list[HiggsfieldURL] = Field(
        default=[],
        max_length=5,
        description="Reference clips of at least 4 seconds each and up to 30 seconds in total. "
        "Write @Video1 in the prompt for the first one.",
        json_schema_extra={"ui": {"important": True}},
    )
    audio_urls: list[HiggsfieldURL] = Field(
        default_factory=lambda: None,
        max_length=5,
        description="Reference audio. Write @Audio1 in the prompt for the first file.",
        json_schema_extra={"ui": {"important": True}},
    )

    @model_validator(mode="after")
    def _require_reference(self) -> Self:
        if not (self.image_urls or self.video_urls or self.audio_urls):
            raise FieldRuleError.one_of(*self._reference_fields)
        return self


class MuseVideo2Edit(_MuseVideo2):
    """Muse Video 2.0 — Edit video."""

    app_id = "meta/muse-video-2.0/edit"

    video_url: HiggsfieldURL = Field(
        description="Clip to edit, from 4 to 30 seconds long.",
        json_schema_extra={"ui": {"important": True}},
    )
    image_urls: list[HiggsfieldURL] = Field(
        default_factory=lambda: None, max_length=20, description="Reference images."
    )


class MuseVideo2Extend(_MuseVideo2):
    """Muse Video 2.0 — Extend video. The result contains only the new footage."""

    app_id = "meta/muse-video-2.0/extend"

    aspect_ratio: _AspectRatio = Field(
        default="16:9", description="The source clip determines the output shape."
    )
    video_url: HiggsfieldURL = Field(
        description="Clip to continue, at least 4 seconds long. "
        "All input clips together can be up to 30 seconds.",
        json_schema_extra={"ui": {"important": True}},
    )
    image_urls: list[HiggsfieldURL] = Field(
        default_factory=lambda: None, max_length=20, description="Reference images."
    )
    video_urls: list[HiggsfieldURL] = Field(
        default_factory=lambda: None,
        max_length=5,
        description="Reference clips of at least 4 seconds each.",
    )
    audio_urls: list[HiggsfieldURL] = Field(
        default_factory=lambda: None, max_length=5, description="Reference audio."
    )
