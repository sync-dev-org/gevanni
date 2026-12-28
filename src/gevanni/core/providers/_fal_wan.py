"""Wan parameters migrated from falx model definitions (00425e8)."""

from __future__ import annotations

from typing import ClassVar, Literal, Self

from pydantic import Field, model_validator

from gevanni.core.errors import FieldRuleError
from gevanni.core.providers._fal_models import FalModel


class Wan30PrimeImageToVideoConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = "seed"

    app_id: ClassVar[str] = "alibaba/wan-3.0-prime/image-to-video"
    prompt: str | None = Field(
        default=None,
        max_length=20000,
        description="Text prompt describing the motion to generate.",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    resolution: Literal["480p", "720p", "1080p"] = Field(
        default="1080p",
        description="Output video resolution tier.",
        json_schema_extra={"ui": {"important": True}},
    )
    aspect_ratio: Literal["adaptive", "16:9", "4:3", "1:1", "3:4", "9:16"] = Field(
        default="adaptive",
        description="Output aspect ratio, or adaptive selection.",
        json_schema_extra={"ui": {"important": True}},
    )
    duration: int | None = Field(
        default=5,
        ge=2,
        le=30,
        description=(
            "Output duration in seconds. Set to null for smart duration, which lets "
            "the model pick a length from the prompt and reference media."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    audio: bool = Field(
        default=True,
        description="Include generated audio.",
        json_schema_extra={"ui": {"important": True}},
    )
    enable_prompt_expansion: bool = Field(
        default=True,
        description=(
            "Enable intelligent prompt rewriting. Disabling it can save roughly "
            "20-60 seconds of latency but is likely to degrade generation quality."
        ),
    )
    enable_thinking: bool = Field(
        default=False,
        description="Enable enhanced reasoning before generation.",
        json_schema_extra={"ui": {"important": True}},
    )
    seed: int | None = Field(
        default=None,
        ge=0,
        le=2_147_483_647,
    )
    enable_safety_checker: bool = Field(
        default=True,
        description=(
            "Enable content moderation for input and output. Disabling it requires "
            "account authorization; unauthorized requests are always checked."
        ),
    )
    start_image_url: str = Field(
        ...,
        description="First frame of the generated video.",
        json_schema_extra={"ui": {"important": True}},
    )
    end_image_url: str | None = Field(
        default=None,
        description="Last frame of the generated video. Requires start_image_url.",
        json_schema_extra={"ui": {"important": True}},
    )


class Wan30ImageToVideoConfig(Wan30PrimeImageToVideoConfig):
    app_id: ClassVar[str] = "alibaba/wan-3.0/image-to-video"
    prompt: str | None = Field(
        default=None,
        max_length=20_000,
        description="Text prompt describing the motion to generate.",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )


class Wan30PrimeReferenceToVideoConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = "seed"

    app_id: ClassVar[str] = "alibaba/wan-3.0-prime/reference-to-video"
    prompt: str | None = Field(
        default=None,
        max_length=20000,
        description=(
            "Text prompt directing how the reference media is used. Reference media "
            "can be addressed positionally, e.g. 'the subject in Image 1 walks past Video 1'."
        ),
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    resolution: Literal["480p", "720p", "1080p"] = Field(
        default="1080p",
        description="Output video resolution tier.",
        json_schema_extra={"ui": {"important": True}},
    )
    aspect_ratio: Literal["adaptive", "16:9", "4:3", "1:1", "3:4", "9:16"] = Field(
        default="adaptive",
        description="Output aspect ratio, or adaptive selection.",
        json_schema_extra={"ui": {"important": True}},
    )
    duration: int | None = Field(
        default=5,
        ge=2,
        le=30,
        description=(
            "Output duration in seconds. Set to null for smart duration, which lets "
            "the model pick a length from the prompt and reference media."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    audio: bool = Field(
        default=True,
        description="Include generated audio.",
        json_schema_extra={"ui": {"important": True}},
    )
    enable_prompt_expansion: bool = Field(
        default=True,
        description=(
            "Enable intelligent prompt rewriting. Disabling it can save roughly "
            "20-60 seconds of latency but is likely to degrade generation quality."
        ),
    )
    enable_thinking: bool = Field(
        default=False,
        description="Enable enhanced reasoning before generation.",
        json_schema_extra={"ui": {"important": True}},
    )
    seed: int | None = Field(
        default=None,
        ge=0,
        le=2_147_483_647,
    )
    enable_safety_checker: bool = Field(
        default=True,
        description=(
            "Enable content moderation for input and output. Disabling it requires "
            "account authorization; unauthorized requests are always checked."
        ),
    )
    reference_image_urls: list[str] = Field(
        default_factory=list,
        max_length=10,
        description="Up to 10 reference image URLs.",
        json_schema_extra={"ui": {"important": True}},
    )
    reference_video_urls: list[str] = Field(
        default_factory=list,
        max_length=5,
        description=(
            "Up to 5 reference video URLs totaling at most 15 seconds. "
            "Each clip must be at least 16 fps."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    reference_audio_urls: list[str] = Field(
        default_factory=list,
        max_length=5,
        description="Up to 5 reference audio URLs totaling at most 15 seconds.",
        json_schema_extra={"ui": {"important": True}},
    )
    file_url: str | None = Field(
        default=None,
        description="Document URL to base the video on. Requires enable_thinking=true.",
        json_schema_extra={"ui": {"important": True, "media": ["document"]}},
    )
    web_url: str | None = Field(
        default=None,
        description=(
            "Public webpage URL to base the video on. Requires enable_thinking=true. "
            "Only pages that do not require login can be read."
        ),
        json_schema_extra={"ui": {"important": True}},
    )

    @model_validator(mode="after")
    def validate_thinking_inputs(self) -> Self:
        for field in ("file_url", "web_url"):
            if getattr(self, field) is not None and not self.enable_thinking:
                raise FieldRuleError(
                    "{0} requires {1} to be true. Set {1} to true, or leave {0} empty.",
                    field,
                    "enable_thinking",
                )
        return self


class Wan30PrimeTextToVideoConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = "seed"

    app_id: ClassVar[str] = "alibaba/wan-3.0-prime/text-to-video"
    prompt: str = Field(
        ...,
        min_length=1,
        max_length=20000,
        description="Text prompt for the generated video.",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    resolution: Literal["480p", "720p", "1080p"] = Field(
        default="1080p",
        description="Output video resolution tier.",
        json_schema_extra={"ui": {"important": True}},
    )
    aspect_ratio: Literal["adaptive", "16:9", "4:3", "1:1", "3:4", "9:16"] = Field(
        default="adaptive",
        description="Output aspect ratio, or adaptive selection.",
        json_schema_extra={"ui": {"important": True}},
    )
    duration: int | None = Field(
        default=5,
        ge=2,
        le=30,
        description=(
            "Output duration in seconds. Set to null for smart duration, which lets "
            "the model pick a length from the prompt and reference media."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    audio: bool = Field(
        default=True,
        description="Include generated audio.",
        json_schema_extra={"ui": {"important": True}},
    )
    enable_prompt_expansion: bool = Field(
        default=True,
        description=(
            "Enable intelligent prompt rewriting. Disabling it can save roughly "
            "20-60 seconds of latency but is likely to degrade generation quality."
        ),
    )
    enable_thinking: bool = Field(
        default=False,
        description="Enable enhanced reasoning before generation.",
        json_schema_extra={"ui": {"important": True}},
    )
    seed: int | None = Field(
        default=None,
        ge=0,
        le=2_147_483_647,
    )
    enable_safety_checker: bool = Field(
        default=True,
        description=(
            "Enable content moderation for input and output. Disabling it requires "
            "account authorization; unauthorized requests are always checked."
        ),
    )


class Wan30ReferenceToVideoConfig(Wan30PrimeReferenceToVideoConfig):
    app_id: ClassVar[str] = "alibaba/wan-3.0/reference-to-video"
    prompt: str | None = Field(
        default=None,
        max_length=20_000,
        description=(
            "Text prompt directing how the reference media is used. Reference media "
            "can be addressed positionally, e.g. 'the subject in Image 1 walks past Video 1'."
        ),
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    reference_video_urls: list[str] = Field(
        default_factory=list,
        max_length=5,
        description=(
            "Up to 5 reference video URLs totaling at most 15 seconds. "
            "Each clip must be at least 16 fps. "
            "Input video duration is billed in addition to output duration."
        ),
        json_schema_extra={"ui": {"important": True}},
    )


class Wan30TextToVideoConfig(Wan30PrimeTextToVideoConfig):
    app_id: ClassVar[str] = "alibaba/wan-3.0/text-to-video"
    prompt: str = Field(
        ...,
        min_length=1,
        max_length=20_000,
        description="Text prompt for the generated video.",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
