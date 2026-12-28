"""Parameters for the five HappyWan video endpoints on fal."""

from __future__ import annotations

from typing import Annotated, ClassVar, Literal, Self

from pydantic import Field, model_validator

from gevanni.core.errors import FieldRuleError
from gevanni.core.providers._fal_models import FalModel, Omittable

HappyWanDuration = Annotated[int, Field(ge=2, le=45)]


class HappyWanVideoConfig(FalModel):
    output_modalities = ("video",)
    prompt: str = Field(
        min_length=1,
        max_length=25_000,
        pattern=r"\S",
        description="Instructions for generating or changing the video.",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    resolution: Literal["480p", "720p", "1080p"] = Field(
        default="1080p",
        description="Output video resolution.",
        json_schema_extra={"ui": {"important": True}},
    )
    audio: bool = Field(
        default=True,
        description="Include audio in the generated video.",
        json_schema_extra={"ui": {"important": True}},
    )
    enable_safety_checker: bool = Field(
        default=True, description="Enable fal's content moderation."
    )


class HappyWanGenerateConfig(HappyWanVideoConfig):
    duration: HappyWanDuration | None = Field(
        default=5,
        description="Output duration in seconds. Null lets the model choose.",
        json_schema_extra={"ui": {"important": True}},
    )
    aspect_ratio: Literal["adaptive", "21:9", "16:9", "4:3", "1:1", "3:4", "9:16"] = Field(
        default="adaptive",
        description="Output aspect ratio. Adaptive follows the input media when present.",
        json_schema_extra={"ui": {"important": True}},
    )


class HappyWanTextToVideoConfig(HappyWanGenerateConfig):
    app_id: ClassVar[str] = "alibaba/happy-wan/text-to-video"


class HappyWanImageToVideoConfig(HappyWanGenerateConfig):
    app_id: ClassVar[str] = "alibaba/happy-wan/image-to-video"
    _frame_fields: ClassVar = ("start_image_url", "end_image_url")
    _input_choices = (("at_least_one_of", _frame_fields),)

    start_image_url: str | None = Field(
        default_factory=lambda: None,
        description="Starting frame for the generated video.",
        json_schema_extra={"ui": {"important": True}},
    )
    end_image_url: str | None = Field(
        default_factory=lambda: None,
        description="Final frame for the generated video.",
        json_schema_extra={"ui": {"important": True}},
    )

    @model_validator(mode="after")
    def require_a_frame(self) -> Self:
        if self.start_image_url is None and self.end_image_url is None:
            raise FieldRuleError.one_of(*self._frame_fields)
        return self


HappyWanImageReferences = Annotated[
    Omittable[list[str]],
    Field(
        max_length=50,
        description="Reference images in prompt order, starting with Image 1.",
        json_schema_extra={"ui": {"important": True}},
    ),
]
HappyWanAudioReferences = Annotated[
    Omittable[list[str]],
    Field(
        max_length=10,
        description="Reference audio in prompt order, starting with Audio 1.",
        json_schema_extra={"ui": {"important": True}},
    ),
]


class HappyWanReferenceToVideoConfig(HappyWanGenerateConfig):
    app_id: ClassVar[str] = "alibaba/happy-wan/reference-to-video"
    reference_image_urls: HappyWanImageReferences
    reference_audio_urls: HappyWanAudioReferences
    reference_video_urls: Omittable[list[str]] = Field(
        max_length=10,
        description="Reference videos in prompt order, starting with Video 1.",
        json_schema_extra={"ui": {"important": True}},
    )


class HappyWanVideoInputConfig(HappyWanVideoConfig):
    video_url: str = Field(
        description="Source clip, addressed as Video 1.",
        json_schema_extra={"ui": {"important": True}},
    )
    reference_video_urls: Omittable[list[str]] = Field(
        max_length=9,
        description="Additional reference clips in prompt order, starting with Video 2.",
        json_schema_extra={"ui": {"important": True}},
    )


class HappyWanEditVideoConfig(HappyWanVideoInputConfig):
    app_id: ClassVar[str] = "alibaba/happy-wan/edit-video"
    reference_image_urls: HappyWanImageReferences
    reference_audio_urls: HappyWanAudioReferences


class HappyWanExtendVideoConfig(HappyWanVideoInputConfig):
    app_id: ClassVar[str] = "alibaba/happy-wan/extend-video"
    duration: HappyWanDuration | None = Field(
        default=5,
        description="Duration of the new segment in seconds. Null lets the model choose.",
        json_schema_extra={"ui": {"important": True}},
    )
