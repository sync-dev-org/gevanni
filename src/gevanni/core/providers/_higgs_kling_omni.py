"""Higgsfield model definitions for Kling Omni."""

from typing import Literal

from pydantic import Field

from gevanni.core.providers._higgs_kling_3 import KlingElementID
from gevanni.core.providers._higgs_models import (
    HiggsfieldIntegerEnum,
    HiggsfieldModel,
    HiggsfieldURL,
)


class _KlingOmniParameters(HiggsfieldModel):
    output_modalities = ("video",)
    mode: Literal["std", "pro"] = "pro"
    prompt: str = Field(
        max_length=2500, json_schema_extra={"ui": {"important": True, "field": "textarea"}}
    )


class KlingOmniFirstLastFrame(_KlingOmniParameters):
    """Kling Omni — First last frame."""

    app_id = "kling-video/omni/first-last-frame"

    duration: HiggsfieldIntegerEnum[Literal[5, 10]] = Field(
        default=5, json_schema_extra={"ui": {"important": True}}
    )
    aspect_ratio: Literal["16:9", "9:16", "1:1"] = "16:9"
    last_frame_url: HiggsfieldURL = Field(
        default_factory=lambda: None, description="Public URL or local file for the closing frame."
    )
    first_frame_url: HiggsfieldURL = Field(
        description="Public URL or local file for the opening frame.",
        json_schema_extra={"ui": {"important": True}},
    )


class KlingOmniImageReference(_KlingOmniParameters):
    """Kling Omni — Image reference."""

    app_id = "kling-video/omni/image-reference"

    duration: int = Field(default=5, ge=3, le=10, json_schema_extra={"ui": {"important": True}})
    elements: list[KlingElementID] = Field(
        default_factory=lambda: None, description="IDs of Kling elements owned by this account."
    )
    image_urls: list[HiggsfieldURL] = Field(
        default_factory=lambda: None, json_schema_extra={"ui": {"important": True}}
    )
    aspect_ratio: Literal["16:9", "9:16", "1:1"] = "16:9"


class KlingOmniVideoEdit(_KlingOmniParameters):
    """Kling Omni — Video edit."""

    app_id = "kling-video/omni/video-edit"

    elements: list[KlingElementID] = Field(
        default_factory=lambda: None,
        min_length=0,
        max_length=4,
        description="IDs of Kling elements owned by this account.",
    )
    image_urls: list[HiggsfieldURL] = Field(
        default_factory=lambda: None,
        min_length=0,
        max_length=4,
        json_schema_extra={"ui": {"important": True}},
    )
    video_urls: list[HiggsfieldURL] = Field(
        min_length=1, max_length=1, json_schema_extra={"ui": {"important": True}}
    )


class KlingOmniVideoReference(_KlingOmniParameters):
    """Kling Omni — Video reference."""

    app_id = "kling-video/omni/video-reference"

    duration: int = Field(default=5, ge=3, le=10, json_schema_extra={"ui": {"important": True}})
    elements: list[KlingElementID] = Field(
        default_factory=lambda: None,
        min_length=0,
        max_length=4,
        description="IDs of Kling elements owned by this account.",
    )
    image_urls: list[HiggsfieldURL] = Field(
        default_factory=lambda: None,
        min_length=0,
        max_length=4,
        json_schema_extra={"ui": {"important": True}},
    )
    video_urls: list[HiggsfieldURL] = Field(
        min_length=1, max_length=1, json_schema_extra={"ui": {"important": True}}
    )
    aspect_ratio: Literal["16:9", "9:16", "1:1"] = "16:9"
