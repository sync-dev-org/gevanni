"""Kling V4 parameters migrated from falx model definitions."""

from __future__ import annotations

from typing import ClassVar, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from gevanni.core.errors import FieldRuleError
from gevanni.core.inputs import FileURLFields
from gevanni.core.providers._fal_models import (
    FalModel,
    limit_total,
    limit_video_elements,
    reject_element_images_with_video,
    validate_prompt_choice,
)

KlingV4AspectRatio = Literal["16:9", "9:16", "1:1", "4:3", "3:4", "21:9"]
KlingV4ReferenceAspectRatio = Literal["auto", "16:9", "9:16", "1:1", "4:3", "3:4", "21:9"]
KlingV4Resolution = Literal["720p", "1080p", "4k"]


class KlingV4Shot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prompt: str = Field(
        ...,
        min_length=1,
        max_length=512,
        description="The prompt for this shot.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    duration: int = Field(
        default=5,
        ge=1,
        le=30,
        description="Shot duration in seconds.",
    )


class KlingV4FlashElement(FileURLFields):
    model_config = ConfigDict(extra="forbid")

    frontal_image_url: str | None = Field(
        default=None,
        description="The frontal image of the element (main view).",
    )
    reference_image_urls: list[str] | None = Field(
        default=None,
        min_length=1,
        max_length=3,
        description="Additional views of the element from different angles (1-3).",
    )
    video_url: str | None = Field(
        default=None,
        description="A video of the element, used instead of images (3-8s).",
    )

    @model_validator(mode="after")
    def validate_element_kind(self) -> Self:
        reject_element_images_with_video(self)
        return self


class KlingV4Element(KlingV4FlashElement):
    voice_id: str | None = Field(
        default=None,
        description=(
            "Voice bound to this element. Create one with "
            "https://fal.ai/models/fal-ai/kling-video/create-voice"
        ),
    )


def validate_hdr(model: BaseModel) -> None:
    if model.hdr and model.resolution == "720p":
        raise FieldRuleError(
            '{0} requires {1} to be "1080p" or "4k", but {1} is "720p". '
            'Set {1} to "1080p" or "4k", or set {0} to false.',
            "hdr",
            "resolution",
        )


def validate_multi_prompt_duration(multi_prompt: list[KlingV4Shot] | None) -> None:
    if multi_prompt is None:
        return
    total = sum(shot.duration for shot in multi_prompt)
    if not 3 <= total <= 30:
        raise FieldRuleError(
            "The shot durations in {0} add up to {total} seconds, but they must add up "
            "to 3 to 30 seconds. Change the shot durations in {0}.",
            "multi_prompt",
            total=total,
        )


def validate_reference_limits(model: BaseModel) -> None:
    """Video elements, image references with keyframes, and voices stay within Kling's limits."""
    limit_video_elements(model.elements)
    limit_total(
        model,
        10,
        "image_urls",
        "start_image_url",
        "middle_image_urls",
        "end_image_url",
        unit="images",
    )
    voice_count = len(model.voice_ids or []) + sum(
        element.voice_id is not None for element in model.elements or []
    )
    if voice_count > 3:
        raise FieldRuleError(
            "{0} and the voice_id of the entries in {1} together allow at most 3 voices, "
            "but they have {count}. Remove voices from {0} or {1}.",
            "voice_ids",
            "elements",
            count=voice_count,
        )
    if model.keep_audio and voice_count:
        raise FieldRuleError(
            "{0} cannot be true when {1} or {2} give voices. "
            "Set {0} to false, or remove the voices from {1} and {2}.",
            "keep_audio",
            "voice_ids",
            "elements",
        )


class KlingV4FlashImageToVideoConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "kling/v4/flash/image-to-video"
    prompt: str | None = Field(
        default=None,
        max_length=26000,
        description="Optional text prompt describing the shot.",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    start_image_url: str = Field(
        ...,
        description=(
            "Image to use as the first frame of the video. Flash does not take an end "
            "frame.\n\nMax file size: 30.0MB, Min width: 300px, Min height: 300px, Min "
            "aspect ratio: 0.40, Max aspect ratio: 2.50, Timeout: 20.0s"
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    duration: int = Field(
        default=5,
        ge=3,
        le=20,
        description="Video duration in seconds (3-20).",
        json_schema_extra={"ui": {"important": True}},
    )
    resolution: Literal["720p"] = Field(
        default="720p",
        description="Output resolution. Flash is 720p only.",
        json_schema_extra={"ui": {"important": True}},
    )


class KlingV4FlashTextToVideoConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "kling/v4/flash/text-to-video"
    prompt: str = Field(
        ...,
        max_length=26000,
        description="Text prompt for video generation.",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    duration: int = Field(
        default=5,
        ge=3,
        le=20,
        description="Video duration in seconds (3-20).",
        json_schema_extra={"ui": {"important": True}},
    )
    resolution: Literal["720p"] = Field(
        default="720p",
        description="Output resolution. Flash is 720p only.",
        json_schema_extra={"ui": {"important": True}},
    )
    aspect_ratio: KlingV4AspectRatio = Field(
        default="16:9",
        description="Aspect ratio of the generated video.",
        json_schema_extra={"ui": {"important": True}},
    )


class KlingV4FlashVideoToVideoConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "kling/v4/flash/video-to-video"
    prompt: str = Field(
        ...,
        max_length=26000,
        description="Edit instruction. Reference the source video as @Video1.",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    video_url: str = Field(
        ...,
        description=(
            "The video to edit (3-20s), referenced as @Video1.\n\nMax file size: 300.0MB, "
            "Min width: 700px, Min height: 700px, Max width: 4553px, Max height: 4553px, "
            "Min aspect ratio: 0.40, Max aspect ratio: 2.50, Min duration: 3.0s, Max "
            "duration: 20.05s, Min FPS: 23.9, Max FPS: 60.05, Timeout: 30.0s"
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    image_urls: list[str] | None = Field(
        default=None,
        max_length=10,
        description="Reference images, referenced as @Image1, @Image2, ... (max 10).",
        json_schema_extra={"ui": {"important": True}},
    )
    video_urls: list[str] | None = Field(
        default=None,
        max_length=4,
        description=(
            "Reference videos, referenced as @Video2, @Video3, ... (max 4). The source, "
            "reference and element videos must total at most 20s."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    elements: list[KlingV4FlashElement] | None = Field(
        default=None,
        max_length=7,
        description=(
            "Characters/objects, referenced as @Element1, @Element2, ... (max 7). Up to 3"
            " may be video elements. Flash does not accept voices."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    keep_audio: bool = Field(
        default=False,
        description=(
            "Keep the original audio of the source video instead of generating new audio."
            " Cannot be combined with voices."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    duration: int | None = Field(
        default=None,
        ge=3,
        le=20,
        description="Output duration in seconds (3-20). Defaults to the source video's length.",
        json_schema_extra={"ui": {"important": True}},
    )
    resolution: Literal["720p"] = Field(
        default="720p",
        description="Output resolution. Flash is 720p only.",
        json_schema_extra={"ui": {"important": True}},
    )

    @model_validator(mode="after")
    def validate_kling_v4_flash_constraints(self) -> Self:
        limit_video_elements(self.elements)
        return self


class KlingV4ImageToVideoConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "kling/v4/image-to-video"
    prompt: str | None = Field(
        default=None,
        max_length=26000,
        description=(
            "Optional text prompt. Leave empty (and omit multi_prompt) to animate the "
            "frames without one."
        ),
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    start_image_url: str = Field(
        ...,
        description=(
            "Image to use as the first frame of the video.\n\nMax file size: 30.0MB, Min "
            "width: 300px, Min height: 300px, Min aspect ratio: 0.40, Max aspect ratio: "
            "2.50, Timeout: 20.0s"
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    middle_image_urls: list[str] | None = Field(
        default=None,
        max_length=8,
        description="Ordered keyframes between the first and last frames (max 8).",
        json_schema_extra={"ui": {"important": True}},
    )
    end_image_url: str | None = Field(
        default=None,
        description="Image to use as the last frame of the video.",
        json_schema_extra={"ui": {"important": True}},
    )
    multi_prompt: list[KlingV4Shot] | None = Field(
        default=None,
        min_length=1,
        description=(
            "Per-shot prompts for multi-shot generation. The video duration is the sum of"
            " the shot durations."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    duration: int = Field(
        default=5,
        ge=3,
        le=30,
        description="Video duration in seconds (3-30).",
        json_schema_extra={"ui": {"important": True}},
    )
    resolution: KlingV4Resolution = Field(
        default="1080p",
        description="Output resolution.",
        json_schema_extra={"ui": {"important": True}},
    )
    hdr: bool = Field(
        default=False,
        description=(
            "Whether to output 10-bit HDR instead of SDR. Supported at 1080p and 4k only,"
            " and billed on top of the base rate."
        ),
        json_schema_extra={"ui": {"important": True}},
    )

    @model_validator(mode="after")
    def validate_kling_v4_constraints(self) -> Self:
        validate_hdr(self)
        validate_multi_prompt_duration(self.multi_prompt)
        return self


class KlingV4ReferenceToVideoConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "kling/v4/reference-to-video"
    prompt: str | None = Field(
        default=None,
        max_length=26000,
        description=(
            "Text prompt. Reference inputs as @Image1, @Video1, @Element1, etc. Either "
            "prompt or multi_prompt must be provided."
        ),
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    multi_prompt: list[KlingV4Shot] | None = Field(
        default=None,
        min_length=1,
        description=(
            "Per-shot prompts for multi-shot generation. The video duration is the sum of"
            " the shot durations."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    duration: int = Field(
        default=5,
        ge=3,
        le=30,
        description="Video duration in seconds (3-30).",
        json_schema_extra={"ui": {"important": True}},
    )
    start_image_url: str | None = Field(
        default=None,
        description=(
            "Optional image to use as the first frame. Counts toward the image reference limit."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    middle_image_urls: list[str] | None = Field(
        default=None,
        max_length=8,
        description=(
            "Optional ordered keyframes between the first and last frames (max 8). Count "
            "toward the image reference limit."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    end_image_url: str | None = Field(
        default=None,
        description=(
            "Optional image to use as the last frame. Counts toward the image reference limit."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    image_urls: list[str] | None = Field(
        default=None,
        max_length=10,
        description="Reference images, referenced as @Image1, @Image2, ... (max 10).",
        json_schema_extra={"ui": {"important": True}},
    )
    video_urls: list[str] | None = Field(
        default=None,
        max_length=5,
        description=(
            "Reference videos (3-30s each, 30s combined with element videos), referenced "
            "as @Video1, @Video2, ... (max 5)."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    elements: list[KlingV4Element] | None = Field(
        default=None,
        max_length=7,
        description=(
            "Characters/objects, referenced as @Element1, @Element2, ... (max 7). Up to 3"
            " elements may carry a voice_id and up to 3 may be video elements."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    voice_ids: list[str] | None = Field(
        default=None,
        max_length=3,
        description=(
            "Voices referenced in the prompt as @Voice1, @Voice2, ... (max 3, including "
            "voices bound to elements). Create one with "
            "https://fal.ai/models/fal-ai/kling-video/create-voice"
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    keep_audio: bool = Field(
        default=False,
        description=(
            "Keep the original audio of the first reference video (@Video1) instead of "
            "generating new audio. Cannot be combined with voices."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    resolution: KlingV4Resolution = Field(
        default="1080p",
        description="Output resolution.",
        json_schema_extra={"ui": {"important": True}},
    )
    hdr: bool = Field(
        default=False,
        description=(
            "Whether to output 10-bit HDR instead of SDR. Supported at 1080p and 4k only,"
            " and billed on top of the base rate."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    aspect_ratio: KlingV4ReferenceAspectRatio = Field(
        default="16:9",
        description="Aspect ratio of the generated video. 'auto' adapts it to the references.",
        json_schema_extra={"ui": {"important": True}},
    )

    @model_validator(mode="after")
    def validate_kling_v4_constraints(self) -> Self:
        validate_hdr(self)
        validate_multi_prompt_duration(self.multi_prompt)
        validate_prompt_choice(self, exclusive=False)
        validate_reference_limits(self)
        return self


class KlingV4TextToVideoConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "kling/v4/text-to-video"
    prompt: str | None = Field(
        default=None,
        max_length=26000,
        description="Text prompt. Either prompt or multi_prompt must be provided.",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    multi_prompt: list[KlingV4Shot] | None = Field(
        default=None,
        min_length=1,
        description=(
            "Per-shot prompts for multi-shot generation. The video duration is the sum of"
            " the shot durations."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    duration: int = Field(
        default=5,
        ge=3,
        le=30,
        description="Video duration in seconds (3-30).",
        json_schema_extra={"ui": {"important": True}},
    )
    resolution: KlingV4Resolution = Field(
        default="1080p",
        description="Output resolution.",
        json_schema_extra={"ui": {"important": True}},
    )
    hdr: bool = Field(
        default=False,
        description=(
            "Whether to output 10-bit HDR instead of SDR. Supported at 1080p and 4k only,"
            " and billed on top of the base rate."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    aspect_ratio: KlingV4AspectRatio = Field(
        default="16:9",
        description="Aspect ratio of the generated video.",
        json_schema_extra={"ui": {"important": True}},
    )

    @model_validator(mode="after")
    def validate_kling_v4_constraints(self) -> Self:
        validate_hdr(self)
        validate_multi_prompt_duration(self.multi_prompt)
        validate_prompt_choice(self, exclusive=False)
        return self


class KlingV4VideoToVideoEditConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "kling/v4/video-to-video/edit"
    prompt: str = Field(
        ...,
        max_length=26000,
        description="Edit instruction. Reference the source video as @Video1.",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    video_url: str = Field(
        ...,
        description=(
            "The video to edit (3-30s), referenced as @Video1.\n\nMax file size: 300.0MB, "
            "Min width: 700px, Min height: 700px, Max width: 4553px, Max height: 4553px, "
            "Min aspect ratio: 0.40, Max aspect ratio: 2.50, Min duration: 3.0s, Max "
            "duration: 30.05s, Min FPS: 23.9, Max FPS: 60.05, Timeout: 30.0s"
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    image_urls: list[str] | None = Field(
        default=None,
        max_length=10,
        description="Reference images, referenced as @Image1, @Image2, ...",
        json_schema_extra={"ui": {"important": True}},
    )
    video_urls: list[str] | None = Field(
        default=None,
        max_length=4,
        description=(
            "Reference videos, referenced as @Video2, @Video3, ... (max 4). The source, "
            "reference and element videos must total at most 30s."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    elements: list[KlingV4Element] | None = Field(
        default=None,
        max_length=7,
        description=(
            "Characters/objects, referenced as @Element1, @Element2, ... (max 7). Up to 3"
            " elements may carry a voice_id and up to 3 may be video elements."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    voice_ids: list[str] | None = Field(
        default=None,
        max_length=3,
        description=(
            "Voices referenced in the prompt as @Voice1, @Voice2, ... (max 3, including "
            "voices bound to elements). Create one with "
            "https://fal.ai/models/fal-ai/kling-video/create-voice"
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    start_image_url: str | None = Field(
        default=None,
        description=(
            "Optional image to use as the first frame. Counts toward the image reference limit."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    middle_image_urls: list[str] | None = Field(
        default=None,
        max_length=8,
        description=(
            "Optional ordered keyframes between the first and last frames (max 8). Count "
            "toward the image reference limit."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    end_image_url: str | None = Field(
        default=None,
        description=(
            "Optional image to use as the last frame. Counts toward the image reference limit."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    keep_audio: bool = Field(
        default=False,
        description=(
            "Keep the original audio of the source video instead of generating new audio."
            " Cannot be combined with voices."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    duration: int | None = Field(
        default=None,
        ge=3,
        le=30,
        description="Output duration in seconds (3-30). Defaults to the source video's length.",
        json_schema_extra={"ui": {"important": True}},
    )
    resolution: KlingV4Resolution = Field(
        default="1080p",
        description="Output resolution.",
        json_schema_extra={"ui": {"important": True}},
    )
    hdr: bool = Field(
        default=False,
        description=(
            "Whether to output 10-bit HDR instead of SDR. Supported at 1080p and 4k only,"
            " and billed on top of the base rate."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    aspect_ratio: KlingV4ReferenceAspectRatio | None = Field(
        default=None,
        description=(
            "Aspect ratio of the edited video. 'auto' adapts it to the inputs. Omit to "
            "follow the source video."
        ),
        json_schema_extra={"ui": {"important": True}},
    )

    @model_validator(mode="after")
    def validate_kling_v4_constraints(self) -> Self:
        validate_hdr(self)
        validate_reference_limits(self)
        return self
