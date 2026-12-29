"""Fal topaz parameter definitions migrated from falx 00425e8."""

from __future__ import annotations

from typing import ClassVar, Literal, Self

from pydantic import Field, model_validator

from gevanni.core.errors import FieldRuleError
from gevanni.core.providers._fal_models import FalModel


class TopazProcessImageCommon(FalModel):
    """Shared inputs for Topaz image adjustment, denoising, restoration, and sharpening."""

    output_modalities = ("image",)
    seed_field: ClassVar[str | None] = None

    image_url: str = Field(
        ...,
        min_length=1,
        description="Url of the image to process",
    )
    output_format: Literal["jpeg", "png"] = Field(
        default="jpeg",
        description="Output format of the processed image.",
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="Authorized callers may set false to request relaxed screening.",
    )


class TopazAdjustImageConfig(TopazProcessImageCommon):
    app_id: ClassVar[str] = "topaz/adjust/image"
    model: Literal["Adjust V2", "White Balance", "Colorize"] = Field(
        default="Adjust V2",
        description=(
            "Color & lighting correction. Adjust V2 fixes exposure/lighting; White Balance "
            "corrects color; Colorize adds color to B&W images."
        ),
        json_schema_extra={"ui": {"important": True}},
    )


class TopazDeblurVideoConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "topaz/deblur/video"
    video_url: str = Field(
        ...,
        description="URL of the video to deblur (motion deblur, Themis 2)",
    )
    H264_output: bool = Field(
        default=False,
        description="Whether to use H264 codec for output video. Default is H265.",
    )
    enable_safety_checker: bool = Field(default=True)


class TopazDenoiseImageConfig(TopazProcessImageCommon):
    app_id: ClassVar[str] = "topaz/denoise/image"
    model: Literal["Normal", "Strong", "Extreme", "Denoise Max"] = Field(
        default="Normal",
        description=(
            "Denoise model. Normal is general-purpose; Strong and Extreme remove "
            "progressively more noise; Denoise Max is Topaz's highest-quality generative "
            "denoiser."
        ),
        json_schema_extra={"ui": {"important": True}},
    )


class TopazDenoiseVideoConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "topaz/denoise/video"
    enable_safety_checker: bool = Field(default=True)
    video_url: str = Field(
        ...,
        description="URL of the video to denoise",
    )
    model: Literal["Nyx", "Nyx Fast", "Nyx XL", "Nyx HF"] = Field(
        default="Nyx",
        description=(
            "Denoise model. Nyx is high-quality denoising with texture preservation; Nyx Fast "
            "trades quality for speed on high-volume workloads; Nyx XL targets extreme noise; "
            "Nyx HF is precision denoising for pipeline-ready outputs (denoise only, no "
            "upscaling)."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    upscale_factor: float = Field(
        default=1,
        ge=1,
        le=4,
        description=(
            "Optional upscale applied on top of denoising. 1.0 keeps the source resolution."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    noise: float | None = Field(
        default=None,
        ge=0,
        le=1,
        description="Noise reduction level (0.0-1.0). Default varies by model.",
    )
    compression: float | None = Field(
        default=None,
        ge=0,
        le=1,
        description="Compression artifact removal level (0.0-1.0). Default varies by model.",
    )
    halo: float | None = Field(
        default=None,
        ge=0,
        le=1,
        description="Halo reduction level (0.0-1.0). Default varies by model.",
    )
    H264_output: bool = Field(
        default=False,
        description="Whether to use H264 codec for output video. Default is H265.",
    )


class TopazInterpolateVideoConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "topaz/interpolate/video"
    video_url: str = Field(
        ...,
        description="URL of the video to retime / interpolate",
    )
    model: Literal["Apollo", "Chronos", "Aion"] = Field(
        default="Apollo",
        description=(
            "Frame interpolation model. Apollo is general-purpose; Chronos targets "
            "real-world motion; Aion handles extreme/complex motion."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    target_fps: int = Field(
        default=60,
        ge=16,
        le=120,
        description="Target frames per second for the interpolated output.",
        json_schema_extra={"ui": {"important": True}},
    )
    slowdown_factor: int = Field(
        default=1,
        ge=1,
        le=8,
        description=(
            "Slow-motion factor: 2 makes the output twice as long at the target FPS "
            "(2x slow motion), up to 8x. 1 keeps the original speed. The extra "
            "generated frames are billed like interpolated frames."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    H264_output: bool = Field(
        default=False,
        description="Whether to use H264 codec for output video. Default is H265.",
    )
    enable_safety_checker: bool = Field(default=True)


class TopazRestoreImageConfig(TopazProcessImageCommon):
    app_id: ClassVar[str] = "topaz/restore/image"
    model: Literal["Recover 3", "Dust-Scratch V2"] = Field(
        default="Recover 3",
        description=(
            "Restoration. Recover 3 rebuilds natural detail; Dust-Scratch V2 cleans up film "
            "dust and scratches."
        ),
        json_schema_extra={"ui": {"important": True}},
    )


class TopazSdrToHdrVideoConfig(FalModel):
    """SDR-to-HDR conversion. Queue OpenAPI retrieved 2026-12-21."""

    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "topaz/sdr-to-hdr/video"
    enable_safety_checker: bool = Field(default=True)
    video_url: str = Field(
        ...,
        description="URL of the SDR video to convert to HDR",
    )
    model: Literal["Hyperion 2.5", "Hyperion 3 HDR"] = Field(
        default="Hyperion 2.5",
        description="SDR-to-HDR model. Both versions output PQ HDR with BT.2020 primaries.",
        json_schema_extra={"ui": {"important": True}},
    )
    output_format: Literal["mp4", "prores"] = Field(
        default="mp4",
        description=(
            "Output container/codec: mp4 delivers 10-bit H265 HDR10; prores delivers 10-bit "
            "ProRes 422 HQ in a .mov, Topaz's recommended format for grading and mastering "
            "workflows (much larger files)."
        ),
        json_schema_extra={"ui": {"important": True}},
    )


class TopazBitDepthVideoConfig(FalModel):
    """Hyperion 3 Bit-Depth conversion. Queue OpenAPI retrieved 2026-12-29."""

    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = None
    app_id: ClassVar[str] = "topaz/bit-depth/video"

    video_url: str = Field(description="URL of the 8-bit SDR video to convert to 10-bit.")
    enable_safety_checker: bool = True
    output_format: Literal["mp4", "prores"] = Field(
        default="mp4",
        description="Choose 10-bit H.265 in MP4 or 10-bit ProRes 422 HQ in MOV.",
        json_schema_extra={"ui": {"important": True}},
    )
    quant_strength: float | None = Field(
        default=None, ge=0, le=1, description="Banding reduction. Topaz defaults to 0.5."
    )
    noise_strength: float | None = Field(
        default=None, ge=0, le=1, description="Noise and grain removal. Topaz defaults to 0."
    )
    compression_strength: float | None = Field(
        default=None, ge=0, le=1, description="Artifact removal. Topaz defaults to 0.5."
    )
    max_value_increase: float | None = Field(
        default=None, ge=0, le=1, description="Highlight expansion. Topaz defaults to 0."
    )
    min_value_decrease: float | None = Field(
        default=None, ge=0, le=1, description="Shadow expansion. Topaz defaults to 0."
    )


class TopazSharpenImageConfig(TopazProcessImageCommon):
    app_id: ClassVar[str] = "topaz/sharpen/image"
    model: Literal[
        "Standard",
        "Strong",
        "Lens Blur V2",
        "Motion Blur",
        "Natural",
        "Refocus",
        "Wildlife",
        "Portrait",
        "Auto Sharpen",
        "Super Focus V3",
        "Super Focus V2",
    ] = Field(
        default="Standard",
        description=(
            "Sharpen model tuned per blur type (defocus, motion, portrait, wildlife, …). "
            "Super Focus is Topaz's generative deblur for severely blurred images."
        ),
        json_schema_extra={"ui": {"important": True}},
    )


class TopazUpscaleImageCreativeConfig(FalModel):
    output_modalities = ("image",)
    app_id: ClassVar[str] = "topaz/upscale/image/creative"
    image_url: str = Field(
        ...,
        min_length=1,
        description="Url of the image to be upscaled",
    )
    model: Literal["Bloom 2", "Bloom", "Bloom Realism"] = Field(
        default="Bloom 2",
        description=(
            "Creative (Bloom) upscaling model. Bloom 2 is the latest and most capable; "
            "Bloom creatively upscales and transforms AI-generated images; Bloom Realism "
            "biases the added detail toward photorealism."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    upscale_factor: float = Field(
        default=2,
        ge=1,
        le=4,
        description="Factor to upscale the image by (e.g. 2.0 doubles width and height)",
        json_schema_extra={"ui": {"important": True}},
    )
    autoprompt: bool | None = Field(
        default=None,
        description=(
            "Enable automatic prompt generation. Applies to Bloom 2 only; Topaz defaults "
            "it to true when omitted."
        ),
    )
    creativity: int | None = Field(
        default=None,
        ge=1,
        le=9,
        description=(
            "Creativity level (1-9). Higher values produce more creative/hallucinated "
            "details. Applies to Bloom 2 only."
        ),
    )
    color_preservation: bool | None = Field(
        default=None,
        description="Preserve the source image's colors in the output. Applies to Bloom 2 only.",
    )
    crop_to_fill: bool = Field(default=False)
    output_format: Literal["jpeg", "png"] = Field(
        default="jpeg",
        description="Output format of the upscaled image.",
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="Authorized callers may set false to request relaxed screening.",
    )


class TopazUpscaleImageGenerativeConfig(FalModel):
    output_modalities = ("image",)
    app_id: ClassVar[str] = "topaz/upscale/image/generative"
    image_url: str = Field(
        ...,
        min_length=1,
        description=(
            "Url of the image to be upscaled. Wonder 4 supports up to 256 MP input and "
            "output. The complete upload request must fit within 500 MB."
        ),
    )
    model: Literal[
        "Wonder 4",
        "Wonder 3.5",
        "Wonder 3",
        "Wonder 2",
        "Wonder",
        "Recover 3",
        "Standard MAX",
        "Redefine",
        "Recovery V2",
        "Recovery",
    ] = Field(
        default="Wonder 3",
        description=(
            "Generative upscaling model. Wonder 4 automatically enhances and upscales images "
            "with no model-specific controls. Wonder 3.5 offers finer detail and fewer "
            "repetitive patterns; Wonder 3 is Topaz's most advanced generative "
            "realism model (Wonder 2/Wonder are earlier generations); Recover 3 rebuilds "
            "natural detail; Standard MAX is high-quality precision-leaning upscaling; "
            "Redefine adds prompt-guided creative detail; Recovery and Recovery V2 rebuild "
            "extreme low-resolution images."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    upscale_factor: float = Field(
        default=2,
        ge=1,
        le=4,
        description="Factor to upscale the image by (e.g. 2.0 doubles width and height)",
        json_schema_extra={"ui": {"important": True}},
    )
    crop_to_fill: bool = Field(default=False)
    output_format: Literal["jpeg", "png"] = Field(
        default="jpeg",
        description="Output format of the upscaled image.",
    )
    subject_detection: Literal["All", "Foreground", "Background"] = Field(
        default="All",
        description=(
            "Subject detection mode for the image enhancement. Applies to Wonder 3, "
            "Recovery and Recovery V2 models."
        ),
    )
    face_enhancement: bool = Field(
        default=True,
        description=(
            "Whether to apply face enhancement to the image. Ignored by Wonder 4, which "
            "handles face recovery automatically."
        ),
    )
    face_enhancement_creativity: float = Field(
        default=0,
        ge=0,
        le=1,
        description=(
            "Creativity level for face enhancement. 0.0 means no creativity, 1.0 means "
            "maximum creativity. Ignored if face enhancement is disabled."
        ),
    )
    face_enhancement_strength: float = Field(
        default=0.8,
        ge=0,
        le=1,
        description=(
            "Strength of the face enhancement. 0.0 means no enhancement, 1.0 means maximum "
            "enhancement. Ignored if face enhancement is disabled."
        ),
    )
    enhancement_strength: Literal["low", "medium", "high"] | None = Field(
        default=None,
        description=(
            "Enhancement strength for generative upscaling. Applies to Wonder 3 and Wonder "
            "3.5 models. When omitted, Topaz auto-configures it."
        ),
    )
    creativity: int | None = Field(
        default=None,
        ge=1,
        le=6,
        description=(
            "Creativity level for generative upscaling (1-6). Higher values produce more "
            "creative/hallucinated details. Applies to Redefine model only."
        ),
    )
    texture: int | None = Field(
        default=None,
        ge=1,
        le=5,
        description=(
            "Texture detail level for generative upscaling (1-5). Applies to Redefine model only."
        ),
    )
    prompt: str | None = Field(
        default=None,
        max_length=1024,
        description=(
            "Text prompt to guide generative upscaling (max 1024 chars). Applies to Redefine "
            "model only."
        ),
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    autoprompt: bool | None = Field(
        default=None,
        description=(
            "Enable automatic prompt generation for generative upscaling. Applies to "
            "Redefine model only."
        ),
    )
    sharpen: float | None = Field(
        default=None,
        ge=0,
        le=1,
        description="Sharpening level (0.0-1.0). Applies to Redefine model only.",
    )
    denoise: float | None = Field(
        default=None,
        ge=0,
        le=1,
        description="Denoising level (0.0-1.0). Applies to Redefine model only.",
    )
    detail: float | None = Field(
        default=None,
        ge=0,
        le=1,
        description="Detail recovery level (0.0-1.0). Applies to Recovery V2 model only.",
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="Authorized callers may set false to request relaxed screening.",
    )


class TopazUpscaleImagePrecisionConfig(FalModel):
    output_modalities = ("image",)
    app_id: ClassVar[str] = "topaz/upscale/image/precision"
    image_url: str = Field(
        ...,
        min_length=1,
        description="Url of the image to be upscaled",
    )
    model: Literal[
        "Standard V2",
        "High Fidelity V3",
        "High Fidelity V2",
        "Low Resolution V2",
        "CGI",
        "Text Refine",
        "Faces",
    ] = Field(
        default="Standard V2",
        description=(
            "Precision upscaling model. Standard V2 fits most photos; High Fidelity V3/V2 "
            "preserve detail in professional shots; Low Resolution V2 recovers compressed "
            "sources; CGI targets art and rendered graphics; Text Refine keeps text and "
            "shapes crisp; Faces restores facial detail with Face Recovery 3."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    upscale_factor: float = Field(
        default=2,
        ge=1,
        le=4,
        description="Factor to upscale the image by (e.g. 2.0 doubles width and height)",
        json_schema_extra={"ui": {"important": True}},
    )
    crop_to_fill: bool = Field(default=False)
    output_format: Literal["jpeg", "png"] = Field(
        default="jpeg",
        description="Output format of the upscaled image.",
    )
    subject_detection: Literal["All", "Foreground", "Background"] = Field(
        default="All",
        description="Subject detection mode for the image enhancement.",
    )
    face_enhancement: bool = Field(
        default=True,
        description="Whether to apply face enhancement to the image.",
    )
    face_enhancement_creativity: float = Field(
        default=0,
        ge=0,
        le=1,
        description=(
            "Creativity level for face enhancement. 0.0 means no creativity, 1.0 means "
            "maximum creativity. Ignored if face enhancement is disabled."
        ),
    )
    face_enhancement_strength: float = Field(
        default=0.8,
        ge=0,
        le=1,
        description=(
            "Strength of the face enhancement. 0.0 means no enhancement, 1.0 means maximum "
            "enhancement. Ignored if face enhancement is disabled."
        ),
    )
    sharpen: float | None = Field(
        default=None,
        ge=0,
        le=1,
        description="Sharpening level (0.0-1.0). Default varies by model.",
    )
    denoise: float | None = Field(
        default=None,
        ge=0,
        le=1,
        description="Denoising level (0.0-1.0). Default varies by model.",
    )
    fix_compression: float | None = Field(
        default=None,
        ge=0,
        le=1,
        description="Compression artifact removal level (0.0-1.0). Not supported by the CGI model.",
    )
    strength: float | None = Field(
        default=None,
        ge=0.01,
        le=1,
        description="Enhancement strength (0.01-1.0). Applies to Text Refine model only.",
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="Authorized callers may set false to request relaxed screening.",
    )


class TopazUpscaleImageTransparentConfig(FalModel):
    output_modalities = ("image",)
    app_id: ClassVar[str] = "topaz/upscale/image/transparent"
    image_url: str = Field(
        ...,
        min_length=1,
        description=(
            "Url of the image to process. The fixed 4x upscale supports inputs up to "
            "8000 pixels per side."
        ),
    )
    output_format: Literal["png"] = Field(
        default="png",
        description="Transparent upscaling always outputs PNG to preserve the alpha channel.",
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="Authorized callers may set false to request relaxed screening.",
    )


class TopazUpscaleVideoCreativeConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "topaz/upscale/video/creative"
    enable_safety_checker: bool = Field(default=True)
    video_url: str = Field(
        ...,
        description="URL of the video to upscale",
    )
    prompt: str | None = Field(
        default=None,
        max_length=1024,
        description=(
            "Optional text prompt guiding the detail Astra 2 generates. When set, the input "
            "video is limited to 450 frames."
        ),
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    creativity: float = Field(
        default=0.5,
        ge=0,
        le=1,
        description=(
            "How much new detail and texture Astra 2 invents. 0.0 stays faithful to the "
            "source, 1.0 is maximally creative."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    realism: float | None = Field(
        default=None,
        ge=0,
        le=1,
        description="Bias generated detail toward photorealism (0.0-1.0).",
    )
    sharp: float | None = Field(
        default=None,
        ge=0,
        le=1,
        description=(
            "Output sharpness. 0.0 softens, 0.5 is neutral passthrough, 1.0 applies strong "
            "sharpening. Defaults to Topaz's neutral 0.5."
        ),
    )
    upscale_factor: float = Field(
        default=2,
        ge=1,
        le=4,
        description=(
            "Requested upscale factor (e.g. 2.0 doubles width and height). Note: Astra 2 "
            "snaps to its own supported output resolutions (typically 4K when upscaling) and "
            "may override the requested target. Billing is based on the delivered resolution."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    target_fps: int | None = Field(
        default=None,
        ge=16,
        le=60,
        description=(
            "Target FPS for the output. Frame interpolation is enabled only when this differs "
            "from the source FPS."
        ),
    )
    H264_output: bool = Field(
        default=False,
        description="Whether to use H264 codec for output video. Default is H265.",
    )


class TopazUpscaleVideoGenerativeConfig(FalModel):
    """Generative video upscaling. Queue OpenAPI retrieved 2026-12-21."""

    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "topaz/upscale/video/generative"
    enable_safety_checker: bool = Field(default=True)
    video_url: str = Field(
        ...,
        description="URL of the video to upscale",
    )
    model: Literal[
        "Starlight 2.7",
        "Starlight Precise 2.6",
        "Starlight Fast 3",
        "Starlight HQ",
        "Starlight Mini",
        "Starlight Sharp",
        "Starlight Fast 2",
    ] = Field(
        default="Starlight Precise 2.6",
        description=(
            "Generative diffusion enhancement model. Starlight 2.7 is the newest precise "
            "upscaler; Starlight Precise 2.6 adds realism to AI-generated video; Starlight Fast 3 "
            "speeds up precise enhancement; Starlight HQ maximizes quality on high-resolution "
            "sources; "
            "Starlight Mini restores archival footage; Starlight Sharp is fast restoration "
            "with sharper detail; Starlight Fast 2 is the fastest, cheapest diffusion "
            "upscaler."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    upscale_factor: float = Field(
        default=2,
        ge=1,
        le=4,
        description="Factor to upscale the video by (e.g. 2.0 doubles width and height)",
        json_schema_extra={"ui": {"important": True}},
    )
    target_fps: int | None = Field(
        default=None,
        ge=16,
        le=60,
        description=(
            "Target FPS for the output. Frame interpolation is enabled only when this differs "
            "from the source FPS."
        ),
    )
    softness: float | None = Field(
        default=None,
        ge=1,
        le=5,
        description=(
            "How much softening the model applies to the output, from 1 (sharpest) to 5 "
            "(softest). Starlight Precise 2.6 only; leave unset for Topaz's default."
        ),
    )
    sharpness: int | None = Field(
        default=None,
        ge=1,
        le=5,
        description="Sharpness from 1 (softest) to 5 (sharpest). Starlight 2.7 only.",
    )
    H264_output: bool = Field(
        default=False,
        description="Whether to use H264 codec for output video. Default is H265.",
    )
    ten_bit_output: bool = Field(
        default=False,
        description="Encode 10-bit H.265 Main 10. Leave H264_output false to use it.",
    )

    @model_validator(mode="after")
    def validate_generative_options(self) -> Self:
        # fal's backend refused softness with Starlight Fast 2 (HTTP 422, 2026-12-10).
        if self.softness is not None and self.model != "Starlight Precise 2.6":
            raise FieldRuleError(
                '{0} works only when {1} is "Starlight Precise 2.6". '
                'Leave {0} empty, or set {1} to "Starlight Precise 2.6".',
                "softness",
                "model",
            )
        if self.sharpness is not None and self.model != "Starlight 2.7":
            raise FieldRuleError(
                '{0} works only when {1} is "Starlight 2.7". '
                'Leave {0} empty, or set {1} to "Starlight 2.7".',
                "sharpness",
                "model",
            )
        if self.ten_bit_output and self.H264_output:
            raise FieldRuleError(
                "{0} and {1} cannot both be true. Set either {0} or {1} to false.",
                "ten_bit_output",
                "H264_output",
            )
        return self


class TopazUpscaleVideoPrecisionConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "topaz/upscale/video/precision"
    enable_safety_checker: bool = Field(default=True)
    video_url: str = Field(
        ...,
        description="URL of the video to upscale",
    )
    model: Literal[
        "Proteus",
        "Proteus Natural",
        "Iris",
        "Iris Low Quality",
        "Dione DV",
        "Dione TV",
        "Dione Robust",
        "Dione Dehalo",
        "Dione Robust Dehalo",
        "Artemis High Quality",
        "Artemis Medium Quality",
        "Artemis Low Quality",
        "Artemis Strong Halo",
        "Artemis Medium Halo",
        "Artemis Aliasing & Moire",
        "Gaia HQ",
        "Gaia CG",
        "Gaia 2",
        "Rhea",
        "Theia Fine Tune Detail",
        "Theia Fine Tune Fidelity",
    ] = Field(
        default="Proteus",
        description=(
            "Precision (non-generative) enhancement model. Proteus fits most real-world "
            "footage; Proteus Natural is a softer variant; Iris recovers faces; Dione "
            "deinterlaces legacy/interlaced sources; Artemis denoises and sharpens degraded "
            "footage; Gaia refines high-quality footage and CG (Gaia 2 upscales animation at "
            "2x); Rhea maximizes fine detail via an internal 4x pass; Theia gives manual "
            "detail/fidelity control."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    upscale_factor: float = Field(
        default=2,
        ge=1,
        le=4,
        description="Factor to upscale the video by (e.g. 2.0 doubles width and height)",
        json_schema_extra={"ui": {"important": True}},
    )
    target_fps: int | None = Field(
        default=None,
        ge=16,
        le=60,
        description=(
            "Target FPS for the output. Frame interpolation is enabled only when this differs "
            "from the source FPS."
        ),
    )
    compression: float | None = Field(
        default=None,
        ge=0,
        le=1,
        description="Compression artifact removal level (0.0-1.0). Default varies by model.",
    )
    noise: float | None = Field(
        default=None,
        ge=0,
        le=1,
        description="Noise reduction level (0.0-1.0). Default varies by model.",
    )
    halo: float | None = Field(
        default=None,
        ge=0,
        le=1,
        description="Halo reduction level (0.0-1.0). Default varies by model.",
    )
    grain: float | None = Field(
        default=None,
        ge=0,
        le=0.1,
        multiple_of=0.01,
        description="Film grain amount (0.0-0.1). Default varies by model.",
    )
    recover_detail: float | None = Field(
        default=None,
        ge=0,
        le=1,
        description=(
            "Recover original detail level (0.0-1.0). Higher values preserve more original detail."
        ),
    )
    H264_output: bool = Field(
        default=False,
        description="Whether to use H264 codec for output video. Default is H265.",
    )
