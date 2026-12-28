"""Minimax parameters migrated from falx model definitions (00425e8)."""

from __future__ import annotations

import re
from typing import Annotated, ClassVar, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from gevanni.core.errors import FieldRuleError
from gevanni.core.inputs import FileURLFields
from gevanni.core.providers._fal_models import (
    FalModel,
    FalParameterFields,
    Omittable,
    limit_image_size,
    limit_total,
)

# The modes fal's backend listed in its 422 for an unknown mode (called directly on 2026-12-10).
MinimaxH3PromptExpansionMode = Literal["disabled", "fast", "balanced", "quality"]
MinimaxH3MaxPromptExpansionMode = Literal["disabled", "fast", "balanced", "quality", "perl"]


def require_target_audio_duration(model: FalModel) -> None:
    if model.target_audio_url is not None and model.duration < 2:
        raise FieldRuleError(
            "{0} must be at least 2 seconds when {1} is set, but it is {duration}. "
            "Set {0} to 2 or more, or leave {1} empty.",
            "duration",
            "target_audio_url",
            duration=model.duration,
        )


class MinimaxH3BaseConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = "seed"

    prompt: str = Field(
        ...,
        min_length=1,
        max_length=50_000,
        description="Text prompt for video generation",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    duration: int = Field(
        default=5,
        ge=5,
        le=15,
        description="The duration of the video in seconds.",
        json_schema_extra={"ui": {"important": True}},
    )
    resolution: Literal["480P", "768P", "2K", "4K"] = Field(
        default="2K",
        description=(
            "The resolution of the generated video. 480P and 768P are native "
            "generation modes; 2K and 4K upscale a 768P base result."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    seed: int | None = Field(
        default=None,
        description="Random seed. A random seed is selected when omitted.",
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="If set to true, the safety checker will be enabled.",
    )
    sync_mode: bool = Field(
        default=False,
        description="Return the generated video as base64 instead of a CDN URL.",
    )
    prompt_expansion_mode: MinimaxH3PromptExpansionMode | None = Field(
        default="balanced",
        description=(
            "How much effort to spend rewriting the prompt before generation. "
            "'disabled' skips prompt expansion. 'fast' returns in about a second. "
            "'balanced' picks per request. 'quality' spends up to ~30s on a richer prompt."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    target_audio_url: Annotated[str, Field(min_length=1, pattern=r"\S")] | None = Field(
        default=None,
        description=(
            "Optional URL of an audio clip at least 2 seconds long (maximum 15 MB) "
            "to pin to the generated soundtrack. Longer clips are trimmed to the "
            "generated video's length, keeping the beginning. The original audio "
            "replaces the output soundtrack, padded with silence if shorter than "
            "the video, without changing playback speed. Exceptionally high sample "
            "rates may be resampled to 96 kHz. Accepts an HTTP(S) URL or a base64 data URI."
        ),
    )


class MinimaxH3ReferenceBaseConfig(MinimaxH3BaseConfig):
    prompt: str = Field(
        ...,
        min_length=1,
        max_length=50_000,
        description=(
            "Text prompt for video generation. Refer to reference assets by their "
            "modality and order in the reference lists: Image 1, Image 2, Video 1, "
            "Audio 1, and so on."
        ),
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    aspect_ratio: Literal["adaptive", "21:9", "16:9", "4:3", "1:1", "3:4", "9:16"] = Field(
        default="adaptive",
        description="The aspect ratio of the generated video.",
        json_schema_extra={"ui": {"important": True}},
    )
    reference_image_urls: list[str] = Field(
        default_factory=list,
        max_length=9,
        description=(
            "URLs of subject/style reference images, referenced in the prompt as Image "
            "1, Image 2, and so on. Reference images, videos, and audio clips must add "
            "up to at most 12 files."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    reference_video_urls: list[str] = Field(
        default_factory=list,
        max_length=3,
        description=(
            "URLs of motion/reference video clips (2-15 seconds each, combined duration "
            "at most 15 seconds), referenced in the prompt as Video 1, Video 2, and so "
            "on. Reference images, videos, and audio clips must add up to at most 12 files."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    reference_audio_urls: list[str] = Field(
        default_factory=list,
        max_length=3,
        description=(
            "URLs of reference audio clips (2-15 seconds each, combined duration at "
            "most 15 seconds), referenced in the prompt as Audio 1, Audio 2, and so on. "
            "Images, videos, and audio can be provided individually or together. "
            "Reference images, videos, and audio clips must add up to at most 12 files."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    target_audio_url: Annotated[str, Field(min_length=1, pattern=r"\S")] | None = Field(
        default=None,
        description=(
            "Optional URL of an audio clip at least 2 seconds long (maximum 15 MB) "
            "to pin to the generated soundtrack. Cannot be combined with reference "
            "audio. Longer clips are trimmed to the generated video's length, keeping "
            "the beginning; shorter clips are padded with silence. The clip is "
            "resampled to 32 kHz stereo and replaces the output soundtrack without "
            "changing playback speed. Accepts an HTTP(S) URL or a base64 data URI."
        ),
    )

    @model_validator(mode="after")
    def validate_reference_file_constraints(self) -> Self:
        limit_total(
            self, 12, "reference_image_urls", "reference_video_urls", "reference_audio_urls"
        )
        if self.target_audio_url is not None and self.reference_audio_urls:
            raise FieldRuleError.conflict("target_audio_url", "reference_audio_urls")
        return self


MinimaxH3ImageSizePreset = Literal[
    "square_hd",
    "square",
    "portrait_4_3",
    "portrait_16_9",
    "landscape_4_3",
    "landscape_16_9",
]


class MinimaxH3ImageSize(BaseModel):
    model_config = ConfigDict(extra="forbid")

    width: int = Field(
        default=1024,
        ge=468,
        le=7745,
        description="The width of the generated image.",
    )
    height: int = Field(
        default=1024,
        ge=468,
        le=7745,
        description="The height of the generated image.",
    )


class H3ImageLoraInput(FalParameterFields):
    """A MiniMax H3-Image LoRA adapter."""

    path: str = Field(
        ...,
        description=(
            "HTTPS URL or HuggingFace repo id (owner/repo) of the LoRA safetensors file, "
            "at most 2.5 GB. Keys are `diffusion_model.<module>.lora_A.weight` / "
            "`.lora_B.weight` for the `attn.qkv_proj`, `attn.out_proj`, `mlp.fc1` and "
            "`mlp.fc2` projections of `blocks.0`-`blocks.49` and "
            "`token_refiner.blocks.0`-`1`, and optionally `condition_proj`, "
            "`video_patch_proj` and `final_layer.video_out`, as the MiniMax H3-Image "
            "trainer and ai-toolkit export."
        ),
    )
    weight_name: str | None = Field(
        default=None,
        description=(
            "Name of the LoRA weight file. Only used when `path` is a HuggingFace "
            "repo and it holds more than one LoRA."
        ),
    )
    scale: float = Field(
        default=1,
        ge=0,
        le=4,
        description="Strength of the LoRA (0.0 to 4.0).",
    )


_H3_IMAGE_SMALL_PRESETS = {
    "square": "512x512",
    "portrait_16_9": "576x1024",
    "landscape_16_9": "1024x576",
}


class MinimaxH3ImageCommon(FalModel):
    """Shared image parameters for MiniMax H3-Image endpoints."""

    output_modalities = ("image",)
    prompt: str = Field(
        ...,
        min_length=1,
        max_length=32_000,
        description=(
            "The prompt to generate an image from. With prompt expansion on, it is "
            "rewritten into the long, complete description the model works best "
            "with; with it off, it is used verbatim."
        ),
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    image_size: MinimaxH3ImageSize | MinimaxH3ImageSizePreset = Field(
        default=MinimaxH3ImageSize(width=2048, height=2048),
        description=(
            "The exact output size. Output area must be 655360 to 20000000 pixels, "
            "inclusive, with aspect ratio between 1:3 and 3:1, inclusive."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    num_images: int = Field(
        default=1,
        ge=1,
        le=10,
        description="The number of images to generate, all from one expanded prompt.",
    )
    output_format: Literal["jpeg", "png", "webp", "jpg"] = Field(
        default="png",
        description="The format of the generated image.",
    )
    sync_mode: bool = Field(
        default=False,
        description=(
            "If `True`, the media will be returned as a data URI and the output data "
            "won't be available in the request history."
        ),
    )

    @model_validator(mode="after")
    def validate_custom_image_size(self) -> Self:
        # fal's backend refused these presets with a 422, "Got <size>" (2026-12-10).
        small = isinstance(self.image_size, str) and _H3_IMAGE_SMALL_PRESETS.get(self.image_size)
        if small:
            raise FieldRuleError(
                '{0} "{preset}" is {size} pixels, below the 655360 pixels this model needs. '
                "Choose another preset, such as square_hd, or give a width and height.",
                "image_size",
                preset=self.image_size,
                size=small,
            )
        limit_image_size(self, min_area=655360, max_area=20000000, max_ratio=3)
        return self


class MinimaxH3ImageLoraCommon(FalModel):
    """LoRA parameters supported by standard MiniMax H3-Image endpoints."""

    loras: Omittable[list[H3ImageLoraInput]] = Field(
        max_length=4,
        description=(
            "Up to 4 LoRA adapters to apply. Requests with LoRAs bill a surcharge. "
            "With prompt expansion on, trigger words named in a LoRA's safetensors "
            "metadata (`trigger_phrase`, `modelspec.trigger_phrase` or kohya/ai-toolkit "
            "tags) are kept in the expanded prompt and never drawn as text. Keep each "
            "LoRA's trigger words in your prompt too: it follows the expanded one, "
            "unless together they exceed 32000 characters. A bare trigger word in your "
            "prompt is sent as `<trigger> style` so it is not drawn as text; quote it "
            "to have it drawn."
        ),
    )


class MinimaxH3ImageTextToImageCommon(MinimaxH3ImageCommon):
    enable_prompt_expansion: bool = Field(
        default=True,
        description=(
            "Rewrite the prompt with a language model into a detailed image "
            "description before generation. If expansion fails, the request fails "
            "instead of generating from the unexpanded prompt."
        ),
    )


class MinimaxH3ImageTextToImageConfig(MinimaxH3ImageTextToImageCommon, MinimaxH3ImageLoraCommon):
    app_id: ClassVar[str] = "minimax/h3-image/text-to-image"


class MinimaxH3ImageHighspeedTextToImageConfig(MinimaxH3ImageTextToImageCommon):
    app_id: ClassVar[str] = "minimax/h3-image/highspeed/text-to-image"


class MinimaxH3ImageEditCommon(MinimaxH3ImageCommon):
    prompt: str = Field(
        ...,
        min_length=1,
        max_length=32_000,
        description=(
            "The edit to make. Refer to the input images as Image 1, Image 2, ... "
            "in `image_urls` order."
        ),
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    image_size: MinimaxH3ImageSize | MinimaxH3ImageSizePreset | Literal["auto"] = Field(
        default="auto",
        description=(
            "The size of the generated image. Output area must be 655360 to 20000000 "
            "pixels, inclusive, with aspect ratio between 1:3 and 3:1, inclusive. "
            "`auto` keeps the first image's aspect ratio, limited to 1:3..3:1, "
            "within a 2048x2048 area."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    image_urls: list[str] = Field(
        ...,
        min_length=1,
        max_length=16,
        description=(
            "The images to edit or compose, at most 16, in the order the prompt cites "
            "them. Each side must be 128 to 8192 pixels."
        ),
        json_schema_extra={"ui": {"important": True}},
    )


class MinimaxH3ImageEditConfig(MinimaxH3ImageEditCommon, MinimaxH3ImageLoraCommon):
    app_id: ClassVar[str] = "minimax/h3-image/edit"


class MinimaxH3ImageHighspeedEditConfig(MinimaxH3ImageEditCommon):
    app_id: ClassVar[str] = "minimax/h3-image/highspeed/edit"


class MinimaxH3ImageToVideoConfig(MinimaxH3BaseConfig):
    app_id: ClassVar[str] = "minimax/h3/image-to-video"
    image_url: str | None = Field(
        default=None,
        description=(
            "Optional URL of the image to use as the first frame. When provided, the "
            "output canvas follows this image. If only end_image_url is provided, the "
            "canvas follows that last frame instead. If both images are omitted, the "
            "request is handled as text-to-video (16:9 by default)."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    end_image_url: str | None = Field(
        default=None,
        description=(
            "Optional URL of the image to use as the last frame. It may be provided "
            "alone for end-only keyframe generation; in that case the output canvas "
            "follows this image."
        ),
        json_schema_extra={"ui": {"important": True}},
    )


class MinimaxH3ReferenceToVideoConfig(MinimaxH3ReferenceBaseConfig):
    app_id: ClassVar[str] = "minimax/h3/reference-to-video"


class MinimaxH3TextToVideoConfig(MinimaxH3BaseConfig):
    app_id: ClassVar[str] = "minimax/h3/text-to-video"
    aspect_ratio: Literal["21:9", "16:9", "4:3", "1:1", "3:4", "9:16"] = Field(
        default="16:9",
        description="The aspect ratio of the generated video.",
        json_schema_extra={"ui": {"important": True}},
    )


class H3LoraInput(FalParameterFields):
    """One LoRA adapter applied to H3 video generation."""

    path: str = Field(
        ...,
        description="URL or HuggingFace repo id (owner/repo) of the LoRA weights.",
    )
    scale: float = Field(
        default=1,
        ge=0,
        le=4,
        description="Strength of the LoRA (0.0 to 4.0).",
    )
    weight_name: str | None = Field(
        default=None,
        description=(
            "Name of the LoRA weight file. Only used when `path` is a HuggingFace "
            "repo and it holds more than one LoRA."
        ),
    )


H3Loras = Annotated[
    list[H3LoraInput],
    Field(
        min_length=1,
        max_length=3,
        description="List of LoRA adapters to apply to the transformer.",
    ),
]


class MinimaxH3TextToVideoLoraConfig(MinimaxH3TextToVideoConfig):
    app_id: ClassVar[str] = "minimax/h3/text-to-video/lora"
    loras: H3Loras


class MinimaxH3ImageToVideoLoraConfig(MinimaxH3ImageToVideoConfig):
    app_id: ClassVar[str] = "minimax/h3/image-to-video/lora"
    loras: H3Loras
    aspect_ratio: Literal["adaptive", "21:9", "16:9", "4:3", "1:1", "3:4", "9:16"] = Field(
        default="adaptive",
        description=(
            "The aspect ratio of the generated video. 'adaptive' follows the input "
            "image; a fixed ratio center-crops the keyframes to fit. Without "
            "keyframes, 'adaptive' generates 16:9."
        ),
        json_schema_extra={"ui": {"important": True}},
    )


class MinimaxH3ReferenceToVideoLoraConfig(MinimaxH3ReferenceToVideoConfig):
    app_id: ClassVar[str] = "minimax/h3/reference-to-video/lora"
    loras: H3Loras


class MinimaxH3Max3dToVideoConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "minimax/h3-max/3d-to-video"
    video_url: str = Field(
        ...,
        description="Blender video, up to 15 seconds and 32 shots, at a public HTTPS URL.",
        json_schema_extra={"ui": {"important": True}},
    )
    prompt: str | None = Field(
        default=None,
        max_length=2000,
        description=(
            "Optional clarification of what your proxies represent or how they "
            "move, for example: 'The moving block represents a running person.' "
            "Camera, trajectories, timing and object count remain defined by the video."
        ),
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    reference_image_urls: list[str] = Field(
        default_factory=list,
        max_length=8,
        description=(
            "Optional environment, subject, interior or detail references. When "
            "supplied, uses these images directly without visual planning or "
            "generating new images; Scene Intent is optional. Without references, "
            "automatically creates appearance references within your new-image "
            "limit. Camera and movement always come from the video."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    max_generated_reference_images: int = Field(
        default=2,
        ge=1,
        le=8,
        description=(
            "Maximum NEW images to generate when no reference images are supplied. "
            "Ignored when reference images are supplied. Uses fewer when enough "
            "views are covered. Uncovered shots stay in the video."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    resolution: Literal["480P", "768P", "1080P"] = Field(
        default="768P",
        description="Output quality. Duration is taken automatically from the video.",
        json_schema_extra={"ui": {"important": True}},
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="Authorized callers may set false to request relaxed screening.",
    )


DEFAULT_H3_MAX_CAMERA_PROMPT = (
    "The same elements in the reference are rigid. Preserve every element exactly. "
    "The entire scene is frozen. Only the camera moves. no scene motion only camera motion"
)


class H3MaxCameraKeyframe(FalParameterFields):
    """One camera pose at a normalized point in the generated clip."""

    time: float = Field(
        ...,
        ge=0,
        le=1,
        description="Normalized video time, from 0 at the start to 1 at the end.",
    )
    azimuth: float = Field(
        ...,
        description="Horizontal camera angle around the subject, in degrees.",
    )
    elevation: float = Field(
        ...,
        ge=-90,
        le=90,
        description="Vertical camera angle around the subject, in degrees.",
    )
    distance: float = Field(
        ...,
        gt=0,
        description="Camera distance from the subject in normalized scene units.",
    )


class H3MaxCameraPoses(FalParameterFields):
    """Per-frame camera-to-world matrices, e.g. Blender matrix_world."""

    convention: Literal["blender", "opencv"] = Field(
        ...,
        description=(
            "Camera axes of the matrices: blender (looks down -Z, Y up) or opencv "
            "(looks down +Z, Y down). The world frame does not matter."
        ),
    )
    c2w: list[
        Annotated[
            list[Annotated[list[float], Field(min_length=4, max_length=4)]],
            Field(min_length=4, max_length=4),
        ]
    ] = Field(
        ...,
        min_length=2,
        max_length=2048,
        description="One 4x4 row-major camera-to-world matrix per frame.",
    )


class MinimaxH3MaxCameraControlsConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = "seed"

    app_id: ClassVar[str] = "minimax/h3-max/camera-controls"
    prompt: str = Field(
        default=DEFAULT_H3_MAX_CAMERA_PROMPT,
        max_length=50_000,
        description=(
            "Text prompt for video generation. When omitted or blank, defaults to "
            "preserving the frozen reference scene while only the camera moves."
        ),
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    duration: float = Field(
        default=5,
        ge=0.92,
        le=15,
        description=(
            "Video length in seconds. The output can run up to about 0.7 s longer than requested."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    resolution: Literal["480P", "768P", "1080P"] = Field(
        default="480P",
        description=(
            "The native generation resolution, or 1080P latent refinement from a "
            "native 768P source."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    seed: int | None = Field(
        default=None,
        description="Random seed. A random seed is selected when omitted.",
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="If set to true, the safety checker will be enabled.",
    )
    sync_mode: bool = Field(
        default=False,
        description="Return the generated video as base64 instead of a CDN URL.",
    )
    prompt_expansion_mode: MinimaxH3MaxPromptExpansionMode = Field(
        default="balanced",
        description=(
            "How much effort to spend rewriting the prompt before generation. "
            "'disabled' skips prompt expansion. 'balanced' returns in about a second. "
            "'quality' spends up to ~30s on a richer prompt."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    image_url: str = Field(
        ...,
        min_length=1,
        description="URL of the image to use as the first frame.",
        json_schema_extra={"ui": {"important": True}},
    )
    camera_trajectory: Omittable[list[H3MaxCameraKeyframe]] = Field(
        min_length=2,
        max_length=12,
        description=(
            "Ordered camera keyframes. The first pose is held before its time and the "
            "final pose is held for the remainder of the video. Signed full turns are "
            "preserved, with at most 32 turns of total azimuth travel."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    free_camera_preset: (
        Literal[
            "truck_right",
            "truck_left",
            "pedestal_up",
            "pedestal_down",
            "dolly_in",
            "dolly_out",
            "pan_right",
            "pan_left",
            "tilt_up",
            "tilt_down",
            "roll_right",
            "roll_left",
            "s_curve_forward",
        ]
        | None
    ) = Field(
        default=None,
        description=(
            "A fixed free-camera move. Truck, pedestal, and dolly slide the camera; "
            "pan, tilt, and roll turn it in place. The path is not editable. When "
            "this is set, camera_trajectory is ignored. Each move is one "
            "training-scale step: one near-depth unit, 30 degrees of pan, or 20 "
            "degrees of tilt or roll."
        ),
    )
    camera_poses: H3MaxCameraPoses | None = Field(
        default=None,
        description=(
            "Your own camera path, one pose per frame, e.g. sampled from a Blender "
            "camera. Poses span the whole clip evenly; only motion relative to the "
            "first pose is used. The first pose should be the camera that took "
            "image_url. When set, camera_trajectory and free_camera_preset are ignored."
        ),
    )
    camera_poses_scale: float = Field(
        default=1,
        gt=0,
        le=10000,
        description=(
            "Multiplier on imported camera translations. One model unit is the "
            "depth of the nearest scene content in the first frame, so a Blender "
            "scene whose nearest object is 5 m away needs 0.2."
        ),
    )

    @model_validator(mode="after")
    def validate_azimuth_travel(self) -> Self:
        keyframes = self.camera_trajectory or []
        degrees = sum(
            abs(after.azimuth - before.azimuth)
            for before, after in zip(keyframes, keyframes[1:], strict=False)
        )
        if degrees > 32 * 360:
            raise FieldRuleError(
                "The azimuth in {0} travels {turns:g} turns, but it may travel at most 32 turns "
                "in all. Bring the azimuth values in {0} closer together.",
                "camera_trajectory",
                turns=degrees / 360,
            )
        return self


class MinimaxH3MaxExtendVideoConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = "seed"

    app_id: ClassVar[str] = "minimax/h3-max/extend-video"
    video_url: str = Field(
        ...,
        min_length=1,
        description=(
            "URL of the video to extend. Must be 1.625 s to 60 s long, up to 50 MB, "
            "aspect ratio between 0.4 and 2.5."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    prompt: str = Field(
        ...,
        min_length=1,
        max_length=50_000,
        description="What happens next. Describe the continuation, not the source.",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    reference_audio_urls: list[str] = Field(
        default_factory=list,
        max_length=3,
        description=(
            "Optional audio references for the continuation (2–15 seconds each, "
            "15 seconds combined). The full extended video retains its original "
            "source soundtrack, and its ending still conditions the transition. "
            "These clips guide the newly generated audio instead of using that "
            "soundtrack as an audio reference. Assign each clip a role in the prompt, "
            "such as 'Audio 1 for the voice' and 'Audio 2 for background music'."
        ),
    )
    enable_prompt_expansion: bool = Field(
        default=True,
        description=(
            "Automatically enhance the prompt using the source video to help keep "
            "the continuation consistent. May increase processing time."
        ),
    )
    duration: float = Field(
        default=5,
        ge=0.71,
        le=15,
        description=(
            "Seconds of new footage to add. The continuation clip also includes "
            "1.625 seconds from the source's ending and may be longer because of "
            "frame rounding."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    resolution: Literal["480P", "768P", "1080P", "2K"] = Field(
        default="768P",
        description="Output video resolution.",
        json_schema_extra={"ui": {"important": True}},
    )
    aspect_ratio: Literal["auto", "21:9", "16:9", "4:3", "1:1", "3:4", "9:16"] = Field(
        default="auto",
        description=(
            "Output aspect ratio. 'auto' follows the source video. Other values "
            "crop the video to fit the selected ratio."
        ),
    )
    seed: int | None = Field(
        default=None,
        description="Seed for the continuation. Random when omitted.",
    )
    output: Literal["extended", "continuation"] = Field(
        default="extended",
        description=(
            "'extended' returns the source and new footage as one video. "
            "'continuation' returns a clip that starts with a 1.625-second repeat "
            "of the source's ending, then shows the new footage."
        ),
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="Moderate the source video and the prompt.",
    )


class MinimaxH3MaxTurboImageToVideoConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = "seed"

    app_id: ClassVar[str] = "minimax/h3-max-turbo/image-to-video"
    prompt: str = Field(
        ...,
        min_length=1,
        max_length=50_000,
        description="Text prompt for video generation",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    duration: float = Field(
        default=5,
        ge=0.92,
        le=15,
        description=(
            "Video length in seconds. The output can run up to about 0.7 s longer "
            "than requested. Use at least 2 s with target_audio_url."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    resolution: Literal["480P", "768P", "1080P"] = Field(
        default="768P",
        description=(
            "The native generation resolution, or 1080P latent refinement from a "
            "native 768P source."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    seed: int | None = Field(
        default=None,
        description="Random seed. A random seed is selected when omitted.",
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="If set to true, the safety checker will be enabled.",
    )
    sync_mode: bool = Field(
        default=False,
        description="Return the generated video as base64 instead of a CDN URL.",
    )
    prompt_expansion_mode: MinimaxH3MaxPromptExpansionMode = Field(
        default="balanced",
        description=(
            "How much effort to spend rewriting the prompt before generation. "
            "'disabled' skips prompt expansion. 'balanced' returns in about a second. "
            "'quality' spends up to ~30s on a richer prompt."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    image_url: str | None = Field(
        default=None,
        description=(
            "Optional URL of the image to use as the first frame. When provided, the "
            "output canvas follows this image. If only end_image_url is provided, the "
            "canvas follows that last frame instead. If both images are omitted, the "
            "request is handled as text-to-video (16:9 by default)."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    end_image_url: str | None = Field(
        default=None,
        description=(
            "Optional URL of the image to use as the last frame. It may be provided "
            "alone for end-only keyframe generation; in that case the output canvas "
            "follows this image."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    target_audio_url: Annotated[str, Field(min_length=1, pattern=r"\S")] | None = Field(
        default=None,
        description=(
            "Optional URL of an audio clip at least 2 seconds long (maximum 15 MB) "
            "to pin to the generated soundtrack. Longer clips are trimmed to the "
            "generated video's length, keeping the beginning. The original audio "
            "replaces the output soundtrack, padded with silence if shorter than "
            "the video, without changing playback speed. Exceptionally high sample "
            "rates may be resampled to 96 kHz. Accepts an HTTP(S) URL or a base64 data URI."
        ),
    )

    @model_validator(mode="after")
    def validate_target_audio_duration(self) -> Self:
        require_target_audio_duration(self)
        return self


class MinimaxH3MaxImageToVideoConfig(MinimaxH3MaxTurboImageToVideoConfig):
    app_id: ClassVar[str] = "minimax/h3-max/image-to-video"


class MinimaxH3MaxInsertVideoConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = "seed"

    app_id: ClassVar[str] = "minimax/h3-max/insert-video"
    video_url: str = Field(..., min_length=1)
    prompt: str | None = Field(
        default=None,
        min_length=1,
        max_length=50_000,
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    reference_image_urls: list[str] = Field(
        default_factory=list,
        max_length=9,
        json_schema_extra={"ui": {"important": True}},
    )
    reference_video_urls: list[str] = Field(
        default_factory=list,
        max_length=3,
        json_schema_extra={"ui": {"important": True}},
    )
    start_time: float = Field(..., ge=1.625, le=60)
    resume_time: float = Field(..., gt=1.625, le=60)
    duration: float = Field(default=5, ge=5, le=13)
    resolution: Literal["480p", "768p"] = Field(default="768p")
    seed: int | None = Field(default=None, ge=0, le=2_147_483_647)
    enable_prompt_expansion: bool = Field(default=True)
    color_match: bool = Field(default=True)


class MinimaxH3MaxLipSyncImageToVideoConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = "seed"

    app_id: ClassVar[str] = "minimax/h3-max/lip-sync/image-to-video"
    image_url: str = Field(
        ...,
        description="Image to animate. The aspect ratio must be between 0.4 and 2.5.",
        json_schema_extra={"ui": {"important": True}},
    )
    audio_url: str = Field(
        ...,
        description=(
            "Audio to synchronize the mouth movements to, at least 5 seconds long. "
            "Supports up to 15 minutes. The output video matches the supplied "
            "audio duration."
        ),
    )
    resolution: Literal["480P", "768P", "1080P", "2K"] = Field(
        default="768P",
        description="Output resolution. Uses the supported aspect ratio nearest the image.",
        json_schema_extra={"ui": {"important": True}},
    )
    enable_transcription: bool = Field(
        default=True,
        description=(
            "Transcribe the supplied audio to guide lip synchronization. Turn this "
            "off if the audio has a lot of non-word sound, such as music, singing, "
            "laughter or noise, which the transcript may turn into words that were "
            "never spoken."
        ),
    )
    seed: int | None = Field(
        default=None,
        ge=0,
        le=2_147_483_647,
        description="Random seed; selected randomly if omitted.",
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="Enable content safety checks.",
    )


class MinimaxH3MaxRecastConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = "seed"

    app_id: ClassVar[str] = "minimax/h3-max/recast"
    video_url: str = Field(
        ...,
        description=(
            "The source video, 5 to 30 seconds long, with no single shot longer than 15 seconds."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    reference_image_urls: list[str] = Field(
        ...,
        min_length=1,
        max_length=4,
        description=(
            "One photo per new person. By default they replace the main people "
            "in the video from left to right, each in every shot they appear in."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    prompt: str | None = Field(
        default=None,
        max_length=2000,
        description="Optional: who becomes whom, or what else to keep or change.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    resolution: Literal["768P", "1080P"] = Field(default="1080P")
    seed: int | None = Field(
        default=None,
        ge=0,
        description="Random seed. Leave empty for a random one.",
    )
    enhance_realism: bool = Field(
        default=False,
        description=(
            "More natural skin textures and better blending of the new people "
            "into the scene. Off unless set."
        ),
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="Authorized callers may set false to request relaxed screening.",
    )


class H3MaxTurboReferenceCondition(FileURLFields):
    """One ordered reference media condition."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["image", "video", "audio"] = Field(
        ...,
        description="Reference modality. Cross-modality list order is semantic.",
    )
    url: str = Field(
        ...,
        min_length=1,
        description="URL of the reference media.",
        json_schema_extra={"ui": {"media": ["image", "video", "audio"]}},
    )


class MinimaxH3MaxTurboReferenceToVideoConfig(MinimaxH3ReferenceBaseConfig):
    app_id: ClassVar[str] = "minimax/h3-max-turbo/reference-to-video"
    duration: float = Field(
        default=5,
        ge=0.92,
        le=15,
        description=(
            "Video length in seconds. The output can run up to about 0.7 s longer "
            "than requested. Use at least 2 s with target_audio_url."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    resolution: Literal["480P", "768P", "1080P"] = Field(
        default="768P",
        description=(
            "The native generation resolution, or 1080P latent refinement from a "
            "native 768P source."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    prompt_expansion_mode: MinimaxH3MaxPromptExpansionMode = Field(
        default="balanced",
        description=(
            "How much effort to spend rewriting the prompt before generation. "
            "'disabled' skips prompt expansion. 'balanced' returns in about a second. "
            "'quality' spends up to ~30s on a richer prompt."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    reference_conditions: list[H3MaxTurboReferenceCondition] = Field(
        default_factory=list,
        max_length=12,
        description=(
            "Ordered reference list; cross-modality order is semantic and is "
            "preserved end-to-end. Do not combine with reference_*_urls."
        ),
    )

    @model_validator(mode="after")
    def validate_ordered_reference_constraints(self) -> Self:
        if self.reference_conditions:
            for references in (
                "reference_image_urls",
                "reference_video_urls",
                "reference_audio_urls",
            ):
                if getattr(self, references):
                    raise FieldRuleError.conflict("reference_conditions", references)
        if self.target_audio_url is not None:
            for index, reference in enumerate(self.reference_conditions):
                if reference.type == "audio":
                    raise FieldRuleError(
                        "{0} cannot be combined with {1}, an audio reference. "
                        "Leave {0} empty, or remove {1}.",
                        "target_audio_url",
                        ("reference_conditions", index),
                    )
        require_target_audio_duration(self)
        return self


class MinimaxH3MaxReferenceToVideoConfig(MinimaxH3MaxTurboReferenceToVideoConfig):
    app_id: ClassVar[str] = "minimax/h3-max/reference-to-video"
    _reference_fields: ClassVar = (
        "reference_image_urls",
        "reference_video_urls",
        "reference_audio_urls",
        "reference_conditions",
    )
    _input_choices = (("at_least_one_of", _reference_fields),)

    image_url: Annotated[str, Field(min_length=1)] | None = Field(
        default=None,
        description=(
            "Optional URL of the image to use as the first frame. The video opens "
            "exactly on this image while the references keep the subjects consistent; "
            "the output canvas follows this image."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    end_image_url: Annotated[str, Field(min_length=1)] | None = Field(
        default=None,
        description=(
            "Optional URL of the image to use as the last frame. "
            "The video ends exactly on this image."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    middle_image_url: Annotated[str, Field(min_length=1)] | None = Field(
        default=None,
        description=(
            "Optional image to guide the video at middle_frame_time. Requires start "
            "and end images and native 480P or 768P resolution."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    middle_frame_time: Annotated[float, Field(gt=0, lt=15)] | None = Field(
        default=None,
        description=(
            "Target time for the middle image, in seconds from the start. Rounded "
            "to the nearest frame at 24 fps; it must fall strictly between the first "
            "and last frames of the requested duration. Requires middle_image_url."
        ),
        json_schema_extra={"ui": {"important": True}},
    )

    @model_validator(mode="after")
    def validate_middle_keyframe(self) -> Self:
        # fal's backend refused both of these with a 422 (called directly on 2026-12-10).
        if not any(getattr(self, field) for field in self._reference_fields):
            raise FieldRuleError(
                "{0}, {1}, {2} or {3} needs a value, because this model generates from references. "
                "Write a value in one of them.",
                *self._reference_fields,
            )
        if self.middle_frame_time is not None:
            frame = int(self.middle_frame_time * 24 + 0.5)
            if not 0 < frame < self.duration * 24:
                raise FieldRuleError(
                    "{0} {time:g} rounds to frame {frame} at 24 fps, but it must round to a frame "
                    "strictly inside {1} ({duration:g} seconds). Change {0} or {1}.",
                    "middle_frame_time",
                    "duration",
                    time=self.middle_frame_time,
                    frame=frame,
                    duration=self.duration,
                )
        if self.middle_frame_time is not None and self.middle_image_url is None:
            if (
                self.image_url is None
                or self.end_image_url is None
                or self.resolution not in {"480P", "768P"}
            ):
                raise FieldRuleError(
                    '{0} requires {1}. Supply {1} with {2} and {3} at {4} "480P" or "768P", '
                    "or leave {0} empty.",
                    "middle_frame_time",
                    "middle_image_url",
                    "image_url",
                    "end_image_url",
                    "resolution",
                )
            raise FieldRuleError.requires("middle_frame_time", "middle_image_url")
        if self.middle_image_url is not None:
            if self.image_url is None or self.end_image_url is None:
                raise FieldRuleError(
                    "{0} requires {1} and {2}. Write values in {1} and {2}, or leave {0} empty.",
                    "middle_image_url",
                    "image_url",
                    "end_image_url",
                )
            if self.resolution not in {"480P", "768P"}:
                raise FieldRuleError(
                    '{0} requires {1} "480P" or "768P", but {1} is "{resolution}". '
                    'Set {1} to "480P" or "768P", or leave {0} empty.',
                    "middle_image_url",
                    "resolution",
                    resolution=self.resolution,
                )
        return self


class MinimaxH3MaxReframeVideoConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = "seed"

    app_id: ClassVar[str] = "minimax/h3-max/reframe-video"
    prompt: str = Field(
        default="",
        max_length=50_000,
        description=(
            "Optional guidance for the new surroundings. Expansion captions "
            "the source automatically."
        ),
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    video_url: str = Field(
        ...,
        description=(
            "Source video, 0.25 to 300 seconds; fitted onto the target canvas "
            "with its timeline and audio preserved."
        ),
    )
    aspect_ratio: Literal["16:9", "9:16", "1:1", "4:3", "3:4", "21:9", "9:21"] = Field(
        default="16:9",
        description=(
            "Target canvas aspect ratio; the source is contain-fitted and the rest is outpainted."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    resolution: Literal["480p", "768p", "1080p"] = Field(
        default="768p",
        description=(
            "Target canvas resolution profile. 1080p uses learned latent "
            "upscaling from a native 768p reframe."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    seed: int | None = Field(default=None, ge=0, le=4_294_967_295)
    enable_safety_checker: bool = Field(default=True)


class MinimaxH3MaxRelightConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = "seed"

    app_id: ClassVar[str] = "minimax/h3-max/relight"
    video_url: str = Field(
        ...,
        min_length=1,
        description=(
            "Source video up to 15 seconds long. Converted to constant 24 fps and "
            "trimmed at the end to the closest 17n+5 frame count, with at least "
            "56 frames (about 2.33 seconds) remaining. The output matches this "
            "prepared video's frame count and duration."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    reference_image_url: str = Field(
        ...,
        min_length=1,
        description="Sphere render showing the target lighting.",
        json_schema_extra={"ui": {"important": True}},
    )
    resolution: Literal["480P", "768P", "1080P", "2K"] = Field(
        default="768P",
        description=(
            "Output video resolution. 480P and 768P generate natively; 1080P and "
            "2K (1440p) use latent upscaling and refinement from 768P."
        ),
    )
    aspect_ratio: Literal["adaptive", "21:9", "16:9", "4:3", "1:1", "3:4", "9:16"] = Field(
        default="16:9",
        description="Output video aspect ratio.",
    )
    seed: int | None = Field(
        default=None,
        description="Random seed for video generation.",
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="Enable safety checking.",
    )
    sync_mode: bool = Field(
        default=False,
        description="Return video as a data URI.",
    )


class MinimaxH3MaxTurboTextToVideoConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = "seed"

    app_id: ClassVar[str] = "minimax/h3-max-turbo/text-to-video"
    prompt: str = Field(
        ...,
        min_length=1,
        max_length=50_000,
        description="Text prompt for video generation",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    duration: float = Field(
        default=5,
        ge=0.92,
        le=15,
        description=(
            "Video length in seconds. The output can run up to about 0.7 s longer "
            "than requested. Use at least 2 s with target_audio_url."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    resolution: Literal["480P", "768P", "1080P"] = Field(
        default="768P",
        description=(
            "The native generation resolution, or 1080P latent refinement from a "
            "native 768P source."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    seed: int | None = Field(
        default=None,
        description="Random seed. A random seed is selected when omitted.",
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="If set to true, the safety checker will be enabled.",
    )
    sync_mode: bool = Field(
        default=False,
        description="Return the generated video as base64 instead of a CDN URL.",
    )
    prompt_expansion_mode: MinimaxH3MaxPromptExpansionMode = Field(
        default="balanced",
        description=(
            "How much effort to spend rewriting the prompt before generation. "
            "'disabled' skips prompt expansion. 'balanced' returns in about a second. "
            "'quality' spends up to ~30s on a richer prompt."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    aspect_ratio: Literal["21:9", "16:9", "4:3", "1:1", "3:4", "9:16"] = Field(
        default="16:9",
        description="The aspect ratio of the generated video.",
        json_schema_extra={"ui": {"important": True}},
    )
    target_audio_url: Annotated[str, Field(min_length=1, pattern=r"\S")] | None = Field(
        default=None,
        description=(
            "Optional URL of an audio clip at least 2 seconds long (maximum 15 MB) "
            "to pin to the generated soundtrack. Longer clips are trimmed to the "
            "generated video's length, keeping the beginning. The original audio "
            "replaces the output soundtrack, padded with silence if shorter than "
            "the video, without changing playback speed. Exceptionally high sample "
            "rates may be resampled to 96 kHz. Accepts an HTTP(S) URL or a base64 data URI."
        ),
    )

    @model_validator(mode="after")
    def validate_target_audio_duration(self) -> Self:
        require_target_audio_duration(self)
        return self


class MinimaxH3MaxTextToVideoConfig(MinimaxH3MaxTurboTextToVideoConfig):
    app_id: ClassVar[str] = "minimax/h3-max/text-to-video"

    prompt_expansion_mode: MinimaxH3MaxPromptExpansionMode = Field(
        default="balanced",
        description=(
            "How much effort to spend rewriting the prompt before generation. "
            "'disabled' skips prompt expansion. 'balanced' returns in about a second. "
            "'quality' spends up to ~30s on a richer prompt."
        ),
    )


class MinimaxH3MaxTurboExtendVideoConfig(MinimaxH3MaxExtendVideoConfig):
    app_id: ClassVar[str] = "minimax/h3-max-turbo/extend-video"


# The structure tags the description names, any case, with an optional number as in [Verse 1].
_LEADING_TAG = re.compile(
    r"^\s*(\[(?:intro|verse|pre-chorus|chorus|post-chorus|bridge|instrumental|solo|outro)"
    r"(?:[ \t]*\d+)?\])[ \t]*\S",
    re.IGNORECASE,
)


class MinimaxMusic3Config(FalModel):
    output_modalities = ("audio",)
    seed_field: ClassVar[str | None] = "seed"

    app_id: ClassVar[str] = "minimax/music-3"
    prompt: str = Field(
        ...,
        description=(
            "Music description: style, mood, vocals, instrumentation and arrangement. "
            "For precise control use a Structured Caption with global metadata (genre, "
            "BPM, key, emotional progression), vocal details, and a section-by-section "
            "arrangement."
        ),
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    lyrics: str = Field(
        ...,
        description=(
            "The lyrics to sing. Structure tags such as [intro], [verse], [pre-chorus], "
            "[chorus], [post-chorus], [bridge], [instrumental], [solo] and [outro] must "
            "each be on their own line; text on the same line as a leading tag is "
            "dropped by the model's input contract."
        ),
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    duration: float = Field(
        default=60.0,
        ge=1,
        le=300,
        description=(
            "Upper bound on the generated audio length in seconds. The model may stop "
            "earlier; the actual duration is returned in the output."
        ),
    )
    seed: int | None = Field(
        default=None,
        description=(
            "Random seed for reproducibility. If not provided, a random seed will be used."
        ),
    )
    num_inference_steps: int = Field(
        default=30,
        ge=1,
        le=100,
        description=(
            "Number of flow-matching Euler steps per 8-second denoising chunk. More "
            "steps improve quality at the cost of speed."
        ),
    )
    guidance_scale: float = Field(
        default=1.7,
        ge=0,
        le=20,
        description="Classifier-free guidance scale of the flow-matching stage.",
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="Authorized callers may set false to request relaxed screening.",
    )

    @model_validator(mode="after")
    def validate_structure_tag_lines(self) -> Self:
        # The description says each tag must be on its own line and text after it is dropped.
        for number, line in enumerate(self.lyrics.splitlines(), start=1):
            match = _LEADING_TAG.match(line)
            if match:
                raise FieldRuleError(
                    "{0} line {line} puts text after the structure tag {tag}, and the model "
                    "drops text on a tag's line. Put {tag} on its own line and move the text "
                    "to the next line.",
                    "lyrics",
                    line=number,
                    tag=match.group(1),
                )
        return self
