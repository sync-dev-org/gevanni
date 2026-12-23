"""Higgsfield model definitions for Kling 2.6."""

from typing import Annotated, Literal

from pydantic import Field

from gevanni.core.providers._higgs_models import (
    HiggsfieldIntegerEnum,
    HiggsfieldModel,
    HiggsfieldNumber,
    HiggsfieldURL,
)


class _Kling26Parameters(HiggsfieldModel):
    output_modalities = ("video",)
    sound: Literal["on", "off"] = "on"
    prompt: str = Field(json_schema_extra={"ui": {"important": True, "field": "textarea"}})
    duration: HiggsfieldIntegerEnum[Literal[5, 10]] = Field(
        default=5, json_schema_extra={"ui": {"important": True}}
    )
    cfg_scale: Annotated[int | float, HiggsfieldNumber(ge=0, le=1, multiple_of=0.01)] = 0.5


class Kling26ProImageToVideo(_Kling26Parameters):
    """Kling 2.6 — Pro image to video."""

    app_id = "kling-video/v2.6/pro/image-to-video"

    image_url: HiggsfieldURL = Field(json_schema_extra={"ui": {"important": True}})
    aspect_ratio: Literal["16:9", "9:16", "1:1"] = Field(default_factory=lambda: None)


class Kling26ProTextToVideo(_Kling26Parameters):
    """Kling 2.6 — Pro text to video."""

    app_id = "kling-video/v2.6/pro/text-to-video"

    aspect_ratio: Literal["16:9", "9:16", "1:1"] = "16:9"
