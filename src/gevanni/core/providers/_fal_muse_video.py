"""Parameters for Muse Video 2 endpoints on fal."""

from __future__ import annotations

from typing import ClassVar, Literal

from pydantic import Field

from gevanni.core.providers._fal_models import FalModel, Omittable

MuseVideoAspectRatio = Literal["16:9", "9:16", "1:1", "4:3", "3:4", "21:9"]


class MuseVideo2Config(FalModel):
    output_modalities = ("video",)
    resolution: Literal["720p"] = Field(default="720p", description="Output video resolution.")
    duration: int = Field(default=5, ge=4, le=30, description="Video duration in seconds.")
    prompt: str = Field(
        min_length=1,
        max_length=32_000,
        description="Text describing the video to generate.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    aspect_ratio: MuseVideoAspectRatio = Field(default="16:9", description="Output aspect ratio.")


class MuseVideo2TextToVideoConfig(MuseVideo2Config):
    app_id: ClassVar[str] = "meta/muse-video-2/text-to-video"


class MuseVideo2ImageToVideoConfig(MuseVideo2Config):
    app_id: ClassVar[str] = "meta/muse-video-2/image-to-video"
    image_url: str = Field(description="Image to use as the first frame.")
    prompt: str = Field(
        min_length=1,
        max_length=31_964,
        description="Text describing the motion.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    aspect_ratio: MuseVideoAspectRatio | None = Field(
        default_factory=lambda: None,
        description="Output aspect ratio. By default the model uses the closest supported "
        "ratio to the input image.",
    )


class MuseVideo2ReferenceToVideoConfig(MuseVideo2Config):
    app_id: ClassVar[str] = "meta/muse-video-2/reference-to-video"
    reference_image_urls: Omittable[list[str]] = Field(
        max_length=20, description="Reference images named @Image1, @Image2, and so on."
    )
    reference_audio_urls: Omittable[list[str]] = Field(
        max_length=5, description="Reference audio named @Audio1, @Audio2, and so on."
    )
