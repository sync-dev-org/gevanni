"""MiniMax H3 video generation."""

from typing import ClassVar, Literal, Self

from pydantic import Field, model_validator

from gevanni.core.errors import FieldRuleError
from gevanni.core.providers._higgs_models import HiggsfieldModel, HiggsfieldURL


class _MiniMaxH3(HiggsfieldModel):
    output_modalities = ("video",)
    prompt: str = Field(
        min_length=1,
        pattern=r"\S",
        description="Describe the video. MiniMax uses the first 7,000 characters.",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    duration: int = Field(default=5, ge=5, le=15)
    resolution: Literal["2K"] = "2K"
    aspect_ratio: Literal["auto", "adaptive", "21:9", "16:9", "4:3", "1:1", "3:4", "9:16"] = "auto"
    aigc_watermark: bool = False


class MiniMaxH3TextToVideo(_MiniMaxH3):
    """Generate a 2K video from text with MiniMax H3."""

    app_id = "minimax/h3/text-to-video"


class MiniMaxH3ImageToVideo(_MiniMaxH3):
    """Animate a first frame with MiniMax H3."""

    app_id = "minimax/h3/image-to-video"

    image_url: HiggsfieldURL = Field(json_schema_extra={"ui": {"important": True}})
    end_image_url: HiggsfieldURL = Field(default_factory=lambda: None)


class MiniMaxH3ReferenceToVideo(_MiniMaxH3):
    """Generate a 2K video from image or video references with MiniMax H3."""

    app_id = "minimax/h3/reference-to-video"
    _reference_fields: ClassVar = ("image_urls", "video_urls")
    _input_choices = (("at_least_one_of", _reference_fields),)

    audio_urls: list[HiggsfieldURL] = Field(default_factory=list, min_length=0, max_length=3)
    image_urls: list[HiggsfieldURL] = Field(
        default_factory=list,
        min_length=1,
        max_length=9,
        json_schema_extra={"ui": {"important": True}},
    )
    video_urls: list[HiggsfieldURL] = Field(
        default_factory=list,
        min_length=1,
        max_length=3,
        json_schema_extra={"ui": {"important": True}},
    )

    @model_validator(mode="after")
    def _require_visual_reference(self) -> Self:
        if not (self.image_urls or self.video_urls):
            if self.audio_urls:
                raise FieldRuleError(
                    "{0} requires {1} or {2}. Write a value in {1} or {2}.",
                    "audio_urls",
                    "image_urls",
                    "video_urls",
                )
            raise FieldRuleError.one_of(*self._reference_fields)
        return self
