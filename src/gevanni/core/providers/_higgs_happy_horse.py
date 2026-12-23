"""Happy Horse 1.0 and 1.1 video generation."""

from typing import Literal

from pydantic import Field

from gevanni.core.providers._higgs_models import HiggsfieldModel, HiggsfieldURL

_Resolution = Literal["720p", "1080p"]
_PROMPT_UI = {"ui": {"important": True, "field": "textarea"}}


class _HappyHorse(HiggsfieldModel):
    output_modalities = ("video",)
    seed_field = "seed"

    seed: int = Field(default_factory=lambda: None, ge=1, le=2147483646)
    duration: int = Field(default=5, ge=2, le=15)
    resolution: _Resolution = "720p"


class HappyHorseImageToVideo(_HappyHorse):
    """Animate a first frame with Happy Horse 1.0."""

    app_id = "alibaba/happy-horse/image-to-video"

    prompt: str = Field(default_factory=lambda: None, json_schema_extra=_PROMPT_UI)
    image_url: HiggsfieldURL = Field(json_schema_extra={"ui": {"important": True}})


class HappyHorseReferenceToVideo(_HappyHorse):
    """Generate a video from one to nine reference images with Happy Horse 1.0."""

    app_id = "alibaba/happy-horse/reference-to-video"

    prompt: str = Field(json_schema_extra=_PROMPT_UI)
    image_urls: list[HiggsfieldURL] = Field(
        min_length=1, max_length=9, json_schema_extra={"ui": {"important": True}}
    )


class HappyHorseTextToVideo(_HappyHorse):
    """Generate a video from text with Happy Horse 1.0."""

    app_id = "alibaba/happy-horse/text-to-video"

    prompt: str = Field(pattern=r"\S", json_schema_extra=_PROMPT_UI)
    duration: int = Field(default=5, ge=3, le=15)
    aspect_ratio: Literal["16:9", "9:16", "1:1", "4:3", "3:4"] = "16:9"


class HappyHorse11ImageToVideo(HappyHorseImageToVideo):
    """Animate a first frame with Happy Horse 1.1."""

    app_id = "alibaba/happy-horse/v1.1/image-to-video"

    resolution: _Resolution = "1080p"


class HappyHorse11ReferenceToVideo(HappyHorseReferenceToVideo):
    """Generate a video from one to nine reference images with Happy Horse 1.1."""

    app_id = "alibaba/happy-horse/v1.1/reference-to-video"

    resolution: _Resolution = "1080p"


class HappyHorse11TextToVideo(HappyHorseTextToVideo):
    """Generate a video from text with Happy Horse 1.1."""

    app_id = "alibaba/happy-horse/v1.1/text-to-video"

    resolution: _Resolution = "1080p"
