"""Wan 2.6 video generation."""

from typing import Literal

from pydantic import Field

from gevanni.core.providers._higgs_models import (
    HiggsfieldIntegerEnum,
    HiggsfieldModel,
    HiggsfieldURL,
)


class _Wan26(HiggsfieldModel):
    output_modalities = ("video",)
    prompt: str = Field(json_schema_extra={"ui": {"important": True, "field": "textarea"}})
    resolution: Literal["720p", "1080p"] = "720p"


class _Wan26WithAudio(_Wan26):
    seed_field = "seed"

    seed: int = Field(default_factory=lambda: None, ge=-1, le=10000000)
    duration: HiggsfieldIntegerEnum[Literal[5, 10, 15]] = 5
    audio_url: HiggsfieldURL = Field(default_factory=lambda: None)
    multi_shots: bool = Field(
        default=False, description="Enable multiple shots and automatic prompt expansion."
    )
    prompt_extend: bool = False


class Wan26TextToVideo(_Wan26WithAudio):
    """Generate a video from text, optionally driven by audio, with Wan 2.6."""

    app_id = "wan/v2.6/text-to-video"


class Wan26ImageToVideo(_Wan26WithAudio):
    """Animate a first frame, optionally driven by audio, with Wan 2.6."""

    app_id = "wan/v2.6/image-to-video"

    image_url: HiggsfieldURL = Field(json_schema_extra={"ui": {"important": True}})
    resolution: Literal["480p", "720p", "1080p"] = "720p"
    negative_prompt: str = Field(default="", json_schema_extra={"ui": {"field": "textarea"}})


class Wan26ReferenceToVideo(_Wan26):
    """Generate a video from one to three reference videos with Wan 2.6."""

    app_id = "wan/v2.6/reference-to-video"

    duration: HiggsfieldIntegerEnum[Literal[5, 10]] = 5
    video_urls: list[HiggsfieldURL] = Field(
        min_length=1, max_length=3, json_schema_extra={"ui": {"important": True}}
    )
    aspect_ratio: Literal["16:9", "9:16", "1:1", "4:3", "3:4"] = "16:9"
