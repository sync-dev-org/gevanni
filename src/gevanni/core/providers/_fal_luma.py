"""Luma parameters migrated from falx model definitions (00425e8)."""

from __future__ import annotations

from typing import ClassVar, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from gevanni.core.providers._fal_models import FalModel

LumaRay32AspectRatio = Literal["3:4", "4:3", "1:1", "9:16", "16:9", "21:9"]


LumaRay32Resolution = Literal["540p", "720p", "1080p"]


LumaRay32Duration = Literal["5s", "10s"]


LumaRay32EditStrength = Literal[
    "adhere_1",
    "adhere_2",
    "adhere_3",
    "flex_1",
    "flex_2",
    "flex_3",
    "reimagine_1",
    "reimagine_2",
    "reimagine_3",
]


LumaRay32PoseStrength = Literal["precise", "coarse"]


LUMA_RAY_32_ASPECT_RATIO_DESCRIPTION = (
    "Aspect ratio of the generated video. "
    "Allowed values: '3:4', '4:3', '1:1', '9:16', '16:9', '21:9' (string)."
)


LUMA_RAY_32_RESOLUTION_DESCRIPTION = (
    "Resolution of the generated video. Higher resolutions cost more. "
    "Allowed values: '540p', '720p', '1080p' (string)."
)


LUMA_RAY_32_DURATION_DESCRIPTION = (
    "Duration of the generated video. Allowed values: '5s', '10s' (string)."
)


class LumaRay32ReframeSourcePosition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    x_norm: float = Field(
        ...,
        ge=-2,
        le=2,
        description="Left edge of the source rectangle as a fraction of output width.",
    )
    y_norm: float = Field(
        ...,
        ge=-2,
        le=2,
        description="Top edge of the source rectangle as a fraction of output height.",
    )
    w_norm: float = Field(
        ...,
        gt=0,
        le=2,
        description="Width of the source rectangle as a fraction of output width.",
    )
    h_norm: float = Field(
        ...,
        gt=0,
        le=2,
        description="Height of the source rectangle as a fraction of output height.",
    )


class LumaRay32EditPoseControl(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = Field(
        default=True,
        description="Enable pose / skeleton conditioning for the edit.",
    )
    strength: LumaRay32PoseStrength | None = Field(
        default=None,
        description=(
            "Pose conditioning precision. 'precise' follows the source pose tightly; "
            "'coarse' allows more freedom. Leave unset for the default."
        ),
    )


class LumaRay32EditDepthControl(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = Field(
        default=True,
        description="Enable depth / scene-geometry conditioning for the edit.",
    )
    blur: float | None = Field(
        default=None,
        ge=0,
        le=1,
        description=(
            "Depth blur. Higher values allow more geometric freedom. Leave unset for the default."
        ),
    )


class LumaRay32EditNormalsControl(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = Field(
        default=True,
        description="Enable surface-normals conditioning for the edit.",
    )
    augmentation: float | None = Field(
        default=None,
        ge=0,
        le=1,
        description=(
            "Surface-normals augmentation. Higher values allow more reinterpretation "
            "of surface geometry. Leave unset for the default."
        ),
    )


class LumaRay32EditTrajectoryControl(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = Field(
        default=True,
        description="Enable motion-trajectory conditioning for the edit.",
    )
    sparsity: float | None = Field(
        default=None,
        ge=0,
        le=1,
        description=(
            "Motion-trajectory sparsity. Higher values use fewer motion anchors. "
            "Leave unset for the default."
        ),
    )


class LumaRay32EditFaceControl(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = Field(
        default=True,
        description="Enable face-identity conditioning for the edit.",
    )


class LumaRay32EditControls(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pose: LumaRay32EditPoseControl | None = Field(
        default=None,
        description="Pose / skeleton conditioning.",
    )
    depth: LumaRay32EditDepthControl | None = Field(
        default=None,
        description="Depth / scene-geometry conditioning.",
    )
    normals: LumaRay32EditNormalsControl | None = Field(
        default=None,
        description="Surface-normals conditioning.",
    )
    trajectory: LumaRay32EditTrajectoryControl | None = Field(
        default=None,
        description="Motion-trajectory conditioning.",
    )
    face: LumaRay32EditFaceControl | None = Field(
        default=None,
        description="Face-identity conditioning.",
    )


def validate_hdr_options(
    *,
    hdr: bool,
    resolution: LumaRay32Resolution,
    exr_export: bool,
) -> None:
    if exr_export and not hdr:
        raise ValueError("exr_export requires hdr=true")
    if hdr and resolution == "540p":
        raise ValueError("hdr requires resolution 720p or 1080p")


def validate_keyframes(
    *,
    keyframes: list[str] | None,
    keyframe_indexes: list[int] | None,
) -> None:
    has_keyframes = keyframes is not None
    has_indexes = keyframe_indexes is not None
    if has_keyframes != has_indexes:
        raise ValueError("keyframes and keyframe_indexes must be provided together")
    if keyframes is None or keyframe_indexes is None:
        return
    if len(keyframes) != len(keyframe_indexes):
        raise ValueError("keyframes and keyframe_indexes must be the same length")
    if any(index < 0 for index in keyframe_indexes):
        raise ValueError("keyframe_indexes must be non-negative")
    if len(set(keyframe_indexes)) != len(keyframe_indexes):
        raise ValueError("keyframe_indexes must be unique")


class LumaRay32ImageToVideoConfig(FalModel):
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "luma/agent/ray/v3.2/image-to-video"
    prompt: str = Field(
        ...,
        min_length=1,
        max_length=6000,
        description="Text prompt describing the motion/scene to generate.",
    )
    image_url: str | None = Field(
        default=None,
        min_length=1,
        description=(
            "URL of the image used as the first frame of the video. Provide either "
            "image_url (optionally with end_image_url) or keyframes."
        ),
    )
    end_image_url: str | None = Field(
        default=None,
        description=(
            "Optional URL of an image used as the last frame. Cannot be combined with keyframes."
        ),
    )
    aspect_ratio: LumaRay32AspectRatio = Field(
        default="16:9",
        description=LUMA_RAY_32_ASPECT_RATIO_DESCRIPTION,
    )
    resolution: LumaRay32Resolution = Field(
        default="540p",
        description=LUMA_RAY_32_RESOLUTION_DESCRIPTION,
    )
    duration: LumaRay32Duration = Field(
        default="5s",
        description=(f"{LUMA_RAY_32_DURATION_DESCRIPTION} 10s requires multi-keyframe input."),
    )
    loop: bool = Field(
        default=False,
        description=(
            "Generate a seamless loop. Only valid for standard-dynamic-range "
            "generations without an end frame or keyframes."
        ),
    )
    hdr: bool = Field(
        default=False,
        description=(
            "Generate an HDR-encoded MP4. Requires HDR access on the account and a "
            "resolution of 720p or 1080p; not supported with loop."
        ),
    )
    exr_export: bool = Field(
        default=False,
        description="Also export an EXR file alongside the MP4. Requires hdr=true and HDR access.",
    )
    keyframes: list[str] | None = Field(
        default=None,
        min_length=1,
        max_length=64,
        description=(
            "Multi-keyframe image-to-video guide frames: 1-64 image URLs pinned at "
            "the positions given by keyframe_indexes."
        ),
    )
    keyframe_indexes: list[int] | None = Field(
        default=None,
        min_length=1,
        max_length=64,
        description=(
            "Output-frame positions where each keyframes[i] is anchored. "
            "Non-negative, unique, and the same length as keyframes."
        ),
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="Authorized callers may set false to request relaxed screening.",
    )

    @model_validator(mode="after")
    def validate_image_to_video_options(self) -> Self:
        validate_keyframes(keyframes=self.keyframes, keyframe_indexes=self.keyframe_indexes)

        has_image_anchor = self.image_url is not None
        has_end_anchor = self.end_image_url is not None
        has_keyframes = self.keyframes is not None

        if has_end_anchor and not has_image_anchor:
            raise ValueError("end_image_url requires image_url")
        if not has_image_anchor and not has_keyframes:
            raise ValueError("image_url or keyframes is required")
        if (has_image_anchor or has_end_anchor) and has_keyframes:
            raise ValueError("image_url/end_image_url cannot be combined with keyframes")
        if self.duration == "10s" and not has_keyframes:
            raise ValueError("10s requires keyframes")
        if self.loop and has_end_anchor:
            raise ValueError("loop cannot be combined with end_image_url")
        if self.loop and has_keyframes:
            raise ValueError("loop cannot be combined with keyframes")
        if self.loop and self.hdr:
            raise ValueError("loop cannot be combined with hdr")

        validate_hdr_options(
            hdr=self.hdr,
            resolution=self.resolution,
            exr_export=self.exr_export,
        )
        return self


class LumaRay32ReframeConfig(FalModel):
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "luma/agent/ray/v3.2/reframe"
    prompt: str = Field(
        ...,
        min_length=1,
        max_length=6000,
        description=(
            "Text prompt describing the content to paint into the newly exposed "
            "canvas area when reframing to the target aspect ratio."
        ),
    )
    video_url: str = Field(
        ...,
        min_length=1,
        description="URL of the source video to reframe (must be 10 seconds or less).",
    )
    aspect_ratio: LumaRay32AspectRatio = Field(
        ...,
        description=LUMA_RAY_32_ASPECT_RATIO_DESCRIPTION,
    )
    resolution: LumaRay32Resolution = Field(
        default="540p",
        description=LUMA_RAY_32_RESOLUTION_DESCRIPTION,
    )
    duration: LumaRay32Duration | None = Field(
        default=None,
        description=(
            "Duration of the reframed video. Defaults to matching the source video's duration; "
            "set explicitly to 5s or 10s to override."
        ),
    )
    source_position: LumaRay32ReframeSourcePosition | None = Field(
        default=None,
        description=(
            "Optional normalized source rectangle controlling where the source video "
            "sits in the output canvas."
        ),
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="Authorized callers may set false to request relaxed screening.",
    )


class LumaRay32TextToVideoConfig(FalModel):
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "luma/agent/ray/v3.2/text-to-video"
    prompt: str = Field(
        ...,
        min_length=1,
        max_length=6000,
        description="Text prompt describing the video to generate.",
    )
    aspect_ratio: LumaRay32AspectRatio = Field(
        default="16:9",
        description=LUMA_RAY_32_ASPECT_RATIO_DESCRIPTION,
    )
    resolution: LumaRay32Resolution = Field(
        default="540p",
        description=LUMA_RAY_32_RESOLUTION_DESCRIPTION,
    )
    duration: LumaRay32Duration = Field(
        default="5s",
        description=LUMA_RAY_32_DURATION_DESCRIPTION,
    )
    loop: bool = Field(
        default=False,
        description=(
            "Generate a seamless loop. Only valid for 5s, standard-dynamic-range "
            "generations without an end frame."
        ),
    )
    hdr: bool = Field(
        default=False,
        description=(
            "Generate an HDR-encoded MP4. Requires HDR access on the account and a "
            "resolution of 720p or 1080p; not supported with 10s or loop."
        ),
    )
    exr_export: bool = Field(
        default=False,
        description="Also export an EXR file alongside the MP4. Requires hdr=true and HDR access.",
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="Authorized callers may set false to request relaxed screening.",
    )

    @model_validator(mode="after")
    def validate_text_to_video_options(self) -> Self:
        if self.loop and self.hdr:
            raise ValueError("loop cannot be combined with hdr")
        if self.loop and self.duration != "5s":
            raise ValueError("loop requires 5s duration")
        if self.hdr and self.duration == "10s":
            raise ValueError("hdr cannot be combined with 10s duration")
        validate_hdr_options(
            hdr=self.hdr,
            resolution=self.resolution,
            exr_export=self.exr_export,
        )
        return self


class LumaRay32VideoToVideoConfig(FalModel):
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "luma/agent/ray/v3.2/video-to-video"
    prompt: str = Field(
        ...,
        min_length=1,
        max_length=6000,
        description="Text prompt describing how to edit the source video.",
    )
    video_url: str = Field(
        ...,
        min_length=1,
        description="URL of the source video to edit.",
    )
    user: str | None = Field(
        default=None,
        description=(
            "Optional opaque identifier for the end user making the request. "
            "Used only for abuse attribution; never interpreted by fal."
        ),
    )
    start_image_url: str | None = Field(
        default=None,
        description=(
            "Optional URL of an image to use as the edited video's first frame. "
            "Cannot be combined with keyframes."
        ),
    )
    resolution: LumaRay32Resolution = Field(
        default="540p",
        description=LUMA_RAY_32_RESOLUTION_DESCRIPTION,
    )
    duration: LumaRay32Duration = Field(
        default="5s",
        description=LUMA_RAY_32_DURATION_DESCRIPTION,
    )
    edit_strength: LumaRay32EditStrength | None = Field(
        default=None,
        description=(
            "How closely the edit preserves the source video. Cannot be combined "
            "with auto_controls."
        ),
    )
    auto_controls: bool = Field(
        default=False,
        description=(
            "Let the model derive the edit conditioning schedule from the source video. "
            "Cannot be combined with edit_strength."
        ),
    )
    hdr: bool = Field(
        default=False,
        description=(
            "Generate an HDR-encoded MP4. Requires HDR access on the account and a "
            "resolution of 720p or 1080p."
        ),
    )
    exr_export: bool = Field(
        default=False,
        description="Also export an EXR file alongside the MP4. Requires hdr=true and HDR access.",
    )
    controls: LumaRay32EditControls | None = Field(
        default=None,
        description=(
            "Per-signal conditioning controls (pose, depth, normals, trajectory, face). "
            "Cannot be combined with auto_controls."
        ),
    )
    keyframes: list[str] | None = Field(
        default=None,
        min_length=1,
        max_length=64,
        description=(
            "Multi-keyframe edit guide frames: up to 64 image URLs pinned at the "
            "source-frame positions given by keyframe_indexes."
        ),
    )
    keyframe_indexes: list[int] | None = Field(
        default=None,
        min_length=1,
        max_length=64,
        description=(
            "Source-video frame positions where each keyframes[i] is anchored. "
            "Non-negative, unique, and the same length as keyframes."
        ),
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="Authorized callers may set false to request relaxed screening.",
    )

    @model_validator(mode="after")
    def validate_video_to_video_options(self) -> Self:
        validate_keyframes(keyframes=self.keyframes, keyframe_indexes=self.keyframe_indexes)
        if self.edit_strength is not None and self.auto_controls:
            raise ValueError("edit_strength cannot be combined with auto_controls")
        if self.controls is not None and self.auto_controls:
            raise ValueError("controls cannot be combined with auto_controls")
        if self.start_image_url is not None and self.keyframes is not None:
            raise ValueError("start_image_url cannot be combined with keyframes")
        validate_hdr_options(
            hdr=self.hdr,
            resolution=self.resolution,
            exr_export=self.exr_export,
        )
        return self
