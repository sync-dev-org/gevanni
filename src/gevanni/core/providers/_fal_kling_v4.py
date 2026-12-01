"""Kling V4 parameters migrated from falx model definitions."""

from __future__ import annotations

from typing import ClassVar, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from gevanni.core.inputs import FileURLFields
from gevanni.core.providers._fal_models import FalModel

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


class KlingV4Element(KlingV4FlashElement):
    voice_id: str | None = Field(
        default=None,
        description=(
            "Voice bound to this element. Create one with "
            "https://fal.ai/models/fal-ai/kling-video/create-voice"
        ),
    )


def validate_hdr(resolution: str, hdr: bool) -> None:
    if hdr and resolution == "720p":
        raise ValueError("hdr requires 1080p or 4k resolution")


def validate_prompt_input(prompt: str | None, multi_prompt: list[KlingV4Shot] | None) -> None:
    if prompt is None and multi_prompt is None:
        raise ValueError("prompt or multi_prompt is required")


def validate_multi_prompt_duration(multi_prompt: list[KlingV4Shot] | None) -> None:
    if multi_prompt is not None and not 3 <= sum(shot.duration for shot in multi_prompt) <= 30:
        raise ValueError("multi_prompt total duration must be between 3 and 30 seconds")


def validate_reference_limits(
    elements: list[KlingV4FlashElement] | None,
    image_urls: list[str] | None,
    *,
    start_image_url: str | None = None,
    middle_image_urls: list[str] | None = None,
    end_image_url: str | None = None,
    voice_ids: list[str] | None = None,
    keep_audio: bool = False,
) -> None:
    if sum(element.video_url is not None for element in elements or []) > 3:
        raise ValueError("at most 3 video elements are allowed")

    image_count = (
        len(image_urls or [])
        + (start_image_url is not None)
        + len(middle_image_urls or [])
        + (end_image_url is not None)
    )
    if image_count > 10:
        raise ValueError("at most 10 image references, including keyframes, are allowed")

    voice_count = len(voice_ids or []) + sum(
        isinstance(element, KlingV4Element) and element.voice_id is not None
        for element in elements or []
    )
    if voice_count > 3:
        raise ValueError("at most 3 voices, including voices bound to elements, are allowed")
    if keep_audio and voice_count:
        raise ValueError("keep_audio cannot be combined with voices")


class KlingV4FlashImageToVideoConfig(FalModel):
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "kling/v4/flash/image-to-video"
    prompt: str | None = Field(
        default=None,
        max_length=26000,
        description="Optional text prompt describing the shot.",
    )
    start_image_url: str = Field(
        ...,
        description=(
            "Image to use as the first frame of the video. Flash does not take an end "
            "frame.\n\nMax file size: 30.0MB, Min width: 300px, Min height: 300px, Min "
            "aspect ratio: 0.40, Max aspect ratio: 2.50, Timeout: 20.0s"
        ),
    )
    duration: int = Field(
        default=5,
        ge=3,
        le=20,
        description="Video duration in seconds (3-20).",
    )
    resolution: Literal["720p"] = Field(
        default="720p",
        description="Output resolution. Flash is 720p only.",
    )


class KlingV4FlashTextToVideoConfig(FalModel):
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "kling/v4/flash/text-to-video"
    prompt: str = Field(
        ...,
        max_length=26000,
        description="Text prompt for video generation.",
    )
    duration: int = Field(
        default=5,
        ge=3,
        le=20,
        description="Video duration in seconds (3-20).",
    )
    resolution: Literal["720p"] = Field(
        default="720p",
        description="Output resolution. Flash is 720p only.",
    )
    aspect_ratio: KlingV4AspectRatio = Field(
        default="16:9",
        description="Aspect ratio of the generated video.",
    )


class KlingV4FlashVideoToVideoConfig(FalModel):
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "kling/v4/flash/video-to-video"
    prompt: str = Field(
        ...,
        max_length=26000,
        description="Edit instruction. Reference the source video as @Video1.",
    )
    video_url: str = Field(
        ...,
        description=(
            "The video to edit (3-20s), referenced as @Video1.\n\nMax file size: 300.0MB, "
            "Min width: 700px, Min height: 700px, Max width: 4553px, Max height: 4553px, "
            "Min aspect ratio: 0.40, Max aspect ratio: 2.50, Min duration: 3.0s, Max "
            "duration: 20.05s, Min FPS: 23.9, Max FPS: 60.05, Timeout: 30.0s"
        ),
    )
    image_urls: list[str] | None = Field(
        default=None,
        max_length=10,
        description="Reference images, referenced as @Image1, @Image2, ... (max 10).",
    )
    video_urls: list[str] | None = Field(
        default=None,
        max_length=4,
        description=(
            "Reference videos, referenced as @Video2, @Video3, ... (max 4). The source, "
            "reference and element videos must total at most 20s."
        ),
    )
    elements: list[KlingV4FlashElement] | None = Field(
        default=None,
        max_length=7,
        description=(
            "Characters/objects, referenced as @Element1, @Element2, ... (max 7). Up to 3"
            " may be video elements. Flash does not accept voices."
        ),
    )
    keep_audio: bool = Field(
        default=False,
        description=(
            "Keep the original audio of the source video instead of generating new audio."
            " Cannot be combined with voices."
        ),
    )
    duration: int | None = Field(
        default=None,
        ge=3,
        le=20,
        description="Output duration in seconds (3-20). Defaults to the source video's length.",
    )
    resolution: Literal["720p"] = Field(
        default="720p",
        description="Output resolution. Flash is 720p only.",
    )

    @model_validator(mode="after")
    def validate_kling_v4_flash_constraints(self) -> Self:
        validate_reference_limits(
            self.elements,
            self.image_urls,
            keep_audio=self.keep_audio,
        )
        return self


class KlingV4ImageToVideoConfig(FalModel):
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "kling/v4/image-to-video"
    prompt: str | None = Field(
        default=None,
        max_length=26000,
        description=(
            "Optional text prompt. Leave empty (and omit multi_prompt) to animate the "
            "frames without one."
        ),
    )
    start_image_url: str = Field(
        ...,
        description=(
            "Image to use as the first frame of the video.\n\nMax file size: 30.0MB, Min "
            "width: 300px, Min height: 300px, Min aspect ratio: 0.40, Max aspect ratio: "
            "2.50, Timeout: 20.0s"
        ),
    )
    middle_image_urls: list[str] | None = Field(
        default=None,
        max_length=8,
        description="Ordered keyframes between the first and last frames (max 8).",
    )
    end_image_url: str | None = Field(
        default=None,
        description="Image to use as the last frame of the video.",
    )
    multi_prompt: list[KlingV4Shot] | None = Field(
        default=None,
        min_length=1,
        description=(
            "Per-shot prompts for multi-shot generation. The video duration is the sum of"
            " the shot durations."
        ),
    )
    duration: int = Field(
        default=5,
        ge=3,
        le=30,
        description="Video duration in seconds (3-30).",
    )
    resolution: KlingV4Resolution = Field(
        default="1080p",
        description="Output resolution.",
    )
    hdr: bool = Field(
        default=False,
        description=(
            "Whether to output 10-bit HDR instead of SDR. Supported at 1080p and 4k only,"
            " and billed on top of the base rate."
        ),
    )

    @model_validator(mode="after")
    def validate_kling_v4_constraints(self) -> Self:
        validate_hdr(self.resolution, self.hdr)
        validate_multi_prompt_duration(self.multi_prompt)
        return self


class KlingV4ReferenceToVideoConfig(FalModel):
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "kling/v4/reference-to-video"
    prompt: str | None = Field(
        default=None,
        max_length=26000,
        description=(
            "Text prompt. Reference inputs as @Image1, @Video1, @Element1, etc. Either "
            "prompt or multi_prompt must be provided."
        ),
    )
    multi_prompt: list[KlingV4Shot] | None = Field(
        default=None,
        min_length=1,
        description=(
            "Per-shot prompts for multi-shot generation. The video duration is the sum of"
            " the shot durations."
        ),
    )
    duration: int = Field(
        default=5,
        ge=3,
        le=30,
        description="Video duration in seconds (3-30).",
    )
    start_image_url: str | None = Field(
        default=None,
        description=(
            "Optional image to use as the first frame. Counts toward the image reference limit."
        ),
    )
    middle_image_urls: list[str] | None = Field(
        default=None,
        max_length=8,
        description=(
            "Optional ordered keyframes between the first and last frames (max 8). Count "
            "toward the image reference limit."
        ),
    )
    end_image_url: str | None = Field(
        default=None,
        description=(
            "Optional image to use as the last frame. Counts toward the image reference limit."
        ),
    )
    image_urls: list[str] | None = Field(
        default=None,
        max_length=10,
        description="Reference images, referenced as @Image1, @Image2, ... (max 10).",
    )
    video_urls: list[str] | None = Field(
        default=None,
        max_length=5,
        description=(
            "Reference videos (3-30s each, 30s combined with element videos), referenced "
            "as @Video1, @Video2, ... (max 5)."
        ),
    )
    elements: list[KlingV4Element] | None = Field(
        default=None,
        max_length=7,
        description=(
            "Characters/objects, referenced as @Element1, @Element2, ... (max 7). Up to 3"
            " elements may carry a voice_id and up to 3 may be video elements."
        ),
    )
    voice_ids: list[str] | None = Field(
        default=None,
        max_length=3,
        description=(
            "Voices referenced in the prompt as @Voice1, @Voice2, ... (max 3, including "
            "voices bound to elements). Create one with "
            "https://fal.ai/models/fal-ai/kling-video/create-voice"
        ),
    )
    keep_audio: bool = Field(
        default=False,
        description=(
            "Keep the original audio of the first reference video (@Video1) instead of "
            "generating new audio. Cannot be combined with voices."
        ),
    )
    resolution: KlingV4Resolution = Field(
        default="1080p",
        description="Output resolution.",
    )
    hdr: bool = Field(
        default=False,
        description=(
            "Whether to output 10-bit HDR instead of SDR. Supported at 1080p and 4k only,"
            " and billed on top of the base rate."
        ),
    )
    aspect_ratio: KlingV4ReferenceAspectRatio = Field(
        default="16:9",
        description="Aspect ratio of the generated video. 'auto' adapts it to the references.",
    )

    @model_validator(mode="after")
    def validate_kling_v4_constraints(self) -> Self:
        validate_hdr(self.resolution, self.hdr)
        validate_multi_prompt_duration(self.multi_prompt)
        validate_prompt_input(self.prompt, self.multi_prompt)
        validate_reference_limits(
            self.elements,
            self.image_urls,
            start_image_url=self.start_image_url,
            middle_image_urls=self.middle_image_urls,
            end_image_url=self.end_image_url,
            voice_ids=self.voice_ids,
            keep_audio=self.keep_audio,
        )
        return self


class KlingV4TextToVideoConfig(FalModel):
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "kling/v4/text-to-video"
    prompt: str | None = Field(
        default=None,
        max_length=26000,
        description="Text prompt. Either prompt or multi_prompt must be provided.",
    )
    multi_prompt: list[KlingV4Shot] | None = Field(
        default=None,
        min_length=1,
        description=(
            "Per-shot prompts for multi-shot generation. The video duration is the sum of"
            " the shot durations."
        ),
    )
    duration: int = Field(
        default=5,
        ge=3,
        le=30,
        description="Video duration in seconds (3-30).",
    )
    resolution: KlingV4Resolution = Field(
        default="1080p",
        description="Output resolution.",
    )
    hdr: bool = Field(
        default=False,
        description=(
            "Whether to output 10-bit HDR instead of SDR. Supported at 1080p and 4k only,"
            " and billed on top of the base rate."
        ),
    )
    aspect_ratio: KlingV4AspectRatio = Field(
        default="16:9",
        description="Aspect ratio of the generated video.",
    )

    @model_validator(mode="after")
    def validate_kling_v4_constraints(self) -> Self:
        validate_hdr(self.resolution, self.hdr)
        validate_multi_prompt_duration(self.multi_prompt)
        validate_prompt_input(self.prompt, self.multi_prompt)
        return self


class KlingV4VideoToVideoEditConfig(FalModel):
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "kling/v4/video-to-video/edit"
    prompt: str = Field(
        ...,
        max_length=26000,
        description="Edit instruction. Reference the source video as @Video1.",
    )
    video_url: str = Field(
        ...,
        description=(
            "The video to edit (3-30s), referenced as @Video1.\n\nMax file size: 300.0MB, "
            "Min width: 700px, Min height: 700px, Max width: 4553px, Max height: 4553px, "
            "Min aspect ratio: 0.40, Max aspect ratio: 2.50, Min duration: 3.0s, Max "
            "duration: 30.05s, Min FPS: 23.9, Max FPS: 60.05, Timeout: 30.0s"
        ),
    )
    image_urls: list[str] | None = Field(
        default=None,
        max_length=10,
        description="Reference images, referenced as @Image1, @Image2, ...",
    )
    video_urls: list[str] | None = Field(
        default=None,
        max_length=4,
        description=(
            "Reference videos, referenced as @Video2, @Video3, ... (max 4). The source, "
            "reference and element videos must total at most 30s."
        ),
    )
    elements: list[KlingV4Element] | None = Field(
        default=None,
        max_length=7,
        description=(
            "Characters/objects, referenced as @Element1, @Element2, ... (max 7). Up to 3"
            " elements may carry a voice_id and up to 3 may be video elements."
        ),
    )
    voice_ids: list[str] | None = Field(
        default=None,
        max_length=3,
        description=(
            "Voices referenced in the prompt as @Voice1, @Voice2, ... (max 3, including "
            "voices bound to elements). Create one with "
            "https://fal.ai/models/fal-ai/kling-video/create-voice"
        ),
    )
    start_image_url: str | None = Field(
        default=None,
        description=(
            "Optional image to use as the first frame. Counts toward the image reference limit."
        ),
    )
    middle_image_urls: list[str] | None = Field(
        default=None,
        max_length=8,
        description=(
            "Optional ordered keyframes between the first and last frames (max 8). Count "
            "toward the image reference limit."
        ),
    )
    end_image_url: str | None = Field(
        default=None,
        description=(
            "Optional image to use as the last frame. Counts toward the image reference limit."
        ),
    )
    keep_audio: bool = Field(
        default=False,
        description=(
            "Keep the original audio of the source video instead of generating new audio."
            " Cannot be combined with voices."
        ),
    )
    duration: int | None = Field(
        default=None,
        ge=3,
        le=30,
        description="Output duration in seconds (3-30). Defaults to the source video's length.",
    )
    resolution: KlingV4Resolution = Field(
        default="1080p",
        description="Output resolution.",
    )
    hdr: bool = Field(
        default=False,
        description=(
            "Whether to output 10-bit HDR instead of SDR. Supported at 1080p and 4k only,"
            " and billed on top of the base rate."
        ),
    )
    aspect_ratio: KlingV4ReferenceAspectRatio | None = Field(
        default=None,
        description=(
            "Aspect ratio of the edited video. 'auto' adapts it to the inputs. Omit to "
            "follow the source video."
        ),
    )

    @model_validator(mode="after")
    def validate_kling_v4_constraints(self) -> Self:
        validate_hdr(self.resolution, self.hdr)
        validate_reference_limits(
            self.elements,
            self.image_urls,
            start_image_url=self.start_image_url,
            middle_image_urls=self.middle_image_urls,
            end_image_url=self.end_image_url,
            voice_ids=self.voice_ids,
            keep_audio=self.keep_audio,
        )
        return self
