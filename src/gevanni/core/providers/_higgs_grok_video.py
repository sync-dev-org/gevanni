"""Grok Imagine Video 1.5 generation."""

from typing import Literal, Self

from pydantic import Field, model_validator

from gevanni.core.errors import FieldRuleError
from gevanni.core.providers._higgs_models import HiggsfieldModel, HiggsfieldURL


class GrokVideo15(HiggsfieldModel):
    """Generate a video from text, a first frame, or reference media."""

    output_modalities = ("video",)
    app_id = "xai/grok-imagine-video/v1.5/reference-to-video"

    prompt: str = Field(json_schema_extra={"ui": {"important": True, "field": "textarea"}})
    duration: int = Field(default=5, ge=1, le=15)
    audio_url: HiggsfieldURL = Field(default_factory=lambda: None)
    image_url: HiggsfieldURL = Field(
        default_factory=lambda: None, json_schema_extra={"ui": {"important": True}}
    )
    image_urls: list[HiggsfieldURL] = Field(
        default_factory=list,
        min_length=0,
        max_length=7,
        json_schema_extra={"ui": {"important": True}},
    )
    resolution: Literal["480p", "720p", "1080p"] = "480p"
    aspect_ratio: Literal["auto", "1:1", "16:9", "9:16", "4:3", "3:4", "3:2", "2:3"] = "auto"

    @model_validator(mode="after")
    def _check_reference_mode(self) -> Self:
        references = [
            field
            for field, value in (("image_urls", self.image_urls), ("audio_url", self.audio_url))
            if value
        ]
        if self.image_url and references:
            raise FieldRuleError(
                "{0} cannot be combined with {references}. Leave {0} empty or remove {references}.",
                "image_url",
                *references,
                references=" and ".join(references),
            )
        if references and self.resolution == "1080p":
            raise FieldRuleError(
                "Reference media require 480p or 720p. Set {0} to 480p or 720p, "
                "or remove {references}.",
                "resolution",
                *references,
                references=" and ".join(references),
            )
        return self
