"""Luma parameters migrated from falx model definitions (00425e8)."""

from __future__ import annotations

from typing import Annotated, ClassVar, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from gevanni.core.errors import FieldRuleError, reject_repeats
from gevanni.core.providers._fal_models import FalModel, FalParameterFields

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


class LumaRay32ReframeSourcePosition(FalParameterFields):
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


class LumaRay32EditDepthControl(FalParameterFields):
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


class LumaRay32EditNormalsControl(FalParameterFields):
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


class LumaRay32EditTrajectoryControl(FalParameterFields):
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
        raise FieldRuleError(
            "{0} requires {1} to be true. Set {1} to true, or set {0} to false.",
            "exr_export",
            "hdr",
        )
    if hdr and resolution == "540p":
        raise FieldRuleError(
            '{0} requires {1} "720p" or "1080p", but {1} is "540p". '
            'Set {1} to "720p" or "1080p", or set {0} to false.',
            "hdr",
            "resolution",
        )


def reject_loop_with_hdr(loop: bool, hdr: bool) -> None:
    if loop and hdr:
        raise FieldRuleError(
            "{0} and {1} cannot both be true. Set {0} or {1} to false.", "loop", "hdr"
        )


def validate_keyframes(
    *,
    keyframes: list[str] | None,
    keyframe_indexes: list[int] | None,
) -> None:
    has_keyframes = keyframes is not None
    has_indexes = keyframe_indexes is not None
    if has_keyframes != has_indexes:
        raise FieldRuleError.together("keyframes", "keyframe_indexes")
    if keyframes is None or keyframe_indexes is None:
        return
    if len(keyframes) != len(keyframe_indexes):
        raise FieldRuleError(
            "{0} and {1} must have the same number of entries, but {0} has {count} "
            "and {1} has {index_count}. Give one entry of {1} for each entry of {0}.",
            "keyframes",
            "keyframe_indexes",
            count=len(keyframes),
            index_count=len(keyframe_indexes),
        )
    reject_repeats("keyframe_indexes", keyframe_indexes)


class LumaRay32ImageToVideoConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "luma/agent/ray/v3.2/image-to-video"
    _reference_fields: ClassVar = ("image_url", "keyframes")
    _input_choices = (("at_least_one_of", _reference_fields),)

    prompt: str = Field(
        ...,
        min_length=1,
        max_length=6000,
        description="Text prompt describing the motion/scene to generate.",
        json_schema_extra={"ui": {"field": "textarea"}},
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
    keyframe_indexes: list[Annotated[int, Field(ge=0)]] | None = Field(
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
            fields = ["end_image_url", "image_url", "keyframes"]
            if has_keyframes:
                message = (
                    "{0} requires {1} and cannot be combined with {2}. Leave {0} empty to keep {2}."
                )
            else:
                fields.extend(("duration", "keyframe_indexes"))
                message = (
                    "{0} requires {1}. Add {1} and use a 5s {3}. "
                    "Leave {0} empty and supply matching {2} and {4} to use multiple guide frames."
                )
            if self.loop:
                message += f" Set {{{len(fields)}}} to false."
                fields.append("loop")
            raise FieldRuleError(message, *fields)
        if not has_image_anchor and not has_keyframes:
            raise FieldRuleError.one_of(*self._reference_fields)
        if has_image_anchor and has_keyframes:
            raise FieldRuleError.conflict("image_url", "keyframes")
        if self.duration == "10s" and not has_keyframes:
            raise FieldRuleError(
                '{0} "10s" requires {1}. Write values in {1}, or choose a shorter {0}.',
                "duration",
                "keyframes",
            )
        for anchor in ("end_image_url", "keyframes"):
            if self.loop and getattr(self, anchor) is not None:
                raise FieldRuleError(
                    "{0} cannot be true when {1} is set. Set {0} to false, or leave {1} empty.",
                    "loop",
                    anchor,
                )
        reject_loop_with_hdr(self.loop, self.hdr)

        validate_hdr_options(
            hdr=self.hdr,
            resolution=self.resolution,
            exr_export=self.exr_export,
        )
        # fal's OpenAPI: positions are output frames, "duration x 24fps: 5s -> 0-120,
        # 10s -> 0-240".
        last = int(self.duration.removesuffix("s")) * 24
        for index, position in enumerate(self.keyframe_indexes or []):
            if position > last:
                raise FieldRuleError(
                    '{0} is {position}, but {1} "{duration}" has output frames 0 to {last} '
                    "at 24 fps. Lower {0} to at most {last}, or choose a longer {1}.",
                    ("keyframe_indexes", index),
                    "duration",
                    position=position,
                    duration=self.duration,
                    last=last,
                )
        return self


class LumaRay32ReframeConfig(FalModel):
    output_modalities = ("video",)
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
        json_schema_extra={"ui": {"field": "textarea"}},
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
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "luma/agent/ray/v3.2/text-to-video"
    prompt: str = Field(
        ...,
        min_length=1,
        max_length=6000,
        description="Text prompt describing the video to generate.",
        json_schema_extra={"ui": {"field": "textarea"}},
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
        reject_loop_with_hdr(self.loop, self.hdr)
        if self.loop and self.duration != "5s":
            raise FieldRuleError(
                '{0} requires {1} "5s", but {1} is "{duration}". '
                'Set {1} to "5s", or set {0} to false.',
                "loop",
                "duration",
                duration=self.duration,
            )
        if self.hdr and self.duration == "10s":
            raise FieldRuleError(
                '{0} cannot be true when {1} is "10s". Set {0} to false, or choose a shorter {1}.',
                "hdr",
                "duration",
            )
        validate_hdr_options(
            hdr=self.hdr,
            resolution=self.resolution,
            exr_export=self.exr_export,
        )
        return self


class LumaRay32VideoToVideoConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "luma/agent/ray/v3.2/video-to-video"
    prompt: str = Field(
        ...,
        min_length=1,
        max_length=6000,
        description="Text prompt describing how to edit the source video.",
        json_schema_extra={"ui": {"field": "textarea"}},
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
    keyframe_indexes: list[Annotated[int, Field(ge=0)]] | None = Field(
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
        for setting in ("edit_strength", "controls"):
            if getattr(self, setting) is not None and self.auto_controls:
                raise FieldRuleError(
                    "{0} cannot be set when {1} is true. Leave {0} empty, or set {1} to false.",
                    setting,
                    "auto_controls",
                )
        if self.start_image_url is not None and self.keyframes is not None:
            raise FieldRuleError.conflict("start_image_url", "keyframes")
        validate_hdr_options(
            hdr=self.hdr,
            resolution=self.resolution,
            exr_export=self.exr_export,
        )
        return self
