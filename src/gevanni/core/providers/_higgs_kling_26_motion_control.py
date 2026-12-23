"""Higgsfield model definitions for Kling 2.6 Motion Control."""

from typing import Literal

from pydantic import Field

from gevanni.core.providers._higgs_models import HiggsfieldModel, HiggsfieldURL


class _Kling26MotionControlParameters(HiggsfieldModel):
    output_modalities = ("video",)
    prompt: str = Field(
        default="", json_schema_extra={"ui": {"important": True, "field": "textarea"}}
    )
    image_url: HiggsfieldURL = Field(json_schema_extra={"ui": {"important": True}})
    video_url: HiggsfieldURL = Field(json_schema_extra={"ui": {"important": True}})
    keep_original_sound: Literal["yes", "no"] = "yes"
    character_orientation: Literal["image", "video"] = Field(
        default="video",
        description="Match the character orientation of the image or of the reference video.",
    )


class Kling26MotionControlPro(_Kling26MotionControlParameters):
    """Kling 2.6 Motion Control — Pro."""

    app_id = "kling-video/motion-control/pro"


class Kling26MotionControlStandard(_Kling26MotionControlParameters):
    """Kling 2.6 Motion Control — Standard."""

    app_id = "kling-video/motion-control/std"
