"""Higgsfield model definitions for Kling O3."""

from typing import Literal, Self

from pydantic import Field, model_validator

from gevanni.core.errors import FieldRuleError
from gevanni.core.providers._higgs_kling_3 import KlingElementID, KlingShot
from gevanni.core.providers._higgs_models import HiggsfieldModel, HiggsfieldURL


class _KlingO3Shots(HiggsfieldModel):
    output_modalities = ("video",)
    sound: Literal["on", "off"] = "off"
    prompt: str = Field(
        default_factory=lambda: None,
        min_length=1,
        max_length=2500,
        pattern="\\S",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    duration: int = Field(default=5, ge=3, le=15, json_schema_extra={"ui": {"important": True}})
    multi_shots: bool = False
    aspect_ratio: Literal["16:9", "9:16", "1:1"] = Field(default_factory=lambda: None)
    multi_prompt: list[KlingShot] = Field(
        default_factory=lambda: None,
        min_length=1,
        max_length=6,
        description="Ordered custom shots. The shot durations determine the total runtime.",
    )
    last_frame_url: HiggsfieldURL = Field(
        default_factory=lambda: None, description="Public URL or local file for the closing frame."
    )
    first_frame_url: HiggsfieldURL = Field(
        default_factory=lambda: None,
        description="Public URL or local file for the opening frame.",
        json_schema_extra={"ui": {"important": True}},
    )

    @model_validator(mode="after")
    def validate_shots(self) -> Self:
        if self.prompt is None:
            raise FieldRuleError.one_of("prompt")
        if self.multi_shots and not self.multi_prompt:
            raise FieldRuleError(
                "{0} is true and requires {1}. Provide custom shots in {1} or set {0} to false.",
                "multi_shots",
                "multi_prompt",
            )
        if self.multi_prompt and not self.multi_shots:
            raise FieldRuleError(
                "{0} requires {1} to be true. Set {1} to true or leave {0} empty.",
                "multi_prompt",
                "multi_shots",
            )
        return self


class KlingO3FirstLastFrame(_KlingO3Shots):
    """Kling O3 — First last frame."""

    app_id = "kling-video/o3/first-last-frame"

    mode: Literal["std", "pro", "4k"] = "pro"

    @model_validator(mode="after")
    def validate_first_frame(self) -> Self:
        if self.first_frame_url is None:
            raise FieldRuleError.one_of("first_frame_url")
        return self


class KlingO3ImageReference(_KlingO3Shots):
    """Kling O3 — Image reference."""

    app_id = "kling-video/o3/image-reference"

    mode: Literal["std", "pro", "4k"] = "std"
    elements: list[KlingElementID] = Field(
        default_factory=lambda: None, description="IDs of Kling elements owned by this account."
    )
    shot_type: Literal["customize", "intelligent"] = "customize"
    image_urls: list[HiggsfieldURL] = Field(
        default_factory=lambda: None, json_schema_extra={"ui": {"important": True}}
    )


class KlingO3VideoEdit(HiggsfieldModel):
    """Kling O3 — Video edit."""

    output_modalities = ("video",)
    app_id = "kling-video/o3/video-edit"

    mode: Literal["std", "pro", "4k"] = "pro"
    prompt: str = Field(
        max_length=2500, json_schema_extra={"ui": {"important": True, "field": "textarea"}}
    )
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


class KlingO3VideoReference(HiggsfieldModel):
    """Kling O3 — Video reference."""

    output_modalities = ("video",)
    app_id = "kling-video/o3/video-reference"

    mode: Literal["std", "pro"] = "pro"
    prompt: str = Field(
        max_length=2500, json_schema_extra={"ui": {"important": True, "field": "textarea"}}
    )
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
    aspect_ratio: Literal["16:9", "9:16", "1:1"] = Field(default_factory=lambda: None)
