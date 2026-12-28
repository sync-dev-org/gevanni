"""Pixverse parameters migrated from falx model definitions (00425e8)."""

from __future__ import annotations

from typing import ClassVar, Literal, Self

from pydantic import Field, model_validator

from gevanni.core.errors import FieldRuleError
from gevanni.core.inputs import FileURLFields
from gevanni.core.providers._fal_models import FalModel, FalParameterFields, Omittable


class PixverseV6BaseConfig(FalModel):
    output_modalities = ("video",)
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


PixverseV7AspectRatio = Literal["16:9", "4:3", "3:2", "21:9", "1:1", "9:16", "3:4", "2:3"]


class PixverseV7BaseConfig(FalModel):
    output_modalities = ("video",)
    seed_field = "seed"

    prompt: str = Field(
        max_length=20_000,
        description="Text describing the video to generate.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    resolution: Literal["480p", "720p", "1080p", "2k"] = Field(
        default="720p", description="Output video resolution."
    )
    duration: int = Field(default=5, ge=3, le=60, description="Video duration in seconds.")
    seed: int | None = Field(
        default_factory=lambda: None, description="Random seed for generation."
    )
    generate_audio_switch: bool = Field(
        default=False,
        description="Generate audio for this video.",
        json_schema_extra={"ui": {"important": True}},
    )
    enable_safety_checker: bool = Field(
        default=True, description="Enable fal's content moderation."
    )


class PixverseV7TextToVideoConfig(PixverseV7BaseConfig):
    app_id: ClassVar[str] = "pixverse/v7/text-to-video"
    aspect_ratio: PixverseV7AspectRatio = Field(default="16:9", description="Output aspect ratio.")


class PixverseV7ImageToVideoConfig(PixverseV7BaseConfig):
    app_id: ClassVar[str] = "pixverse/v7/image-to-video"
    image_url: str = Field(description="Image to animate. It sets the output aspect ratio.")
    prompt: str | None = Field(
        default_factory=lambda: None,
        max_length=20_000,
        description="Text describing the motion.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )


class PixverseV7NamedReference(FalParameterFields, FileURLFields):
    ref_name: str | None = Field(
        default_factory=lambda: None, description="Unique name to use as @ref_name in the prompt."
    )


class PixverseV7ImageReference(PixverseV7NamedReference):
    image_url: str = Field(description="URL of the reference image.")


class PixverseV7VideoReference(PixverseV7NamedReference):
    video_url: str = Field(description="URL of the reference video.")


class PixverseV7AudioReference(PixverseV7NamedReference):
    audio_url: str = Field(description="URL of the reference audio.")


class PixverseV7ReferenceToVideoConfig(PixverseV7BaseConfig):
    app_id: ClassVar[str] = "pixverse/v7/reference-to-video"
    _input_choices = (("at_least_one_of", ("image_references", "video_references")),)

    prompt: str = Field(
        max_length=20_000,
        description="Text describing the video and the role of each @ref_name.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    aspect_ratio: Literal["auto", PixverseV7AspectRatio] = Field(
        default="auto", description="Output aspect ratio. Use auto to let the model choose."
    )
    image_references: Omittable[list[PixverseV7ImageReference]] = Field(
        max_length=30, description="Reference images. Provide an image or video reference."
    )
    video_references: Omittable[list[PixverseV7VideoReference]] = Field(
        max_length=5, description="Reference videos. Provide an image or video reference."
    )
    audio_references: Omittable[list[PixverseV7AudioReference]] = Field(
        max_length=5, description="Reference audio clips."
    )

    @model_validator(mode="after")
    def validate_references(self) -> Self:
        if not self.image_references and not self.video_references:
            raise FieldRuleError(
                "A visual reference is required. Add an entry to {any_field}.",
                "image_references",
                "video_references",
            )

        names = {}
        for field in ("image_references", "video_references", "audio_references"):
            for index, reference in enumerate(getattr(self, field) or []):
                if reference.ref_name is None:
                    continue
                location = (field, index, "ref_name")
                first = names.setdefault(reference.ref_name, location)
                if first != location:
                    raise FieldRuleError(
                        "{0} and {1} use the same name. Use a different name in {1}.",
                        first,
                        location,
                    )
        return self
