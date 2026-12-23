"""Higgsfield model definitions for Kling 2.5 Turbo."""

from typing import Annotated, Literal

from pydantic import Field

from gevanni.core.providers._higgs_models import (
    HiggsfieldIntegerEnum,
    HiggsfieldModel,
    HiggsfieldNumber,
    HiggsfieldURL,
)


class _Kling25TurboParameters(HiggsfieldModel):
    output_modalities = ("video",)
    prompt: str = Field(json_schema_extra={"ui": {"important": True, "field": "textarea"}})
    duration: HiggsfieldIntegerEnum[Literal[5, 10]] = Field(
        default=5, json_schema_extra={"ui": {"important": True}}
    )
    cfg_scale: Annotated[int | float, HiggsfieldNumber(ge=0, le=1, multiple_of=0.01)] = 0.5
    negative_prompt: str = Field(default="", json_schema_extra={"ui": {"field": "textarea"}})


class Kling25TurboProImageToVideo(_Kling25TurboParameters):
    """Kling 2.5 Turbo — Pro image to video."""

    app_id = "kling-video/v2.5-turbo/pro/image-to-video"

    image_url: HiggsfieldURL = Field(json_schema_extra={"ui": {"important": True}})


class Kling25TurboProTextToVideo(_Kling25TurboParameters):
    """Kling 2.5 Turbo — Pro text to video."""

    app_id = "kling-video/v2.5-turbo/pro/text-to-video"


class Kling25TurboStandardImageToVideo(_Kling25TurboParameters):
    """Kling 2.5 Turbo — Standard image to video."""

    app_id = "kling-video/v2.5-turbo/standard/image-to-video"

    image_url: HiggsfieldURL = Field(json_schema_extra={"ui": {"important": True}})
