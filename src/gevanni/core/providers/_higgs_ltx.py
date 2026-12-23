"""LTX 2.5 Fast and Pro video generation."""

from typing import Literal

from pydantic import ConfigDict, Field
from pydantic.json_schema import JsonDict

from gevanni.core.providers._higgs_models import (
    HiggsfieldIntegerEnum,
    HiggsfieldModel,
    HiggsfieldURL,
)


def _advertise_duration_as_required(schema: JsonDict) -> None:
    # Higgsfield lists duration as required but applies its default before validation.
    schema["required"].append("duration")


class _Ltx25(HiggsfieldModel):
    output_modalities = ("video",)
    model_config = ConfigDict(json_schema_extra=_advertise_duration_as_required)

    fps: HiggsfieldIntegerEnum[Literal[24, 25, 50]] = 25
    prompt: str = Field(
        min_length=2,
        max_length=5000,
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    duration: HiggsfieldIntegerEnum[Literal[6, 8, 10]] = 6
    resolution: Literal["720p", "1080p"] = "720p"
    aspect_ratio: Literal["16:9", "9:16"] = "16:9"
    generate_audio: bool = True
    camera_movement: Literal[
        "dolly_in",
        "dolly_out",
        "dolly_left",
        "dolly_right",
        "jib_up",
        "jib_down",
        "static",
        "focus_shift",
    ] = Field(default_factory=lambda: None)


class Ltx25TextToVideoPro(_Ltx25):
    """Generate a video from text with LTX 2.5 Pro."""

    app_id = "lightricks/ltx-2.5/text-to-video/pro"


class Ltx25TextToVideoFast(_Ltx25):
    """Generate a video from text with LTX 2.5 Fast."""

    app_id = "lightricks/ltx-2.5/text-to-video/fast"

    fps: HiggsfieldIntegerEnum[Literal[24, 25, 48, 50]] = 25
    resolution: Literal["720p", "1080p", "2k", "4k"] = "720p"


class Ltx25ImageToVideoPro(Ltx25TextToVideoPro):
    """Animate a first frame with LTX 2.5 Pro."""

    app_id = "lightricks/ltx-2.5/image-to-video/pro"

    image_url: HiggsfieldURL = Field(json_schema_extra={"ui": {"important": True}})
    end_image_url: HiggsfieldURL = Field(default_factory=lambda: None)


class Ltx25ImageToVideoFast(Ltx25TextToVideoFast):
    """Animate a first frame with LTX 2.5 Fast."""

    app_id = "lightricks/ltx-2.5/image-to-video/fast"

    image_url: HiggsfieldURL = Field(json_schema_extra={"ui": {"important": True}})
    end_image_url: HiggsfieldURL = Field(default_factory=lambda: None)
