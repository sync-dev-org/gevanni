"""Flux endpoint parameters migrated from falx (00425e8)."""

from __future__ import annotations

from typing import ClassVar, Literal, Self

from pydantic import ConfigDict, Field, model_validator

from gevanni.core.errors import FieldRuleError, reject_repeats
from gevanni.core.inputs import FileURLFields
from gevanni.core.providers._fal_models import FalModel, Omittable, limit_total

Flux3Resolution = Literal["720p", "1080p", "1440p", "2160p"]


Flux3AspectRatio = Literal["auto", "21:9", "2:1", "16:9", "4:3", "1:1", "3:4", "9:16"]


Flux3FlexibleDuration = Literal["auto", 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20]


Flux3FixedDuration = Literal[5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20]


class _FluxVideoConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = None

    prompt: str = Field(
        ...,
        description="The text prompt describing the video you want to generate.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    resolution: Flux3Resolution = Field(
        default="720p",
        description=(
            "Resolution of the generated video. `1080p`, `1440p` (2K) and `2160p` (4K) "
            "are finished by the video upsampler; exact dimensions depend on the aspect ratio."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    safety_tolerance: int = Field(
        default=2,
        ge=0,
        le=4,
        description=(
            "The safety tolerance level for the generated video. "
            "0 is the strictest and 4 is the most permissive."
        ),
    )


class Flux3BaseConfig(_FluxVideoConfig):
    generate_audio: bool = Field(
        default=True,
        description="Whether to generate audio for the video.",
    )

    aspect_ratio: Flux3AspectRatio = Field(
        default="auto",
        description="Aspect ratio of the generated video. `auto` lets the model choose.",
    )


class Flux3Keyframe(FileURLFields):
    model_config = ConfigDict(extra="forbid")

    image_url: str = Field(
        ...,
        description="URL of the keyframe image (PNG, JPEG, or WebP).",
    )
    frame_index: int = Field(
        ...,
        ge=0,
        description=(
            "Frame position of this keyframe in the generated 24 fps video. "
            "Must be unique and at most `duration * 24`."
        ),
    )


def validate_flux_3_keyframe_positions(keyframes: list[Flux3Keyframe], duration: int) -> None:
    frame_indexes = [keyframe.frame_index for keyframe in keyframes]
    reject_repeats("keyframes", frame_indexes, "frame_index")
    for index, frame_index in enumerate(frame_indexes):
        if frame_index > duration * 24:
            raise FieldRuleError(
                "{0} is {frame_index}, but the last frame of a {1} of {duration} seconds "
                "is {last} (24 frames per second). Lower {0}, or raise {1}.",
                ("keyframes", index, "frame_index"),
                "duration",
                frame_index=frame_index,
                duration=duration,
                last=duration * 24,
            )


class Flux3DraftBaseConfig(FalModel):
    output_modalities = ("video",)
    prompt: str = Field(
        ...,
        description="The text prompt describing the draft video.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    aspect_ratio: Flux3AspectRatio = Field(
        default="auto",
        description="Aspect ratio of the generated draft. `auto` lets the model choose.",
    )
    duration: Flux3FlexibleDuration = Field(
        default="auto",
        description="Draft duration in whole seconds from 5 through 20, or `auto`.",
        json_schema_extra={"ui": {"important": True}},
    )
    generate_audio: bool = Field(
        default=True,
        description="Whether to generate audio for the draft video.",
    )
    safety_tolerance: int = Field(
        default=2,
        ge=0,
        le=4,
        description=(
            "The safety tolerance level for the generated video. "
            "0 is the strictest and 4 is the most permissive."
        ),
    )


class Flux3DraftEnhanceConfig(FalModel):
    output_modalities = ("video",)
    app_id: ClassVar[str] = "blackforestlabs/flux-3/draft-enhance"
    draft_cache_url: str = Field(
        ...,
        description="URL or data URI of the encrypted draft cache bundle to enhance.",
        json_schema_extra={"ui": {"important": True}},
    )
    safety_tolerance: int = Field(
        default=2,
        ge=0,
        le=4,
        description=(
            "The safety tolerance level for the generated video. "
            "0 is the strictest and 4 is the most permissive."
        ),
    )


class Flux3EditVideoConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "blackforestlabs/flux-3/edit-video"
    prompt: str = Field(
        ...,
        max_length=4096,
        description=(
            "The text prompt describing how to change the input video. "
            "The clip is re-rendered preserving motion, timing, and framing."
        ),
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    video_url: str = Field(
        ...,
        description="URL of the input video. MP4, under 50 MB and under 15 seconds.",
        json_schema_extra={"ui": {"important": True}},
    )
    safety_tolerance: int = Field(
        default=2,
        ge=0,
        le=4,
        description=(
            "The safety tolerance level for the generated video. "
            "0 is the strictest and 4 is the most permissive."
        ),
    )


class Flux3ExtendVideoConfig(Flux3BaseConfig):
    app_id: ClassVar[str] = "blackforestlabs/flux-3/extend-video"
    prompt: str = Field(
        ...,
        description=(
            "The text prompt describing how the video continues from the source clip's "
            "final frames."
        ),
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    duration: Flux3FlexibleDuration = Field(
        default="auto",
        description=("Duration of the generated video in seconds. `auto` lets the model choose."),
        json_schema_extra={"ui": {"important": True}},
    )
    video_url: str = Field(
        ...,
        description="URL of the input video. MP4, under 50 MB and under 15 seconds.",
        json_schema_extra={"ui": {"important": True}},
    )


class Flux3ExtendVideoDraftConfig(Flux3DraftBaseConfig):
    app_id: ClassVar[str] = "blackforestlabs/flux-3/extend-video/draft"
    video_url: str = Field(
        ...,
        description="URL or data URI of the source MP4, at most 50 MiB.",
        json_schema_extra={"ui": {"important": True}},
    )


class Flux3FirstLastFrameToVideoConfig(Flux3BaseConfig):
    app_id: ClassVar[str] = "blackforestlabs/flux-3/first-last-frame-to-video"
    duration: Flux3FixedDuration = Field(
        default=5,
        description=(
            "Duration of the generated video in seconds. "
            "An explicit duration is required to place the end frame."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    start_image_url: str = Field(
        ...,
        description=("URL of the image used as the first frame of the video (PNG, JPEG, or WebP)."),
        json_schema_extra={"ui": {"important": True}},
    )
    end_image_url: str = Field(
        ...,
        description=("URL of the image used as the last frame of the video (PNG, JPEG, or WebP)."),
        json_schema_extra={"ui": {"important": True}},
    )


class Flux3FirstLastFrameToVideoDraftConfig(Flux3DraftBaseConfig):
    app_id: ClassVar[str] = "blackforestlabs/flux-3/first-last-frame-to-video/draft"
    duration: Flux3FixedDuration = Field(
        default=5,
        description=(
            "Draft duration in whole seconds from 5 through 20. "
            "An explicit duration pins the two images to the video boundaries."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    start_image_url: str = Field(
        ...,
        description="URL or data URI of the image used as the first frame of the draft.",
        json_schema_extra={"ui": {"important": True}},
    )
    end_image_url: str = Field(
        ...,
        description="URL or data URI of the image used as the last frame of the draft.",
        json_schema_extra={"ui": {"important": True}},
    )


Flux3ImageAspectRatio = Literal[
    "auto",
    "21:9",
    "2:1",
    "16:9",
    "3:2",
    "7:5",
    "4:3",
    "5:4",
    "1:1",
    "4:5",
    "3:4",
    "5:7",
    "2:3",
    "9:16",
    "1:2",
]


class Flux3ImageBaseConfig(FalModel):
    output_modalities = ("image",)
    prompt: str = Field(
        ...,
        description="The prompt to generate an image from.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    aspect_ratio: Flux3ImageAspectRatio = Field(
        default="auto",
        description="Output aspect ratio. Auto uses the first reference image when editing.",
    )
    resolution: Literal["768sq", "1k", "1.5k", "2k", "4k"] = Field(
        default="1k",
        description="Output resolution tier. 4k can take several minutes.",
    )
    enable_prompt_expansion: bool = Field(
        default=False,
        description="Expand the prompt while preserving its intent and reference roles.",
    )
    safety_tolerance: int = Field(
        default=2,
        ge=0,
        le=4,
        description="Safety tolerance, from 0 (strictest) to 4.",
    )
    output_format: Literal["jpeg", "png"] = Field(
        default="jpeg",
        description="The format of the generated image.",
    )
    sync_mode: bool = Field(
        default=False,
        description="Return the image as a data URI instead of storing it in request history.",
    )
    version: Literal["latest"] = Field(
        default="latest",
        description="The model version.",
    )


class Flux3ImageToVideoConfig(Flux3BaseConfig):
    app_id: ClassVar[str] = "blackforestlabs/flux-3/image-to-video"
    duration: Flux3FlexibleDuration = Field(
        default="auto",
        description=("Duration of the generated video in seconds. `auto` lets the model choose."),
        json_schema_extra={"ui": {"important": True}},
    )
    image_url: str = Field(
        ...,
        description="URL of the image the video starts from (PNG, JPEG, or WebP).",
        json_schema_extra={"ui": {"important": True}},
    )


class Flux3ImageToVideoDraftConfig(Flux3DraftBaseConfig):
    app_id: ClassVar[str] = "blackforestlabs/flux-3/image-to-video/draft"
    image_url: str = Field(
        ...,
        description="URL or data URI of the opening keyframe image.",
        json_schema_extra={"ui": {"important": True}},
    )


class Flux3KeyframesToVideoConfig(Flux3BaseConfig):
    app_id: ClassVar[str] = "blackforestlabs/flux-3/keyframes-to-video"
    duration: Flux3FixedDuration = Field(
        default=5,
        description=(
            "Duration of the generated video in seconds. "
            "An explicit duration is required to validate keyframe positions."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    keyframes: list[Flux3Keyframe] = Field(
        ...,
        min_length=1,
        max_length=10,
        description=(
            "Keyframe images pinned to frame positions in the generated video. "
            "Up to 10 keyframes with unique `frame_index` values."
        ),
        json_schema_extra={"ui": {"important": True}},
    )

    @model_validator(mode="after")
    def validate_keyframe_positions(self) -> Self:
        validate_flux_3_keyframe_positions(self.keyframes, self.duration)
        return self


class Flux3KeyframesToVideoDraftConfig(Flux3DraftBaseConfig):
    app_id: ClassVar[str] = "blackforestlabs/flux-3/keyframes-to-video/draft"
    duration: Flux3FixedDuration = Field(
        default=5,
        description=(
            "Draft duration in whole seconds from 5 through 20. "
            "An explicit duration is required to validate keyframe positions."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    keyframes: list[Flux3Keyframe] = Field(
        ...,
        min_length=1,
        max_length=10,
        description=(
            "Keyframe images pinned to frame positions in the generated draft. "
            "Up to 10 keyframes with unique `frame_index` values."
        ),
        json_schema_extra={"ui": {"important": True}},
    )

    @model_validator(mode="after")
    def validate_keyframe_positions(self) -> Self:
        validate_flux_3_keyframe_positions(self.keyframes, self.duration)
        return self


Flux3KleinImageSizePreset = Literal[
    "square_hd",
    "square",
    "portrait_4_3",
    "portrait_16_9",
    "landscape_4_3",
    "landscape_16_9",
]


FLUX3_KLEIN_IMAGE_SIZE_LIMITS = {
    "min_width": 256,
    "max_width": 4096,
    "min_height": 256,
    "max_height": 4096,
    "max_area": 16777216,
    "multiple_of": 16,
}


class Flux3KleinImageSize(FalModel):
    width: int = Field(
        default=512,
        ge=256,
        le=4096,
        multiple_of=16,
        description="The width of the generated image.",
    )
    height: int = Field(
        default=512,
        ge=256,
        le=4096,
        multiple_of=16,
        description="The height of the generated image.",
    )


class Flux3KleinBox(FalModel):
    x_min: float = Field(
        ...,
        ge=0,
        le=1,
        description="Left edge as a fraction of the image width (0-1).",
    )
    y_min: float = Field(
        ...,
        ge=0,
        le=1,
        description="Top edge as a fraction of the image height (0-1).",
    )
    x_max: float = Field(
        ...,
        ge=0,
        le=1,
        description="Right edge as a fraction of the image width (0-1).",
    )
    y_max: float = Field(
        ...,
        ge=0,
        le=1,
        description="Bottom edge as a fraction of the image height (0-1).",
    )


class Flux3KleinBoundingBoxBase(FalModel):
    label: str | None = Field(
        default=None,
        max_length=64,
        pattern=r"^[A-Za-z][A-Za-z0-9_]*$",
        description=(
            "Short name for the object in this box, e.g. `fox`. Write `<fox>` in the prompt "
            "to tie the box to those words; a box the prompt doesn't name is added to the scene. "
            "Defaults to `obj_<n>`."
        ),
    )
    description: str = Field(
        ...,
        max_length=500,
        description="What to draw in this box: the object and its look.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )


class Flux3KleinBoundingBox(Flux3KleinBoundingBoxBase):
    box: Flux3KleinBox = Field(
        ...,
        description="Where the object goes in the output image.",
    )


class Flux3KleinEditBoundingBox(Flux3KleinBoundingBoxBase):
    label: str | None = Field(
        default=None,
        max_length=64,
        pattern=r"^[A-Za-z][A-Za-z0-9_]*$",
        description=(
            "Short name for the object in this box, e.g. `dragon`. Write `<dragon>` in the "
            "prompt to tie the box to those words; a box the prompt doesn't name is added to "
            "the scene. Defaults to `obj_<n>`."
        ),
    )
    box: Flux3KleinBox | None = Field(
        default=None,
        description=(
            "Where the object goes in the output image, as on text-to-image. "
            "Use instead of `source_box`/`target_box`."
        ),
    )
    source_image_index: int | None = Field(
        default=None,
        ge=0,
        description=(
            "0-based index into `image_urls` of the reference the object comes from. "
            "Leave unset for a new object."
        ),
    )
    source_box: Flux3KleinBox | None = Field(
        default=None,
        description="Where the object is in the reference image. Requires `source_image_index`.",
    )
    target_box: Flux3KleinBox | None = Field(
        default=None,
        description=(
            "Where the object goes in the output image. Leave unset to remove a referenced "
            "object; set both boxes to move or resize it."
        ),
    )

    @model_validator(mode="after")
    def validate_source_image_index(self) -> Self:
        # fal's backend refused a box with the reference fields with a 422 (2026-12-10).
        if self.box is not None:
            for other in ("source_image_index", "source_box", "target_box"):
                if getattr(self, other) is not None:
                    raise FieldRuleError.conflict("box", other)
        if self.source_box is not None and self.source_image_index is None:
            raise FieldRuleError.requires("source_box", "source_image_index")
        return self


def validate_source_image_indexes(model: FalModel) -> None:
    """A layout box taken from a reference names an image that image_urls holds."""
    count = len(model.image_urls)
    for index, layout in enumerate(model.bounding_boxes or []):
        if layout.source_image_index is not None and layout.source_image_index >= count:
            raise FieldRuleError(
                "{0} is {source}, but {1} holds {count} {images}, counted from 0. "
                "Use an index below {count} in {0}, or add images to {1}.",
                ("bounding_boxes", index, "source_image_index"),
                "image_urls",
                source=layout.source_image_index,
                count=count,
                images="image" if count == 1 else "images",
            )


class Flux3KleinLoRAInput(FalModel):
    path: str = Field(
        ...,
        description=(
            "URL to a FLUX 3 Klein LoRA (.safetensors), e.g. from flux-3-image-klein-trainer."
        ),
    )
    scale: float = Field(
        default=1.0,
        ge=0,
        le=4,
        description="Scale factor for LoRA application (0.0 to 4.0).",
    )


class Flux3KleinCommon(FalModel):
    output_modalities = ("image",)
    seed_field: ClassVar[str | None] = "seed"

    prompt: str = Field(
        ...,
        description=(
            "The prompt to generate an image from. The model is trained on detailed captions: "
            "describe framing, subject, background and lighting."
        ),
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    enable_prompt_expansion: bool = Field(
        default=True,
        description=(
            "If set to true, the prompt is expanded into a detailed caption "
            "(grounded in the reference images when editing) before generation."
        ),
    )
    seed: int | None = Field(
        default=None,
        description=(
            "The same seed and the same prompt given to the same version of the model will "
            "output the same image every time."
        ),
    )
    num_images: int = Field(
        default=1,
        ge=1,
        le=4,
        description="The number of images to generate.",
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="If set to true, the safety checker will be enabled.",
    )
    output_format: Literal["jpeg", "png", "webp"] = Field(
        default="png",
        description="The format of the generated image.",
    )
    sync_mode: bool = Field(
        default=False,
        description=(
            "If `True`, the media will be returned as a data URI and the output data won't "
            "be available in the request history."
        ),
    )


class Flux3KleinLoraConfig(FalModel):
    loras: list[Flux3KleinLoRAInput] = Field(
        default_factory=list,
        max_length=3,
        description="LoRA weights to apply (maximum 3).",
        json_schema_extra={"ui": {"important": True}},
    )


class Flux3KleinBaseLoraConfig(Flux3KleinLoraConfig):
    negative_prompt: str = Field(
        default="",
        description=(
            "The negative prompt to use. "
            "Use it to address details that you don't want in the image."
        ),
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    num_inference_steps: int = Field(
        default=50,
        ge=4,
        le=50,
        description="The number of inference steps to perform.",
    )
    guidance_scale: float = Field(
        default=3.5,
        ge=0,
        le=20,
        description="How closely the model should stick to your prompt (classifier-free guidance).",
    )


class Flux3KleinEditImageConfig(Flux3KleinCommon):
    app_id: ClassVar[str] = "blackforestlabs/flux-3/klein/edit-image"
    prompt: str = Field(
        ...,
        description=(
            "A complete caption of the target image with the edit folded in. Refer to the "
            "references by their order: the first image, the second image."
        ),
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    image_urls: list[str] = Field(
        ...,
        min_length=1,
        max_length=10,
        description="The reference images to edit or compose from (up to 10).",
    )
    image_size: Flux3KleinImageSize | Flux3KleinImageSizePreset | None = Field(
        default=None,
        description=(
            "The size of the generated image, 256 to 4096 pixels per side. If not set, a single "
            "reference image's own size (scaled to at most 4 megapixels) is used, or the first "
            "reference image's size (at most 1 megapixel) when several are given."
        ),
        json_schema_extra={"x-fal": FLUX3_KLEIN_IMAGE_SIZE_LIMITS, "ui": {"important": True}},
    )
    bounding_boxes: list[Flux3KleinEditBoundingBox] | None = Field(
        default=None,
        max_length=32,
        description=(
            "Optional layout, with (0, 0) at the top-left of each image: keep, move, resize or "
            "remove objects from the references, or place new ones. Name boxes in the prompt "
            "by label, e.g. `<dragon>`."
        ),
        json_schema_extra={"ui": {"important": True}},
    )

    @model_validator(mode="after")
    def validate_layout_sources(self) -> Self:
        validate_source_image_indexes(self)
        return self


class Flux3KleinEditImageLoraConfig(Flux3KleinEditImageConfig, Flux3KleinLoraConfig):
    app_id: ClassVar[str] = "blackforestlabs/flux-3/klein/edit-image/lora"


class Flux3KleinBaseEditImageLoraConfig(Flux3KleinEditImageConfig, Flux3KleinBaseLoraConfig):
    app_id: ClassVar[str] = "blackforestlabs/flux-3/klein/base/edit-image/lora"


class Flux3KleinTextToImageConfig(Flux3KleinCommon):
    app_id: ClassVar[str] = "blackforestlabs/flux-3/klein/text-to-image"
    image_size: Flux3KleinImageSize | Flux3KleinImageSizePreset = Field(
        default="square_hd",
        description=(
            "The size of the generated image. Each side can be 256 to 4096 pixels (native 4K)."
        ),
        json_schema_extra={"x-fal": FLUX3_KLEIN_IMAGE_SIZE_LIMITS, "ui": {"important": True}},
    )
    bounding_boxes: list[Flux3KleinBoundingBox] | None = Field(
        default=None,
        max_length=32,
        description=(
            "Optional layout: draw each described object inside its box. Box edges are "
            "fractions of the image size, with (0, 0) at the top-left. Name boxes in the prompt "
            "by label, e.g. `A red fox <fox> sits under a red umbrella <umbrella>`."
        ),
        json_schema_extra={"ui": {"important": True}},
    )


class Flux3KleinTextToImageLoraConfig(Flux3KleinTextToImageConfig, Flux3KleinLoraConfig):
    app_id: ClassVar[str] = "blackforestlabs/flux-3/klein/text-to-image/lora"


class Flux3KleinBaseTextToImageLoraConfig(Flux3KleinTextToImageConfig, Flux3KleinBaseLoraConfig):
    app_id: ClassVar[str] = "blackforestlabs/flux-3/klein/base/text-to-image/lora"


class Flux3MaxBaseConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = "seed"

    prompt: str = Field(
        ...,
        min_length=1,
        description="The text prompt describing the video you want to generate.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    duration: Flux3FixedDuration = Field(
        default=5,
        description="Duration of the generated video in seconds.",
        json_schema_extra={"ui": {"important": True}},
    )
    resolution: Literal["720p", "1080p", "2K", "4K"] = Field(
        default="720p",
        description=(
            "Resolution of the generated video. `1080p`, `2K` (1440p) and `4K` (2160p) "
            "are upscaled from the 720p generation; exact dimensions depend on the aspect ratio."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    reasoning_level: Literal["low", "high"] = Field(
        default="high",
        description=(
            "How much effort the harness spends reasoning about the given prompt. "
            "Higher reasoning effort means slower generation time."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    aspect_ratio: Flux3AspectRatio = Field(
        default="auto",
        description=(
            "Aspect ratio of the generated video. `auto` uses 16:9 for text prompts "
            "and follows the first image otherwise."
        ),
    )
    generate_audio: bool = Field(
        default=True,
        description="Whether to generate audio for the video.",
    )
    seed: int | None = Field(
        default=None,
        description="The seed to use for the generation. Random when not provided.",
    )


class Flux3MaxImageToVideoConfig(Flux3MaxBaseConfig):
    app_id: ClassVar[str] = "blackforestlabs/flux-3-max/image-to-video"
    prompt: str = Field(
        ...,
        min_length=1,
        description="The text prompt describing how the video unfolds from the image.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    image_url: str = Field(
        ...,
        description="URL of the image the video starts from (PNG, JPEG, or WebP).",
        json_schema_extra={"ui": {"important": True}},
    )
    end_image_url: str | None = Field(
        default=None,
        description=(
            "Optional URL of the image used as the last frame of the video (PNG, JPEG, or WebP)."
        ),
        json_schema_extra={"ui": {"important": True}},
    )


class Flux3MaxKeyframesToVideoConfig(Flux3MaxBaseConfig):
    app_id: ClassVar[str] = "blackforestlabs/flux-3-max/keyframes-to-video"
    prompt: str = Field(
        ...,
        min_length=1,
        description="The text prompt describing how the video moves between keyframes.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    keyframes: list[Flux3Keyframe] = Field(
        ...,
        min_length=1,
        max_length=10,
        description=(
            "Keyframe images pinned to frame positions in the generated video. "
            "Up to 10 keyframes with unique `frame_index` values."
        ),
        json_schema_extra={"ui": {"important": True}},
    )

    @model_validator(mode="after")
    def validate_keyframe_positions(self) -> Self:
        validate_flux_3_keyframe_positions(self.keyframes, self.duration)
        return self


class Flux3MaxTextToVideoConfig(Flux3MaxBaseConfig):
    app_id: ClassVar[str] = "blackforestlabs/flux-3-max/text-to-video"


class Flux3TextToImageConfig(Flux3ImageBaseConfig):
    app_id: ClassVar[str] = "blackforestlabs/flux-3/text-to-image"
    bounding_boxes: list[Flux3KleinBoundingBox] | None = Field(
        default=None,
        max_length=32,
        description=(
            "Optional layout: draw each described object inside its box. Box edges are "
            "fractions of the image size, with (0, 0) at the top-left. Name boxes in the prompt "
            "by label, e.g. `A red fox <fox> sits under a red umbrella <umbrella>`."
        ),
        json_schema_extra={"ui": {"important": True}},
    )


class Flux3TextToVideoConfig(Flux3BaseConfig):
    app_id: ClassVar[str] = "blackforestlabs/flux-3/text-to-video"
    duration: Flux3FlexibleDuration = Field(
        default="auto",
        description=("Duration of the generated video in seconds. `auto` lets the model choose."),
        json_schema_extra={"ui": {"important": True}},
    )


class Flux3TextToVideoDraftConfig(Flux3DraftBaseConfig):
    app_id: ClassVar[str] = "blackforestlabs/flux-3/text-to-video/draft"


class FluxVideoUpscaleConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "blackforestlabs/flux-video-upscale"
    video_url: str = Field(
        ...,
        description=(
            "URL of the MP4 video to upscale. The video must be at most 60 seconds and 50 MB."
        ),
    )
    upscale_factor: float = Field(
        default=2,
        ge=1.5,
        le=5,
        description=(
            "Output scaling factor. Creative (creativity 1) allows up to 5x, Precise "
            "(creativity 0) up to 3x. Output frames are capped at 13.75 megapixels. The source "
            "aspect ratio is preserved."
        ),
    )
    creativity: Literal[0, 1] = Field(
        default=1,
        description=("Use 0 for a source-faithful upscale or 1 for creative detail enhancement."),
    )
    prompt: str | None = Field(
        default=None,
        description=(
            "Optional description used to guide the upscale. Only Precise (creativity 0) uses "
            "it; Creative ignores it."
        ),
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    safety_tolerance: int = Field(
        default=2,
        ge=0,
        le=4,
        description="Moderation strictness. Lower values are stricter.",
    )

    @model_validator(mode="after")
    def limit_precise_upscale(self) -> Self:
        if self.creativity == 0 and self.upscale_factor > 3:
            raise FieldRuleError(
                "{0} is {factor:g}, but it may be at most 3 when {1} is 0. "
                "Set {0} to 3 or less, or set {1} to 1.",
                "upscale_factor",
                "creativity",
                factor=self.upscale_factor,
            )
        return self


class Flux3EditImageConfig(Flux3ImageBaseConfig):
    app_id: ClassVar[str] = "blackforestlabs/flux-3/edit-image"
    bounding_boxes: list[Flux3KleinEditBoundingBox] | None = Field(
        default=None,
        max_length=32,
        description=(
            "Optional layout, with (0, 0) at the top-left of each image: keep, move, resize or "
            "remove objects from the references, or place new ones. Name boxes in the prompt "
            "by label, e.g. `<dragon>`."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    image_urls: list[str] = Field(
        ...,
        min_length=1,
        max_length=10,
        description=(
            "Reference image URLs or data URIs, in image 1 through image 10 order. "
            "Each must be at least 256 pixels per dimension. Oversized images are "
            "automatically downscaled to at most 4 megapixels while preserving aspect ratio. "
            "The first controls auto aspect ratio."
        ),
    )

    @model_validator(mode="after")
    def validate_layout_sources(self) -> Self:
        validate_source_image_indexes(self)
        return self


Flux31ImageResolution = Literal["1k", "2k", "4k"]
Flux31VideoAspectRatio = Literal["auto", "21:9", "2:1", "16:9", "4:3", "1:1", "3:4", "9:16", "9:21"]


class Flux31TextToImageConfig(Flux3TextToImageConfig):
    app_id: ClassVar[str] = "blackforestlabs/flux-3.1/text-to-image"
    resolution: Flux31ImageResolution = Field(default="1k", description="Output resolution tier.")


class Flux31EditImageConfig(Flux3EditImageConfig):
    app_id: ClassVar[str] = "blackforestlabs/flux-3.1/edit-image"
    resolution: Flux31ImageResolution = Field(default="1k", description="Output resolution tier.")


class Flux31TextToVideoConfig(_FluxVideoConfig):
    app_id: ClassVar[str] = "blackforestlabs/flux-3.1/text-to-video"
    aspect_ratio: Flux31VideoAspectRatio = Field(
        default="auto", description="Aspect ratio. Auto chooses based on the prompt and inputs."
    )
    duration: Flux3FlexibleDuration = Field(
        default="auto",
        description="Duration in whole seconds from 5 to 20, or auto to let the model pick.",
        json_schema_extra={"ui": {"important": True}},
    )


class Flux31ImageToVideoConfig(Flux31TextToVideoConfig):
    app_id: ClassVar[str] = "blackforestlabs/flux-3.1/image-to-video"
    image_url: str = Field(
        description="URL or data URI of the opening frame.",
        json_schema_extra={"ui": {"important": True}},
    )


class Flux31ReferenceToVideoConfig(Flux31TextToVideoConfig):
    app_id: ClassVar[str] = "blackforestlabs/flux-3.1/reference-to-video"
    _reference_fields: ClassVar = ("image_urls", "video_urls", "audio_urls")
    _input_choices = (("at_least_one_of", _reference_fields),)

    image_urls: Omittable[list[str]] = Field(
        max_length=8,
        description="Reference images, named image 1, image 2, and so on in the prompt.",
        json_schema_extra={"ui": {"important": True}},
    )
    video_urls: Omittable[list[str]] = Field(
        max_length=8,
        description="Reference clips for editing or motion, named video 1, video 2, and so on.",
        json_schema_extra={"ui": {"important": True}},
    )
    audio_urls: Omittable[list[str]] = Field(
        max_length=8,
        description="Reference audio clips, named audio 1, audio 2, and so on.",
        json_schema_extra={"ui": {"important": True}},
    )

    @model_validator(mode="after")
    def validate_reference_count(self) -> Self:
        if not (self.image_urls or self.video_urls or self.audio_urls):
            raise FieldRuleError.one_of(*self._reference_fields)
        limit_total(self, 8, *self._reference_fields, unit="references")
        return self
