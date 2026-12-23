"""Hailuo 2.3 Standard video generation."""

from typing import Literal

from pydantic import Field

from gevanni.core.providers._higgs_models import (
    HiggsfieldIntegerEnum,
    HiggsfieldModel,
    HiggsfieldURL,
)


class _Hailuo23Standard(HiggsfieldModel):
    output_modalities = ("video",)
    prompt: str = Field(json_schema_extra={"ui": {"important": True, "field": "textarea"}})
    duration: HiggsfieldIntegerEnum[Literal[6, 10]] = Field(
        default=6, description="Requested output duration in seconds."
    )
    prompt_optimizer: bool = True


class Hailuo23StandardTextToVideo(_Hailuo23Standard):
    """Generate a 768p video from text with Hailuo 2.3 Standard."""

    app_id = "minimax/hailuo-2.3/standard/text-to-video"


class Hailuo23StandardImageToVideo(_Hailuo23Standard):
    """Generate a 768p video from a first frame with Hailuo 2.3 Standard."""

    app_id = "minimax/hailuo-2.3/standard/image-to-video"

    image_url: HiggsfieldURL = Field(json_schema_extra={"ui": {"important": True}})
