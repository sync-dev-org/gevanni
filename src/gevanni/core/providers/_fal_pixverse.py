"""Pixverse parameters migrated from falx model definitions (00425e8)."""

from __future__ import annotations

from typing import ClassVar, Literal, Self

from pydantic import Field, model_validator

from gevanni.core.errors import FieldRuleError
from gevanni.core.providers._fal_models import FalModel


class PixverseV6BaseConfig(FalModel):
    seed_field: ClassVar[str | None] = "seed"

    prompt: str = Field(
        ...,
        description=(
            "Text prompt for the video generation. Limited to 2048 UTF-8 encoded bytes. "
            "Because the limit counts bytes rather than characters, emoji and non-Latin "
            "or accented characters (which use multiple bytes each) can push a visually "
            "short prompt over the cap."
        ),
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    resolution: Literal["360p", "540p", "720p", "1080p"] = Field(
        default="720p",
        description="The resolution of the generated video",
    )
    duration: int = Field(
        default=5,
        ge=1,
        le=15,
        description=(
            "The duration of the generated video in seconds. "
            "v6 supports values from 1 to 15 seconds"
        ),
    )
    negative_prompt: str = Field(
        default="",
        description=(
            "Negative prompt to be used for the generation. Limited to 2048 UTF-8 encoded "
            "bytes. Because the limit counts bytes rather than characters, emoji and "
            "non-Latin or accented characters (which use multiple bytes each) can push "
            "a visually short prompt over the cap."
        ),
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    style: Literal["anime", "3d_animation", "clay", "comic", "cyberpunk"] | None = Field(
        default=None,
        description="The style of the generated video",
    )
    seed: int | None = Field(
        default=None,
        description=(
            "The same seed and the same prompt given to the same version of the model "
            "will output the same video every time."
        ),
    )
    generate_audio_switch: bool = Field(
        default=False,
        description="Enable audio generation (BGM, SFX, dialogue)",
        json_schema_extra={"ui": {"important": True}},
    )

    @model_validator(mode="after")
    def validate_prompt_byte_length(self) -> Self:
        for name in ("prompt", "negative_prompt"):
            size = len(getattr(self, name).encode("utf-8"))
            if size > 2048:
                raise FieldRuleError(
                    "{0} is {size} bytes in UTF-8, but it may be at most 2048 bytes. Shorten {0}.",
                    name,
                    size=size,
                )
        return self


class PixverseV6ExtendConfig(PixverseV6BaseConfig):
    app_id: ClassVar[str] = "fal-ai/pixverse/v6/extend"
    video_url: str = Field(
        ...,
        description="URL of the input video to extend",
        json_schema_extra={"ui": {"important": True}},
    )
    prompt: str = Field(
        ...,
        description=(
            "Prompt describing how to extend the video. Limited to 2048 UTF-8 encoded "
            "bytes. Because the limit counts bytes rather than characters, emoji and "
            "non-Latin or accented characters (which use multiple bytes each) can push "
            "a visually short prompt over the cap."
        ),
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    style: Literal["anime", "3d_animation", "clay", "comic", "cyberpunk"] | None = Field(
        default=None,
        description="The style of the extended video",
    )
    seed: int | None = Field(
        default=None,
        description="Random seed for generation",
    )
    generate_audio_switch: bool = Field(
        default=False,
        description="Enable audio generation (BGM, SFX, dialogue).",
    )


class PixverseV6MaxBaseConfig(PixverseV6BaseConfig):
    generate_multi_clip_switch: bool = Field(
        default=False,
        description="Enable multi-clip generation with dynamic camera changes",
        json_schema_extra={"ui": {"important": True}},
    )
    thinking_type: Literal["enabled", "disabled", "auto"] | None = Field(
        default=None,
        description=(
            "Prompt optimization mode: 'enabled' to optimize, 'disabled' to turn off, "
            "'auto' for model decision"
        ),
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="Authorized callers may set false to request relaxed screening.",
    )


class PixverseV6MaxImageToVideoConfig(PixverseV6MaxBaseConfig):
    app_id: ClassVar[str] = "pixverse/v6/max/image-to-video"
    image_url: str = Field(
        ...,
        description="URL of the image to use as the first frame",
    )


class PixverseV6MaxTextToVideoConfig(PixverseV6MaxBaseConfig):
    app_id: ClassVar[str] = "pixverse/v6/max/text-to-video"
    aspect_ratio: Literal["16:9", "4:3", "1:1", "3:4", "9:16", "2:3", "3:2", "21:9"] = Field(
        default="16:9",
        description="The aspect ratio of the generated video",
    )


class PixverseV6TransitionConfig(PixverseV6MaxBaseConfig):
    app_id: ClassVar[str] = "fal-ai/pixverse/v6/transition"
    prompt: str = Field(
        ...,
        description=(
            "The prompt for the transition. Limited to 2048 UTF-8 encoded bytes. "
            "Because the limit counts bytes rather than characters, emoji and non-Latin "
            "or accented characters (which use multiple bytes each) can push a visually "
            "short prompt over the cap."
        ),
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    first_image_url: str = Field(
        ...,
        description="URL of the image to use as the first frame",
    )
    end_image_url: str = Field(
        ...,
        description="URL of the image to use as the last frame",
        json_schema_extra={"ui": {"important": True}},
    )
    aspect_ratio: Literal["16:9", "4:3", "1:1", "3:4", "9:16", "2:3", "3:2", "21:9"] = Field(
        default="16:9",
        description="The aspect ratio of the generated video",
    )
