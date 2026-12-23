"""PixVerse V6 video generation."""

from typing import Annotated, Literal

from pydantic import Field

from gevanni.core.providers._higgs_models import (
    HiggsfieldModel,
    HiggsfieldNumber,
    HiggsfieldURL,
)


class _PixVerseV6(HiggsfieldModel):
    output_modalities = ("video",)
    seed_field = "seed"

    seed: int = Field(default_factory=lambda: None, ge=0, le=2147483647)
    prompt: str = Field(
        min_length=1,
        max_length=5000,
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    duration: Annotated[int | float, HiggsfieldNumber(ge=1, le=15)] = 5
    resolution: Literal["360p", "540p", "720p", "1080p"] = "720p"
    generate_audio: bool = True
    negative_prompt: str = Field(
        default_factory=lambda: None,
        min_length=1,
        max_length=2048,
        json_schema_extra={"ui": {"field": "textarea"}},
    )


class PixVerseV6TextToVideo(_PixVerseV6):
    """Generate a video from text with PixVerse V6."""

    app_id = "pixverse/v6/text-to-video"

    aspect_ratio: Literal["16:9", "4:3", "1:1", "3:4", "9:16"] = "16:9"


class PixVerseV6ImageToVideo(_PixVerseV6):
    """Animate a first frame with PixVerse V6."""

    app_id = "pixverse/v6/image-to-video"

    image_url: HiggsfieldURL = Field(json_schema_extra={"ui": {"important": True}})
    end_image_url: HiggsfieldURL = Field(default_factory=lambda: None)
