"""Fal other parameter definitions migrated from falx 00425e8."""

from __future__ import annotations

import math
from typing import Annotated, ClassVar, Literal, Self

from pydantic import Field, model_validator

from gevanni.core.errors import FieldRuleError
from gevanni.core.providers._fal_models import (
    FalModel,
    ImageSize,
    ImageSizePreset,
    limit_image_size,
)

_MP3_BITRATES = (32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320)


class FlashvsrPlusConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = "seed"

    app_id: ClassVar[str] = "openimaginglab/flashvsr-plus"
    video_url: str = Field(
        ...,
        description="The input video to upscale.",
        examples=[
            "https://storage.googleapis.com/falserverless/example_inputs/birefnet-video-input.mp4"
        ],
        json_schema_extra={"ui": {"important": True}},
    )
    upscale_factor: float = Field(
        default=2,
        ge=1,
        le=4,
        description="Spatial upscaling factor. Output is capped at about 4K.",
    )
    model: Literal["turbo", "base", "v1"] = Field(
        default="turbo",
        description=(
            "turbo: fastest (hybrid sliding attention). base: highest quality. v1: "
            "FlashVSR v1.1 weights with the base configuration."
        ),
    )
    temporal_compression: Literal[1, 2, 4] = Field(
        default=4,
        description=(
            "Input frames per latent frame. Use 2 or 1 for large motion; inference cost "
            "rises about 2x or 4x."
        ),
    )
    color_fix: bool = Field(
        default=False,
        description="Apply low-frequency wavelet color correction.",
    )
    preserve_audio: bool = Field(
        default=True,
        description="Copy the input audio track into the output.",
    )
    seed: int | None = Field(
        default=None,
        description="The random seed used for the generation process.",
    )
    video_output_type: Literal["X264 (.mp4)", "VP9 (.webm)", "PRORES4444 (.mov)", "GIF (.gif)"] = (
        Field(default="X264 (.mp4)", description="Output container/codec.")
    )
    video_quality: Literal["low", "medium", "high", "maximum"] = Field(
        default="high",
        description="Output encoding quality.",
    )
    video_write_mode: Literal["fast", "balanced", "small"] = Field(
        default="balanced",
        description="Output write mode.",
    )
    sync_mode: bool = Field(
        default=False,
        description="If `True`, the media will be returned inline and not stored in history.",
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="Authorized callers may set false to request relaxed screening.",
    )


MarigoldV2ImageSizePreset = Literal[
    "square_hd",
    "square",
    "portrait_4_3",
    "portrait_16_9",
    "landscape_4_3",
    "landscape_16_9",
]


class MarigoldV2ImageSize(FalModel):
    width: int = Field(
        default=512,
        gt=0,
        le=2048,
        multiple_of=16,
        description="The width of the generated image.",
    )
    height: int = Field(
        default=512,
        gt=0,
        le=2048,
        multiple_of=16,
        description="The height of the generated image.",
    )


class MarigoldV2Config(FalModel):
    output_modalities = ("image",)
    seed_field: ClassVar[str | None] = "seed"

    app_id: ClassVar[str] = "fal-ai/marigold-v2"
    prediction_type: Literal["depth", "see-through-depth", "normals", "albedo"] = Field(
        default="depth",
        description="Prediction map to generate.",
    )
    image_url: str = Field(
        ...,
        description="Input image url.",
    )
    image_size: MarigoldV2ImageSizePreset | MarigoldV2ImageSize | None = Field(
        default=None,
        description=(
            "Inference size as an explicit `{width, height}` object or a preset string "
            '(e.g. `"square_hd"`, `"landscape_4_3"`). Both dimensions must be multiples of '
            "16 and no larger than 2048 pixels on either side, with an aspect ratio between "
            "1:16 and 16:1. Defaults to the input image's dimensions rounded to the nearest "
            "multiple of 16."
        ),
    )
    seed: int | None = Field(
        default=None,
        description=(
            "Random seed. Only affects the VAE encoder's latent sampling (the forward pass "
            "itself is a single deterministic step); the same seed and image reproduce "
            "the same output."
        ),
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="Authorized callers may set false to request relaxed screening.",
    )

    @model_validator(mode="after")
    def validate_custom_aspect_ratio(self) -> Self:
        size = self.image_size
        if isinstance(size, MarigoldV2ImageSize) and not 1 / 16 <= size.width / size.height <= 16:
            raise FieldRuleError(
                "{0} and {1} give an aspect ratio of {width}:{height}, but it must be between "
                "1:16 and 16:1. Change {0} or {1}.",
                ("image_size", "width"),
                ("image_size", "height"),
                width=size.width // math.gcd(size.width, size.height),
                height=size.height // math.gcd(size.width, size.height),
            )
        return self


class _MireloSfx20Config(FalModel):
    seed_field: ClassVar[str | None] = "seed"

    num_samples: int = Field(
        default=2,
        ge=1,
        le=4,
        description="Number of variations to generate. Billed per sample.",
    )


class _MireloSfx20AudioConfig(_MireloSfx20Config):
    output_modalities = ("audio",)
    upload_audio_format: Literal["wav", "mp3", "aac", "flac"] = Field(
        default="wav",
        description="Audio format of each file",
    )
    upload_audio_bitrate_kbps: int | None = Field(
        default=None,
        ge=32,
        le=320,
        description=(
            "Bitrate in kbps for an mp3 or aac upload. mp3 is written at exactly this constant "
            "rate, one of 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320. aac "
            "takes 32 to 256 as a target the encoder may undershoot on mono or sparse audio. "
            "Unset keeps the default: mp3 at LAME V0 VBR, aac at a 256 kbps target. Refused "
            "with a lossless upload_audio_format."
        ),
    )

    @model_validator(mode="after")
    def validate_upload_audio_bitrate(self) -> Self:
        bitrate = self.upload_audio_bitrate_kbps
        if bitrate is None:
            return self
        if self.upload_audio_format in ("wav", "flac"):
            raise FieldRuleError(
                '{0} requires {1} "mp3" or "aac", but {1} is "{format}". '
                'Set {1} to "mp3" or "aac", or leave {0} empty.',
                "upload_audio_bitrate_kbps",
                "upload_audio_format",
                format=self.upload_audio_format,
            )
        if self.upload_audio_format == "mp3" and bitrate not in _MP3_BITRATES:
            raise FieldRuleError(
                '{0} {bitrate} is not a constant bitrate of {1} "mp3". '
                "Choose one of {choices} for {0}, or choose another {1}.",
                "upload_audio_bitrate_kbps",
                "upload_audio_format",
                bitrate=bitrate,
                choices=", ".join(map(str, _MP3_BITRATES)),
            )
        if self.upload_audio_format == "aac" and bitrate > 256:
            raise FieldRuleError(
                '{0} must be at most 256 when {1} is "aac", but it is {bitrate}. '
                "Set {0} to 256 or less, or choose another {1}.",
                "upload_audio_bitrate_kbps",
                "upload_audio_format",
                bitrate=bitrate,
            )
        return self


class MireloSfx20TextToAudioConfig(_MireloSfx20AudioConfig):
    app_id: ClassVar[str] = "mirelo-ai/sfx2.0/text-to-audio"
    prompt: str = Field(
        ...,
        min_length=1,
        max_length=2000,
        description="What the sound effect should sound like",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    negative_prompt: str | None = Field(
        default=None,
        max_length=1000,
        description="Sounds to keep out of the result",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    duration: float = Field(
        default=30,
        ge=0.1,
        le=600,
        description="Seconds of sound to generate, up to the deployment's text-to-SFX maximum",
    )
    seed: int | None = Field(
        default=None,
        ge=-1,
        le=9223372036854776000,
        description="Seed of the first sample; -1 or unset is random",
    )


class MireloSfx20VideoToVideoConfig(_MireloSfx20Config):
    output_modalities = ("video",)
    app_id: ClassVar[str] = "mirelo-ai/sfx2.0/video-to-video"
    video_url: str = Field(
        ...,
        description="Video to add sound to: an http(s) URL, or a base64 data URI up to 8 MB.",
    )
    text_prompt: str | None = Field(
        default=None,
        max_length=2000,
        description=(
            "Optional text guiding the soundtrack. Name sounds the picture does not show, "
            "such as off-screen sounds or an ambience bed, to have them worked into it."
        ),
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    negative_prompt: str | None = Field(
        default=None,
        max_length=1000,
        description="Sounds to keep out of the result, as a short comma-separated list.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    preserve_speech: bool = Field(
        default=True,
        description=(
            "Keep the speech in the input's audio and generate the rest of the soundtrack "
            "around it. False generates sound effects only and suppresses speech."
        ),
    )
    duration: float = Field(
        default=10,
        ge=1,
        le=600,
        description=(
            "Seconds of sound to generate, from 1 s to 600 s, clamped to the video's length. "
            "Over 10 s generates in 10 s windows. A video shorter than 1 s answers 400."
        ),
    )
    seed: int | None = Field(
        default=None,
        ge=-1,
        le=18446744073709552000,
        description="Seed for generation. -1 or None for random.",
    )
    num_samples: int = Field(
        default=2,
        ge=1,
        le=4,
        title="Number of Samples",
        description="Number of variations to generate. Billed per sample.",
    )


class MireloSfx20VideoToAudioConfig(MireloSfx20VideoToVideoConfig, _MireloSfx20AudioConfig):
    output_modalities = ("audio",)
    app_id: ClassVar[str] = "mirelo-ai/sfx2.0/video-to-audio"
    return_speech: bool = Field(
        default=False,
        description=(
            "Also return the input's separated speech as its own audio file, in the response's "
            "speech. With preserve_speech false the soundtracks are sound effects only and the "
            "speech is separated while they generate. With preserve_speech true it is the "
            "speech separated from the input that the soundtracks were generated around, not "
            "the speech in them: the model renders that speech anew, so the file does not cancel "
            "or double it cleanly when layered onto a soundtrack. The file is mono, in "
            "upload_audio_format, and as long as the soundtracks. It is not billed."
        ),
    )


class MireloSfx21TextToAudioConfig(MireloSfx20TextToAudioConfig):
    app_id: ClassVar[str] = "mirelo-ai/sfx2.1/text-to-audio"


class MireloSfx21VideoToAudioConfig(MireloSfx20VideoToAudioConfig):
    app_id: ClassVar[str] = "mirelo-ai/sfx2.1/video-to-audio"


class MireloSfx21VideoToVideoConfig(MireloSfx20VideoToVideoConfig):
    app_id: ClassVar[str] = "mirelo-ai/sfx2.1/video-to-video"


class Mischief1ImageToVideoConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = "seed"

    app_id: ClassVar[str] = "tbc/mischief-1/image-to-video"
    prompt: str = Field(
        ...,
        min_length=1,
        max_length=2000,
        description="What happens in the video. Long, specific prompts steer WAN best.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    image_url: str = Field(
        ...,
        description=(
            "http(s) URL of the condition image the video starts from, at most 25 MiB and "
            "100 megapixels. A JPEG or PNG within the endpoint's byte budget (2.5 MB by "
            "default) renders as sent; anything larger, and any other format, is re-encoded "
            "to fit (a JPEG stays JPEG, anything else becomes lossless PNG), scaled down only "
            "as far as needed and never below the requested resolution; where that resolution "
            "stops the shrink, it is sent as a JPEG of slightly lower quality instead."
        ),
    )
    resolution: Literal["480p", "720p"] = Field(
        default="720p",
        description="480p = 832x480, 720p = 1280x720 (landscape, 16 fps).",
        json_schema_extra={"ui": {"important": True}},
    )
    duration: Literal[3, 5] = Field(
        default=5,
        description=(
            "Clip length in seconds: 3 or 5. Rendered at 16 fps on the model's 4N+1 frame "
            "grid, so the clip runs slightly longer than asked: 3 s -> 49 frames (3.0625 s), "
            "5 s -> 81 frames (5.0625 s). Billing follows the requested seconds, not the "
            "slightly longer rendered clip."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    seed: int | None = Field(
        default=None,
        ge=0,
        le=2_147_483_647,
        description=(
            "Omit for a random seed; the seed used is echoed back. Fixes the render only: "
            "the prompt rewrite takes no seed, so send prompt_processing=original for "
            "reproducible results."
        ),
    )
    prompt_processing: Literal["original", "enhanced"] = Field(
        default="enhanced",
        description=(
            "original: render the prompt as typed (trimmed). enhanced: rewrite it against "
            "the condition image and the clip shape first. Falls back to the typed prompt "
            "when the rewrite fails or is rejected, or when rewriting is off. Either way "
            "TBC's policy service screens the prompt and the image before anything renders."
        ),
    )
    image_transform: Literal["center_crop", "resize"] = Field(
        default="center_crop",
        description=(
            "How the condition image is fitted to the render size: center_crop preserves "
            "aspect, resize stretches."
        ),
    )


class _MogeBaseConfig(FalModel):
    output_modalities = ("3d", "image")
    image_url: str = Field(
        default="https://storage.googleapis.com/falserverless/example_inputs/dog.png",
        description="Input RGB image to estimate geometry (point map, depth, normals) for.",
        json_schema_extra={"ui": {"important": True}},
    )
    resolution_level: int = Field(
        default=9,
        ge=0,
        le=9,
        description=(
            "Processing resolution level (0-9). Higher values use more tokens for finer "
            "detail but slower inference. Output size always matches the input."
        ),
    )
    fov_x: float | None = Field(
        default=None,
        gt=0,
        le=179,
        description=(
            "Optional known horizontal field of view in degrees. If provided, MoGe uses it "
            "instead of estimating the camera FoV."
        ),
    )
    edge_threshold: float = Field(
        default=0.04,
        ge=0,
        le=1,
        description=(
            "Relative threshold for removing mesh edges across depth discontinuities. "
            "Smaller values remove more edges."
        ),
    )
    export_glb: bool = Field(
        default=True,
        description="If true, export a textured .glb mesh of the reconstructed geometry.",
    )
    export_ply: bool = Field(
        default=True,
        description="If true, export a colored .ply point cloud of the reconstructed geometry.",
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="Enable safety checking of the input image.",
    )


class Moge2Config(_MogeBaseConfig):
    app_id: ClassVar[str] = "microsoft/moge-2"
    model: Literal["vitl-normal", "vitl", "vitb-normal", "vits-normal"] = Field(
        default="vitl-normal",
        description=(
            "MoGe-2 checkpoint variant. '-normal' variants additionally predict surface "
            "normals. 'vitl' is the metric model without normals; the smaller "
            "'vitb-normal'/'vits-normal' variants trade accuracy for speed."
        ),
    )
    apply_mask: bool = Field(
        default=True,
        description=(
            "If true, mask out invalid (sky/background/uncertain) regions in the predicted "
            "point map and depth map."
        ),
    )


class Moge3Config(_MogeBaseConfig):
    app_id: ClassVar[str] = "microsoft/moge-3"
    num_refinement_steps: int = Field(
        default=3,
        ge=0,
        le=5,
        description=(
            "Number of sparse 3D refinement passes over the predicted depth. 0 skips the "
            "refiner and returns the coarse MoGe-2-style prediction."
        ),
    )
    apply_mask: bool = Field(
        default=True,
        description=(
            "If true, mask out invalid (sky/background/uncertain) regions in the predicted "
            "point map, depth map and normal map."
        ),
    )


MossImageSizePreset = Literal[
    "square_hd",
    "square",
    "portrait_4_3",
    "portrait_16_9",
    "landscape_4_3",
    "landscape_16_9",
]


class MossImageSize(FalModel):
    width: int = Field(
        default=512,
        gt=0,
        le=14142,
        description="The width of the generated image.",
    )
    height: int = Field(
        default=512,
        gt=0,
        le=14142,
        description="The height of the generated image.",
    )


class MossImageConfig(FalModel):
    output_modalities = ("image",)
    seed_field: ClassVar[str | None] = "seed"

    app_id: ClassVar[str] = "fal-ai/moss-image"
    prompt: str = Field(
        ...,
        min_length=1,
        max_length=16384,
        description=(
            "Text prompt for image generation. Supports natural language, tag sequences, "
            "and JSON layouts."
        ),
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    negative_prompt: str = Field(
        default="",
        max_length=16384,
        description=(
            "Negative prompt. When empty, guidance uses transformer layer skipping "
            "for the negative branch."
        ),
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    enable_prompt_expansion: bool = Field(
        default=True,
        description=(
            "Plan a structured layout from your prompt before generation. Preserves "
            "requested visible text and uses the selected image dimensions. If "
            "enhancement is unavailable, uses the original prompt."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    image_size: MossImageSizePreset | MossImageSize = Field(
        default="square_hd",
        description=(
            "Output image size. Width and height are rounded to multiples of 16 "
            "between 512 and 2048 pixels."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    num_inference_steps: int = Field(
        default=50,
        ge=1,
        le=100,
        description="Number of denoising steps.",
    )
    guidance_scale: float = Field(
        default=3,
        ge=0,
        le=10,
        description="Classifier-free guidance scale.",
    )
    seed: int | None = Field(
        default=None,
        description="Random seed for reproducible generation.",
    )
    num_images: int = Field(
        default=1,
        ge=1,
        le=4,
        description="Number of images to generate.",
    )
    enable_safety_checker: bool = Field(
        default=True,
        description=(
            "Enable output content moderation. Disabling it requires account "
            "authorization; unauthorized requests are always checked, and images "
            "flagged as unsafe are returned as black images."
        ),
    )
    output_format: Literal["jpeg", "png", "webp"] = Field(
        default="jpeg",
        description="Output image format.",
    )
    sync_mode: bool = Field(
        default=False,
        description="Return images as data URIs instead of storing them in request history.",
    )


class MotionToCodeConfig(FalModel):
    output_modalities = ("text",)
    seed_field: ClassVar[str | None] = None
    _source_fields: ClassVar = ("prompt", "video_url", "image_url")
    _input_choices = (("at_least_one_of", _source_fields),)

    prompt: str = Field(
        default="",
        max_length=4000,
        description=(
            "What to build, or what to change from the reference. Without a video, "
            "MiniMax H3 Max first animates it as a reference clip."
        ),
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    video_url: str | None = Field(
        default=None,
        description="Reference video to recreate, up to 15 s. Flat motion design works best.",
        json_schema_extra={"ui": {"important": True}},
    )
    image_url: str | None = Field(
        default=None,
        description=(
            "Reference image: MiniMax H3 Max animates it, and the clip is rebuilt as code."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    audio_url: str | None = Field(
        default=None,
        description=(
            "Soundtrack for the loop, up to 15 MB. With a prompt or an image, MiniMax H3 Max "
            "makes its clip to this sound. Without it, the reference's own sound is kept."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    duration: float = Field(
        default=6,
        ge=1,
        le=15,
        description="Loop length in seconds. Ignored with a video, which sets it.",
        json_schema_extra={"ui": {"important": True}},
    )
    aspect_ratio: Literal["16:9", "9:16", "1:1"] = Field(
        default="16:9",
        description="Stage shape. Ignored with a video or an image, which set it.",
    )
    refine_rounds: int = Field(
        default=1,
        ge=0,
        le=1,
        description="Times the model compares its render with the reference and fixes it.",
    )
    enable_safety_checker: bool = True

    @model_validator(mode="after")
    def validate_reference_inputs(self) -> Self:
        if self.video_url and self.image_url:
            raise FieldRuleError.conflict("video_url", "image_url")
        if not (self.prompt or self.video_url or self.image_url):
            raise FieldRuleError.one_of(*self._source_fields)
        return self


class MotionToCodeGlslConfig(MotionToCodeConfig):
    app_id: ClassVar[str] = "fal-ai/motion-to-code/glsl"


class MotionToCodeGsapConfig(MotionToCodeConfig):
    app_id: ClassVar[str] = "fal-ai/motion-to-code/gsap"


MuseImageAspectRatio = Annotated[str, Field(pattern=r"^[1-9][0-9]{0,4}:[1-9][0-9]{0,4}$")]


class MuseImageBaseConfig(FalModel):
    output_modalities = ("image",)
    seed_field: ClassVar[str | None] = None
    _aspect_limit: ClassVar[int] = 16

    prompt: str = Field(
        ...,
        min_length=1,
        description="The text prompt used to generate or edit the image.",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    aspect_ratio: MuseImageAspectRatio | None = Field(
        default=None,
        description=(
            'Any custom output aspect ratio as "width:height", for example "16:9", "5:4", '
            'or "1920:1200". Common presets are "21:9", "16:9", "4:3", "3:2", "1:1", '
            '"2:3", "3:4", "9:16", "9:21". The ratio must be between 1:16 and 16:1, the '
            "range Muse supports. Only the ratio is used: Muse renders it at its own fixed "
            'resolution of roughly 2.5 megapixels, so "1920:1200" and "960:600" both return '
            "the same 1920x1200 image. If omitted, Muse chooses the output dimensions "
            "automatically."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    num_images: int = Field(
        default=1,
        ge=1,
        le=10,
        description="The number of images to generate.",
    )
    output_format: Literal["jpeg", "png", "webp"] = Field(
        default="webp",
        description="The format of the generated image.",
    )
    sync_mode: bool = Field(
        default=False,
        description=(
            "If true, the image is returned as a data URI and is not persisted in "
            "the request history."
        ),
    )

    @model_validator(mode="after")
    def validate_aspect_ratio(self) -> Self:
        if self.aspect_ratio is not None:
            width, height = map(int, self.aspect_ratio.split(":"))
            if max(width, height) > self._aspect_limit * min(width, height):
                raise FieldRuleError(
                    '{0} is "{value}", but the ratio must be between 1:{limit} and {limit}:1. '
                    "Write a ratio within that range in {0}.",
                    "aspect_ratio",
                    value=self.aspect_ratio,
                    limit=self._aspect_limit,
                )
        return self


class MuseImageTextToImageConfig(MuseImageBaseConfig):
    app_id: ClassVar[str] = "meta/muse-image/text-to-image"


class MuseImageEditConfig(MuseImageBaseConfig):
    app_id: ClassVar[str] = "meta/muse-image/edit"
    num_images: int = Field(
        default=1,
        ge=1,
        le=10,
        description="The number of edited images to generate.",
    )
    image_urls: list[str] = Field(
        ...,
        min_length=1,
        max_length=10,
        description=(
            "Reference images used for the edit. Provide between 1 and 10 HTTP(S) or data URLs."
        ),
    )


class MuseImage2TextToImageConfig(MuseImageBaseConfig):
    app_id: ClassVar[str] = "meta/muse-image-2"
    _aspect_limit: ClassVar[int] = 4

    aspect_ratio: MuseImageAspectRatio | None = Field(
        default=None,
        description='Custom output ratio "width:height", between 1:4 and 4:1.',
        json_schema_extra={"ui": {"important": True}},
    )
    image_size: ImageSizePreset | ImageSize | None = Field(
        default=None,
        description=(
            "An exact size in pixels or an image size preset. Overrides aspect_ratio. "
            "Dimensions are rounded up to multiples of 16, with an area from "
            "262,144 to 4,608,000 pixels and an aspect ratio between 1:4 and 4:1."
        ),
    )

    @model_validator(mode="after")
    def validate_image_size(self) -> Self:
        limit_image_size(
            self, min_area=262_144, max_area=4_608_000, max_ratio=self._aspect_limit, round_to=16
        )
        return self


class MuseImage2EditConfig(MuseImage2TextToImageConfig):
    app_id: ClassVar[str] = "meta/muse-image-2/edit"

    image_urls: list[str] = Field(
        min_length=1, max_length=10, description="Reference images used for the edit."
    )


VeedDubbingLanguage = Literal[
    "af",
    "ar",
    "as",
    "ast",
    "az",
    "be",
    "bg",
    "bn",
    "bs",
    "ca",
    "ceb",
    "cs",
    "cy",
    "da",
    "de",
    "el",
    "en",
    "es",
    "et",
    "fa",
    "fi",
    "fil",
    "fr",
    "ga",
    "gl",
    "gu",
    "ha",
    "he",
    "hi",
    "hr",
    "hu",
    "hy",
    "id",
    "is",
    "it",
    "ja",
    "jv",
    "ka",
    "kk",
    "kn",
    "ko",
    "ky",
    "lb",
    "ln",
    "lt",
    "lv",
    "mi",
    "mk",
    "ml",
    "mn",
    "mr",
    "ms",
    "mt",
    "my",
    "ne",
    "nl",
    "no",
    "ny",
    "oc",
    "or",
    "pa",
    "pl",
    "ps",
    "pt",
    "ro",
    "ru",
    "sd",
    "sk",
    "sl",
    "so",
    "sr",
    "sv",
    "sw",
    "ta",
    "te",
    "tg",
    "th",
    "tl",
    "tr",
    "uk",
    "ur",
    "uz",
    "vi",
    "yo",
    "yue",
    "zh",
]

VeedDubbingProSourceLanguage = Literal[
    "af",
    "ak",
    "am",
    "ar",
    "as",
    "az",
    "be",
    "bg",
    "bo",
    "bs",
    "ca",
    "ceb",
    "cmn",
    "cs",
    "cy",
    "da",
    "de",
    "dgo",
    "el",
    "en",
    "es",
    "et",
    "eu",
    "fa",
    "fi",
    "fil",
    "fr",
    "gl",
    "gu",
    "ha",
    "he",
    "hi",
    "hr",
    "hu",
    "hy",
    "id",
    "is",
    "it",
    "ja",
    "jv",
    "ka",
    "ki",
    "kk",
    "kn",
    "ko",
    "ky",
    "lg",
    "lt",
    "lv",
    "mk",
    "ml",
    "mn",
    "mr",
    "ms",
    "my",
    "ne",
    "nl",
    "no",
    "nso",
    "pa",
    "pl",
    "pt",
    "rn",
    "ro",
    "ru",
    "rw",
    "sd",
    "sk",
    "sl",
    "sq",
    "ss",
    "st",
    "su",
    "sv",
    "sw",
    "ta",
    "te",
    "tg",
    "th",
    "tn",
    "tr",
    "ts",
    "ug",
    "uk",
    "ur",
    "uz",
    "ve",
    "vi",
    "war",
    "wo",
    "yo",
    "yue",
    "zh",
    "zu",
]

VeedDubbingProTargetLanguage = Literal[
    "af",
    "ak",
    "am",
    "ar",
    "ar-EG",
    "as",
    "az",
    "be",
    "bg",
    "bo",
    "bs",
    "ca",
    "ceb",
    "cmn",
    "cs",
    "cy",
    "da",
    "de",
    "dgo",
    "el",
    "en",
    "en-AU",
    "en-CA",
    "en-GB",
    "en-US",
    "es",
    "es-AR",
    "es-CL",
    "es-ES",
    "es-MX",
    "et",
    "eu",
    "fa",
    "fi",
    "fil",
    "fr",
    "fr-CA",
    "fr-FR",
    "gl",
    "gu",
    "ha",
    "he",
    "hi",
    "hr",
    "hu",
    "hy",
    "id",
    "is",
    "it",
    "ja",
    "jv",
    "ka",
    "ki",
    "kk",
    "kn",
    "ko",
    "ky",
    "lg",
    "lt",
    "lv",
    "mk",
    "ml",
    "mn",
    "mr",
    "ms",
    "my",
    "ne",
    "nl",
    "no",
    "nso",
    "pa",
    "pl",
    "pt",
    "pt-BR",
    "pt-PT",
    "rn",
    "ro",
    "ru",
    "rw",
    "sd",
    "sk",
    "sl",
    "sq",
    "ss",
    "st",
    "su",
    "sv",
    "sw",
    "ta",
    "te",
    "tg",
    "th",
    "tn",
    "tr",
    "ts",
    "ug",
    "uk",
    "ur",
    "uz",
    "ve",
    "vi",
    "war",
    "wo",
    "yo",
    "yue",
    "zh",
    "zh-TW",
    "zu",
]

VeedDubbingKeyterm = Annotated[str, Field(max_length=50, pattern=r"^[^<>{}\[\]\\]*$")]


class VeedDubbingConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "veed/dubbing"
    video_url: str = Field(
        ...,
        min_length=1,
        max_length=2083,
        json_schema_extra={"format": "uri"},
        description=(
            "Video to dub, 8 seconds to 10 minutes long and with speech in its audio track. The "
            "speech is translated into the target language, and the speakers' lips are synced to "
            "the dubbed voices."
        ),
    )
    target_language: VeedDubbingLanguage = Field(
        ...,
        description=(
            "Language to dub into. This model has no regional dialects: a regional tag such as "
            "'fr-FR' is accepted and dubbed in the base language ('fr')."
        ),
    )
    source_language: Literal["auto", VeedDubbingLanguage] = Field(
        default="auto",
        description=(
            "Language spoken in the video. 'auto' (the default) detects it; set it explicitly if "
            "detection picks the wrong language."
        ),
    )
    keyterms: list[VeedDubbingKeyterm] = Field(
        default=[],
        max_length=1000,
        description=(
            "Names and terms to get right in the dub, such as brand, product or people's names: "
            "they help the speech recognition catch these words and the translation keep them as "
            "written. Up to 1,000 terms, each at most 50 characters and 5 words, without the "
            "characters < > { } [ ] \\."
        ),
    )

    @model_validator(mode="after")
    def validate_keyterm_word_count(self) -> Self:
        for index, term in enumerate(self.keyterms):
            words = len(term.split())
            if words > 5:
                raise FieldRuleError(
                    "{0} has {words} words, but each term may have at most 5 words. "
                    "Shorten {0}, or split it into shorter terms.",
                    ("keyterms", index),
                    words=words,
                )
        return self


class VeedDubbingProConfig(VeedDubbingConfig):
    app_id: ClassVar[str] = "veed/dubbing/pro"
    target_language: VeedDubbingProTargetLanguage = Field(
        ...,
        description=(
            "Language to dub into, optionally with a regional dialect (e.g. 'es-MX', 'pt-BR'). "
            "Case-insensitive; for a language without dialects the region is ignored ('de-DE' = "
            "'de'), and an unsupported dialect is rejected."
        ),
    )
    source_language: Literal["auto", VeedDubbingProSourceLanguage] = Field(
        default="auto",
        description=(
            "Language spoken in the video. 'auto' (the default) detects it; set it explicitly if "
            "detection picks the wrong language."
        ),
    )
    voice_cloning_strength: int = Field(
        default=7,
        ge=0,
        le=10,
        description=(
            "How closely the dubbed voices match the original speakers, from 0 to 10. Higher "
            "keeps more of each speaker's voice and accent; lower sounds more natural in the "
            "target language."
        ),
    )


class Vggt1bConfig(FalModel):
    output_modalities = ("3d", "image", "data")
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "fal-ai/vggt-1b"
    image_urls: list[str] = Field(
        default_factory=list,
        max_length=48,
        description=(
            "Input images to reconstruct. Accepts JPEG, PNG, WEBP and the other formats "
            "Pillow decodes. Images are padded to a square and resized so the longest "
            "side is 518 pixels."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    video_url: str | None = Field(
        default=None,
        description=(
            "Optional input video. Frames are sampled every `frame_sampling_rate`-th "
            "frame (the first and last frames are always included) and appended after "
            "`image_urls`."
        ),
    )
    frame_sampling_rate: int = Field(
        default=24,
        ge=1,
        le=1_000,
        description=(
            "Sample every n-th frame of `video_url`. The first and last frames of the "
            "video are always included. Ignored when no video is given."
        ),
    )
    alpha_blend_onto: Literal["keep", "white", "black", "mean"] = Field(
        default="white",
        description=(
            "How to handle images with an alpha channel. 'white'/'black' composite "
            "onto that background, 'mean' composites onto the ImageNet mean RGB, and "
            "'keep' discards alpha and keeps the original pixel values."
        ),
    )
    export_prediction_data: bool = Field(
        default=True,
        description=(
            "Return one JSON file per frame with the raw model outputs (camera pose "
            "encoding, depth, depth confidence, mask)."
        ),
    )
    export_depth_maps: bool = Field(
        default=True,
        description=(
            "Return one 16-bit grayscale PNG depth raster per frame. Pixel values map "
            "linearly from `depth_range` onto 0-65535."
        ),
    )
    export_point_cloud: bool = Field(
        default=True,
        description=(
            "Return a GLB scene holding the fused coloured point cloud plus a cone mesh "
            "per estimated camera."
        ),
    )
    array_encoding: Literal["base64", "list"] = Field(
        default="base64",
        description=(
            "How arrays are encoded inside the prediction JSON files. 'base64' emits "
            "{data, shape, dtype} objects; 'list' emits nested JSON lists, which are far "
            "larger."
        ),
    )
    exclude_keys: list[
        Literal[
            "image",
            "pose_enc",
            "extrinsic",
            "intrinsic",
            "depth",
            "depth_conf",
            "mask",
            "original_image",
        ]
    ] = Field(
        default_factory=list,
        description="Keys to omit from each prediction JSON file.",
    )
    confidence_percentile: float = Field(
        default=50,
        ge=0,
        le=100,
        description=(
            "Drop this percentage of the lowest-confidence points before building the "
            "point cloud. 0 keeps every point."
        ),
    )
    max_points: int = Field(
        default=250_000,
        ge=1_000,
        le=5_000_000,
        description=(
            "Upper bound on the number of points written to the GLB. Points above the "
            "default 250,000-point budget are evenly subsampled to limit GLB "
            "serialization and upload latency."
        ),
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="Enable safety checking of the input images and video.",
    )


class VirtualTryOnConfig(FalModel):
    output_modalities = ("image",)
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "google/virtual-try-on"
    person_image_url: str = Field(
        ...,
        description="The URL of the image of the person trying on the product.",
        json_schema_extra={"ui": {"important": True}},
    )
    product_image_url: str = Field(
        ...,
        description="The URL of the product image to try on.",
        json_schema_extra={"ui": {"important": True}},
    )
    num_images: int = Field(
        default=1,
        ge=1,
        le=4,
        description="The number of virtual try-on images to generate.",
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="Authorized callers may set false to request relaxed screening.",
    )
