"""Kandinsky6 endpoint parameters migrated from falx (00425e8)."""

from __future__ import annotations

from typing import ClassVar, Literal

from pydantic import Field, field_validator

from gevanni.core.providers._fal_models import FalModel


class Kandinsky6ProBaseConfig(FalModel):
    seed_field: ClassVar[str | None] = "seed"

    prompt: str = Field(
        ...,
        description="The text prompt describing the video and its sound.",
    )
    negative_prompt: str | None = Field(
        default=None,
        description="What to avoid in the video. Defaults to the model's built-in negative prompt.",
    )
    generate_audio: bool = Field(
        default=True,
        description="Whether to generate a synchronized audio track.",
    )
    enable_prompt_expansion: bool = Field(
        default=False,
        description=(
            "Whether to rewrite the prompt into a detailed video+audio description "
            "with the model's own Qwen2.5-VL text encoder before generating."
        ),
    )
    upscale_factor: float | None = Field(
        default=None,
        description=(
            "If set, upscale the generated video by this factor with Kandinsky 6 video "
            "super-resolution. One of 2, 2.25 or 4; 2.25 turns the 480p output into 1080p."
        ),
        json_schema_extra={"enum": [2, 2.25, 4, None]},
    )
    seed: int | None = Field(
        default=None,
        description="The random seed used for the generation process.",
    )
    sync_mode: bool = Field(
        default=False,
        description=(
            "If `True`, the media will be returned as a data URI and the output data "
            "won't be available in the request history."
        ),
    )
    num_inference_steps: int = Field(
        default=50,
        ge=8,
        le=50,
        description="The number of denoising steps.",
    )
    guidance_scale: float = Field(
        default=5,
        ge=1,
        le=10,
        description="Classifier-free guidance strength.",
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="Authorized callers may set false to request relaxed screening.",
    )

    @field_validator("upscale_factor")
    @classmethod
    def validate_upscale_factor(cls, value: float | None) -> float | None:
        if value is not None and value not in (2, 2.25, 4):
            raise ValueError("upscale_factor must be 2, 2.25, 4, or null")
        return value


class Kandinsky6ProImageToVideoConfig(Kandinsky6ProBaseConfig):
    app_id: ClassVar[str] = "fal-ai/kandinsky6-pro/image-to-video"
    image_url: str = Field(
        ...,
        description="The image used as the first frame of the video.",
    )
    aspect_ratio: Literal["16:9", "9:16", "1:1", "4:3", "3:4", "auto"] = Field(
        default="auto",
        description=(
            "The aspect ratio of the generated video. `auto` picks the supported ratio "
            "closest to the image's; the image is center-cropped to it."
        ),
    )


class Kandinsky6ProTextToVideoConfig(Kandinsky6ProBaseConfig):
    app_id: ClassVar[str] = "fal-ai/kandinsky6-pro/text-to-video"
    aspect_ratio: Literal["16:9", "9:16", "1:1", "4:3", "3:4"] = Field(
        default="16:9",
        description="The aspect ratio of the generated video.",
    )
