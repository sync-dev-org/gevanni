"""Higgsfield model definitions for Kling 3.0."""

from typing import Annotated, Literal, Self

from pydantic import BaseModel, Field, model_validator

from gevanni.core.errors import FieldRuleError
from gevanni.core.providers._higgs_models import HiggsfieldModel, HiggsfieldNumber, HiggsfieldURL

KlingElementID = Annotated[str, Field(pattern=r"^[0-9]+$")]


class KlingShot(BaseModel):
    """One shot's text instructions and duration in seconds."""

    model_config = HiggsfieldModel.model_config

    prompt: str = Field(max_length=512, json_schema_extra={"ui": {"field": "textarea"}})
    duration: int = Field(ge=1, le=15)


_CustomShots = Annotated[
    list[KlingShot],
    Field(
        max_length=6,
        description="Ordered custom shots. The shot durations determine the total runtime.",
    ),
]


class _Kling3Parameters(HiggsfieldModel):
    output_modalities = ("video",)
    duration: int = Field(default=5, ge=3, le=15, json_schema_extra={"ui": {"important": True}})


class _Kling3Shots(_Kling3Parameters):
    sound: Literal["on", "off"] = "on"
    prompt: str = Field(
        default_factory=lambda: None,
        min_length=1,
        max_length=2500,
        pattern="\\S",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    elements: list[KlingElementID] = Field(
        default_factory=lambda: None, description="IDs of Kling elements owned by this account."
    )
    cfg_scale: Annotated[int | float, HiggsfieldNumber(ge=0, le=1, multiple_of=0.01)] = 0.5
    multi_shots: bool = False
    multi_prompt: _CustomShots = Field(default_factory=lambda: None, min_length=0)

    @model_validator(mode="after")
    def validate_shots(self) -> Self:
        if self.prompt is None:
            raise FieldRuleError.one_of("prompt")
        if self.multi_prompt and not self.multi_shots:
            raise FieldRuleError(
                "{0} requires {1} to be true. Set {1} to true or leave {0} empty.",
                "multi_prompt",
                "multi_shots",
            )
        return self


class _Kling3ImageShots(_Kling3Shots):
    image_url: HiggsfieldURL = Field(json_schema_extra={"ui": {"important": True}})
    last_image_url: HiggsfieldURL = Field(default_factory=lambda: None)


class _Kling3TextShots(_Kling3Shots):
    aspect_ratio: Literal["16:9", "9:16", "1:1"] = "16:9"


class Kling34KImageToVideo(_Kling3ImageShots):
    """Kling 3.0 — 4K · Image to video."""

    app_id = "kling-video/v3.0/4k/image-to-video"


class Kling34KTextToVideo(_Kling3TextShots):
    """Kling 3.0 — 4K · Text to video."""

    app_id = "kling-video/v3.0/4k/text-to-video"


class Kling3ProImageToVideo(_Kling3ImageShots):
    """Kling 3.0 — Pro · Image to video."""

    app_id = "kling-video/v3.0/pro/image-to-video"


class Kling3ProTextToVideo(_Kling3TextShots):
    """Kling 3.0 — Pro · Text to video."""

    app_id = "kling-video/v3.0/pro/text-to-video"


class Kling3StandardImageToVideo(_Kling3ImageShots):
    """Kling 3.0 — Standard · Image to video."""

    app_id = "kling-video/v3.0/std/image-to-video"

    multi_prompt: _CustomShots = Field(default_factory=lambda: None, min_length=1)


class Kling3StandardTextToVideo(_Kling3TextShots):
    """Kling 3.0 — Standard · Text to video."""

    app_id = "kling-video/v3.0/std/text-to-video"

    multi_prompt: _CustomShots = Field(default_factory=lambda: None, min_length=1)


class Kling3TurboImageToVideo(_Kling3Parameters):
    """Kling 3.0 — Turbo · Image to video."""

    app_id = "kling-video/v3.0-turbo/image-to-video"

    prompt: str = Field(
        max_length=2500, json_schema_extra={"ui": {"important": True, "field": "textarea"}}
    )
    image_url: HiggsfieldURL = Field(json_schema_extra={"ui": {"important": True}})
    resolution: Literal["720p", "1080p"] = "720p"


class Kling3TurboTextToVideo(_Kling3Parameters):
    """Kling 3.0 — Turbo · Text to video."""

    app_id = "kling-video/v3.0-turbo/text-to-video"

    prompt: str = Field(
        max_length=3072, json_schema_extra={"ui": {"important": True, "field": "textarea"}}
    )
    resolution: Literal["720p", "1080p"] = "720p"
    aspect_ratio: Literal["16:9", "9:16", "1:1"] = "16:9"
