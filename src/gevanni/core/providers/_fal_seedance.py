"""Seedance parameters migrated from falx model definitions (00425e8)."""

from __future__ import annotations

from typing import Annotated, ClassVar, Literal, Self

from pydantic import Field, model_validator

from gevanni.core.errors import FieldRuleError
from gevanni.core.providers._fal_models import FalModel, Omittable, limit_total


def validate_reference_files(model: FalModel) -> None:
    """Reference files total at most 12, and audio references need an image or a video."""
    limit_total(model, 12, "image_urls", "video_urls", "audio_urls")
    if model.audio_urls and not model.image_urls and not model.video_urls:
        raise FieldRuleError(
            "{0} requires {1} or {2}. Write values in {1} or {2}, or leave {0} empty.",
            "audio_urls",
            "image_urls",
            "video_urls",
        )


class Seedance25FlashCommon(FalModel):
    output_modalities = ("video",)
    resolution: Literal["480p", "720p"] = Field(
        default="720p",
        description="Video resolution - 480p for faster generation, 720p for quality.",
        json_schema_extra={"ui": {"important": True}},
    )
    duration: Literal[
        "auto",
        "4",
        "5",
        "6",
        "7",
        "8",
        "9",
        "10",
        "11",
        "12",
        "13",
        "14",
        "15",
        "16",
        "17",
        "18",
        "19",
        "20",
        "21",
        "22",
        "23",
        "24",
        "25",
        "26",
        "27",
        "28",
        "29",
        "30",
    ] = Field(
        default="auto",
        description=(
            "Duration of the video in seconds. Supports 4 to 30 seconds, or auto to let "
            "the model decide based on the prompt."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    aspect_ratio: Literal["auto", "21:9", "16:9", "4:3", "1:1", "3:4", "9:16"] = Field(
        default="auto",
        description=(
            "The aspect ratio of the generated video. Use 16:9 for landscape, 9:16 for "
            "portrait/vertical, 1:1 for square, 21:9 for ultrawide cinematic, or auto "
            "to let the model decide."
        ),
    )
    generate_audio: bool = Field(
        default=True,
        description=(
            "Whether to generate synchronized audio for the video, including sound effects, "
            "ambient sounds, and lip-synced speech. The cost of video generation is the same "
            "regardless of whether audio is generated or not."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    bitrate_mode: Literal["standard", "high"] = Field(
        default="standard",
        description=(
            "Output bitrate mode. 'high' requests a higher-quality, larger-file encode from "
            "the model; 'standard' uses the default bitrate."
        ),
    )
    codec: Literal["auto", "H264", "H265"] = Field(
        default="auto",
        description=(
            "'auto' uses the default video codec; US backend output is kept unchanged. "
            "'H264' and 'H265' select H.264 and H.265 respectively."
        ),
    )
    output_format: Literal["mp4", "mov"] = Field(
        default="mp4",
        description=(
            "Output video format. 'mp4' is broadly compatible with browsers, mobile devices "
            "and media players. 'mov' targets professional post-production such as color "
            "grading, keying and compositing, but may not be supported by all players."
        ),
    )
    return_last_frame: bool = Field(
        default=False,
        description="If true, also return the last frame of the generated video as an image.",
    )
    end_user_id: str | None = Field(
        default=None,
        description="The unique user ID of the end user.",
        json_schema_extra={"ui": {"important": True}},
    )


class Seedance25FlashImageToVideoConfig(Seedance25FlashCommon):
    app_id: ClassVar[str] = "bytedance/seedance-2.5/flash/image-to-video"
    prompt: str | None = Field(
        default=None,
        description="The text prompt describing the desired motion and action for the video.",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    image_url: str = Field(
        ...,
        description=(
            "The URL of the starting frame image to animate. Supported formats: JPEG, PNG, "
            "WebP, BMP, TIFF, GIF, HEIC, HEIF. Max 30 MB."
        ),
    )
    end_image_url: str | None = Field(
        default=None,
        description=(
            "The URL of the image to use as the last frame of the video. When provided, "
            "the generated video will transition from the starting image to this ending "
            "image. Supported formats: JPEG, PNG, WebP, BMP, TIFF, GIF, HEIC, HEIF. Max 30 MB."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    aspect_ratio: Literal["auto"] = Field(
        default="auto",
        description='The aspect ratio of the generated video. Always "auto" for image-to-video',
    )


class Seedance25FlashReferenceToVideoConfig(Seedance25FlashCommon):
    seed_field: ClassVar[str | None] = "seed"

    app_id: ClassVar[str] = "bytedance/seedance-2.5/flash/reference-to-video"
    prompt: str | None = Field(
        default=None,
        description="The text prompt used to generate the video.",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    task: Literal["auto", "reference", "editing", "extension"] = Field(
        default="reference",
        description=(
            "The type of video generation task. Reference uses the supplied media as guidance. "
            "Editing modifies a reference video and automatically coerces aspect_ratio and "
            "duration to auto. Extension continues a reference video and automatically coerces "
            "aspect_ratio to auto. Auto leaves the task type unset so the model decides it from "
            "the prompt and references."
        ),
    )
    image_urls: list[str] = Field(
        default_factory=list,
        max_length=10,
        description=(
            "Reference images to guide video generation. Refer to them in the prompt as "
            "@Image1, @Image2, etc. Supported formats: JPG, PNG, WebP, BMP, TIFF, GIF, "
            "HEIC, HEIF. Max 30 MB per image. Up to 10 images."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    video_urls: list[str] = Field(
        default_factory=list,
        max_length=5,
        description=(
            "Reference videos to guide video generation. Refer to them in the prompt as "
            "@Video1, @Video2, etc. Supported formats: MP4, MOV. Up to 5 videos. Each "
            "video must be 1.8 to 30.2 seconds and no larger than 200 MB; combined duration "
            "must not exceed 30.2 seconds. An extension with a single video accepts up to "
            "120 seconds; only its last 30.2 seconds are sent to the model. Dimensions must "
            "be 300 to 6,000 pixels per side, aspect ratio 0.4 to 2.5, and frame rate 24 to 60 FPS."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    audio_urls: list[str] = Field(
        default_factory=list,
        max_length=5,
        description=(
            "Reference audio to guide video generation. Refer to them in the prompt as "
            "@Audio1, @Audio2, etc. Supported formats: MP3, WAV. Up to 5 files. Each file "
            "must be 1.8 to 30.2 seconds and no larger than 15 MB; combined duration must "
            "not exceed 30.2 seconds."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    seed: int | None = Field(
        default=None,
        description=(
            "Random seed for reproducibility. Note that results may still vary slightly "
            "even with the same seed."
        ),
    )


class Seedance25FlashTextToVideoConfig(Seedance25FlashCommon):
    app_id: ClassVar[str] = "bytedance/seedance-2.5/flash/text-to-video"
    prompt: str = Field(
        ...,
        description="The text prompt used to generate the video",
        json_schema_extra={"ui": {"field": "textarea"}},
    )


class Seedance25ImageToVideoConfig(FalModel):
    output_modalities = ("video",)
    app_id: ClassVar[str] = "bytedance/seedance-2.5/image-to-video"
    prompt: str | None = Field(
        default=None,
        description="The text prompt describing the desired motion and action for the video.",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    image_url: str = Field(
        ...,
        description=(
            "The URL of the starting frame image to animate. Supported formats: JPEG, PNG, "
            "WebP. Max 30 MB."
        ),
    )
    end_image_url: str | None = Field(
        default=None,
        description=(
            "The URL of the image to use as the last frame of the video. When provided, "
            "the generated video will transition from the starting image to this ending "
            "image. Supported formats: JPEG, PNG, WebP. Max 30 MB."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    resolution: Literal["480p", "720p", "1080p", "4k"] = Field(
        default="720p",
        description=(
            "Video resolution - 480p for faster generation, 720p for balance, "
            "1080p for high quality, 4k for highest quality."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    duration: Literal[
        "auto",
        "4",
        "5",
        "6",
        "7",
        "8",
        "9",
        "10",
        "11",
        "12",
        "13",
        "14",
        "15",
        "16",
        "17",
        "18",
        "19",
        "20",
        "21",
        "22",
        "23",
        "24",
        "25",
        "26",
        "27",
        "28",
        "29",
        "30",
    ] = Field(
        default="auto",
        description=(
            "Duration of the video in seconds. Supports 4 to 30 seconds, or auto to let "
            "the model decide based on the prompt. All duration values are strings."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    aspect_ratio: Literal["auto"] = Field(
        default="auto",
        description='The aspect ratio of the generated video. Always "auto" for image-to-video.',
    )
    generate_audio: bool = Field(
        default=True,
        description=(
            "Whether to generate synchronized audio for the video, including sound effects, "
            "ambient sounds, and lip-synced speech. The cost of video generation is the same "
            "regardless of whether audio is generated or not."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    bitrate_mode: Literal["standard", "high"] = Field(
        default="standard",
        description=(
            "Output bitrate mode. 'high' requests a higher-quality, larger-file encode from "
            "the model; 'standard' uses the default bitrate."
        ),
    )
    codec: Literal["auto", "H264", "H265"] = Field(
        default="auto",
        description=(
            "'auto' uses the default video codec; US backend output is kept unchanged. "
            "'H264' and 'H265' select H.264 and H.265 respectively."
        ),
    )
    return_last_frame: bool = Field(
        default=False,
        description="If true, also return the last frame of the generated video as an image.",
    )
    draft: bool = Field(
        default=False,
        description=(
            "Generate a draft preview at 480p, overriding resolution. Returns a draft_id "
            "for completing the draft at 1080p or 4k within 14 days."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    output_format: Literal["mp4", "mov"] = Field(
        default="mp4",
        description=(
            "Output video format. 'mp4' is broadly compatible with browsers, mobile devices "
            "and media players. 'mov' targets professional post-production such as color "
            "grading, keying and compositing, but may not be supported by all players."
        ),
    )
    end_user_id: str | None = Field(
        default=None,
        description="The unique user ID of the end user.",
        json_schema_extra={"ui": {"important": True}},
    )


class Seedance25ReferenceToVideoConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = "seed"

    app_id: ClassVar[str] = "bytedance/seedance-2.5/reference-to-video"
    prompt: str | None = Field(
        default=None,
        description="The text prompt used to generate the video.",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    task: Literal["auto", "reference", "editing", "extension"] = Field(
        default="reference",
        description=(
            "The type of video generation task. Reference uses the supplied media as guidance. "
            "Editing modifies a reference video and automatically coerces aspect_ratio and "
            "duration to auto. Extension continues a reference video and automatically coerces "
            "aspect_ratio to auto. Auto leaves the task type unset so the model decides it "
            "from the prompt and references."
        ),
    )
    image_urls: list[str] = Field(
        default_factory=list,
        max_length=30,
        description=(
            "Reference images to guide video generation. Refer to them in the prompt as "
            "@Image1, @Image2, etc. Supported formats: JPG, PNG, WebP, BMP, TIFF, GIF, "
            "HEIC, HEIF. Max 30 MB per image. Up to 30 images. Total files across all "
            "modalities must not exceed 50."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    video_urls: list[str] = Field(
        default_factory=list,
        max_length=10,
        description=(
            "Reference videos to guide video generation. Refer to them in the prompt as "
            "@Video1, @Video2, etc. Supported formats: MP4, MOV. Up to 10 videos. Each "
            "video must be 1.8 to 30.2 seconds and no larger than 200 MB; combined duration "
            "must not exceed 30.2 seconds. An extension with a single video accepts up to "
            "120 seconds; only its last 30.2 seconds are sent to the model. Dimensions must "
            "be 300 to 6,000 pixels per side, aspect ratio 0.4 to 2.5, and frame rate 24 to 60 FPS."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    audio_urls: list[str] = Field(
        default_factory=list,
        max_length=10,
        description=(
            "Reference audio to guide video generation. Refer to them in the prompt as "
            "@Audio1, @Audio2, etc. Supported formats: MP3, WAV. Up to 10 files. Each file "
            "must be 1.8 to 30.2 seconds and no larger than 15 MB; combined duration must "
            "not exceed 30.2 seconds."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    resolution: Literal["480p", "720p", "1080p", "4k"] = Field(
        default="720p",
        description=(
            "Video resolution - 480p for faster generation, 720p for balance, "
            "1080p for high quality, 4k for highest quality."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    duration: Literal[
        "auto",
        "4",
        "5",
        "6",
        "7",
        "8",
        "9",
        "10",
        "11",
        "12",
        "13",
        "14",
        "15",
        "16",
        "17",
        "18",
        "19",
        "20",
        "21",
        "22",
        "23",
        "24",
        "25",
        "26",
        "27",
        "28",
        "29",
        "30",
    ] = Field(
        default="auto",
        description=(
            "Duration of the video in seconds. Supports 4 to 30 seconds, or auto to let "
            "the model decide based on the prompt. All duration values are strings."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    aspect_ratio: Literal["auto", "21:9", "16:9", "4:3", "1:1", "3:4", "9:16"] = Field(
        default="auto",
        description=(
            "The aspect ratio of the generated video. Use 16:9 for landscape, 9:16 for "
            "portrait/vertical, 1:1 for square, 21:9 for ultrawide cinematic, or auto "
            "to let the model decide."
        ),
    )
    generate_audio: bool = Field(
        default=True,
        description=(
            "Whether to generate synchronized audio for the video, including sound effects, "
            "ambient sounds, and lip-synced speech. The cost of video generation is the same "
            "regardless of whether audio is generated or not."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    bitrate_mode: Literal["standard", "high"] = Field(
        default="standard",
        description=(
            "Output bitrate mode. 'high' requests a higher-quality, larger-file encode from "
            "the model; 'standard' uses the default bitrate."
        ),
    )
    codec: Literal["auto", "H264", "H265"] = Field(
        default="auto",
        description=(
            "'auto' uses the default video codec; US backend output is kept unchanged. "
            "'H264' and 'H265' select H.264 and H.265 respectively."
        ),
    )
    return_last_frame: bool = Field(
        default=False,
        description="If true, also return the last frame of the generated video as an image.",
    )
    draft: bool = Field(
        default=False,
        description=(
            "Generate a draft preview at 480p, overriding resolution. Returns a draft_id "
            "for completing the draft at 1080p or 4k within 14 days."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    output_format: Literal["mp4", "mov"] = Field(
        default="mp4",
        description=(
            "Output video format. 'mp4' is broadly compatible with browsers, mobile devices "
            "and media players. 'mov' targets professional post-production such as color "
            "grading, keying and compositing, but may not be supported by all players."
        ),
    )
    seed: int | None = Field(
        default=None,
        description=(
            "Random seed for reproducibility. Note that results may still vary slightly "
            "even with the same seed."
        ),
    )
    end_user_id: str | None = Field(
        default=None,
        description="The unique user ID of the end user.",
        json_schema_extra={"ui": {"important": True}},
    )


class Seedance25TextToVideoConfig(FalModel):
    output_modalities = ("video",)
    app_id: ClassVar[str] = "bytedance/seedance-2.5/text-to-video"
    prompt: str = Field(
        ...,
        description="The text prompt used to generate the video.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    resolution: Literal["480p", "720p", "1080p", "4k"] = Field(
        default="720p",
        description=(
            "Video resolution - 480p for faster generation, 720p for balance, "
            "1080p for high quality, 4k for highest quality."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    duration: Literal[
        "auto",
        "4",
        "5",
        "6",
        "7",
        "8",
        "9",
        "10",
        "11",
        "12",
        "13",
        "14",
        "15",
        "16",
        "17",
        "18",
        "19",
        "20",
        "21",
        "22",
        "23",
        "24",
        "25",
        "26",
        "27",
        "28",
        "29",
        "30",
    ] = Field(
        default="auto",
        description=(
            "Duration of the video in seconds. Supports 4 to 30 seconds, or auto to let "
            "the model decide based on the prompt. All duration values are strings."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    aspect_ratio: Literal["auto", "21:9", "16:9", "4:3", "1:1", "3:4", "9:16"] = Field(
        default="auto",
        description=(
            "The aspect ratio of the generated video. Use 16:9 for landscape, 9:16 for "
            "portrait/vertical, 1:1 for square, 21:9 for ultrawide cinematic, or auto "
            "to let the model decide."
        ),
    )
    generate_audio: bool = Field(
        default=True,
        description=(
            "Whether to generate synchronized audio for the video, including sound effects, "
            "ambient sounds, and lip-synced speech. The cost of video generation is the same "
            "regardless of whether audio is generated or not."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    bitrate_mode: Literal["standard", "high"] = Field(
        default="standard",
        description=(
            "Output bitrate mode. 'high' requests a higher-quality, larger-file encode from "
            "the model; 'standard' uses the default bitrate."
        ),
    )
    codec: Literal["auto", "H264", "H265"] = Field(
        default="auto",
        description=(
            "'auto' uses the default video codec; US backend output is kept unchanged. "
            "'H264' and 'H265' select H.264 and H.265 respectively."
        ),
    )
    return_last_frame: bool = Field(
        default=False,
        description="If true, also return the last frame of the generated video as an image.",
    )
    draft: bool = Field(
        default=False,
        description=(
            "Generate a draft preview at 480p, overriding resolution. Returns a draft_id "
            "for completing the draft at 1080p or 4k within 14 days."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    output_format: Literal["mp4", "mov"] = Field(
        default="mp4",
        description=(
            "Output video format. 'mp4' is broadly compatible with browsers, mobile devices "
            "and media players. 'mov' targets professional post-production such as color "
            "grading, keying and compositing, but may not be supported by all players."
        ),
    )
    end_user_id: str | None = Field(
        default=None,
        description="The unique user ID of the end user.",
        json_schema_extra={"ui": {"important": True}},
    )


class Seedance25UsDraftCompleteConfig(FalModel):
    output_modalities = ("video",)
    app_id: ClassVar[str] = "bytedance/seedance-2.5/us/draft/complete"
    draft_id: str = Field(
        ...,
        min_length=1,
        max_length=8192,
        description=(
            "The draft_id returned with draft enabled. Valid for 14 days and only for "
            "the original caller."
        ),
    )
    resolution: Literal["1080p", "4k"] = Field(
        default="1080p",
        description="Resolution of the completed video: 1080p or 4k.",
    )
    codec: Literal["auto", "H264", "H265"] = Field(
        default="auto",
        description=(
            "'auto' uses the default video codec; US backend output is kept unchanged. "
            "'H264' and 'H265' select H.264 and H.265 respectively."
        ),
    )
    output_format: Literal["mp4", "mov"] = Field(
        default="mp4",
        description=(
            "Output video format. 'mp4' is broadly compatible with browsers, mobile devices "
            "and media players. 'mov' targets professional post-production such as color "
            "grading, keying and compositing, but may not be supported by all players."
        ),
    )


class SeedanceUsVideoConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = None

    resolution: Literal["480p", "720p", "1080p", "4k"] = Field(
        default="720p",
        description=(
            "Video resolution - 480p for faster generation, 720p for balance, "
            "1080p for high quality, 4k for highest quality."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    duration: Literal["auto", "4", "5", "6", "7", "8", "9", "10", "11", "12", "13", "14", "15"] = (
        Field(
            default="auto",
            description=(
                "Duration of the video in seconds. Supports 4 to 15 seconds, or auto to let "
                "the model decide based on the prompt."
            ),
            json_schema_extra={"ui": {"important": True}},
        )
    )
    aspect_ratio: Literal["auto", "21:9", "16:9", "4:3", "1:1", "3:4", "9:16"] = Field(
        default="auto",
        description=(
            "The aspect ratio of the generated video. Use 16:9 for landscape, 9:16 for "
            "portrait/vertical, 1:1 for square, 21:9 for ultrawide cinematic, or auto "
            "to let the model decide."
        ),
    )
    generate_audio: bool = Field(
        default=True,
        description=(
            "Whether to generate synchronized audio for the video, including sound effects, "
            "ambient sounds, and lip-synced speech. The cost of video generation is the same "
            "regardless of whether audio is generated or not."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    bitrate_mode: Literal["standard", "high"] = Field(
        default="standard",
        description=(
            "Output bitrate mode. 'high' requests a higher-quality, larger-file encode from "
            "the model; 'standard' uses the default bitrate."
        ),
    )
    codec: Literal["auto", "H264", "H265"] = Field(
        default="auto",
        description=(
            "'auto' uses the default video codec; US backend output is kept unchanged. "
            "'H264' and 'H265' select H.264 and H.265 respectively."
        ),
    )
    return_last_frame: bool = Field(
        default=False,
        description="If true, also return the last frame of the generated video as an image.",
    )
    end_user_id: str | None = Field(
        default=None,
        description="The unique user ID of the end user.",
        json_schema_extra={"ui": {"important": True}},
    )


class Seedance25UsVideoConfig(SeedanceUsVideoConfig):
    duration: Literal[
        "auto",
        "4",
        "5",
        "6",
        "7",
        "8",
        "9",
        "10",
        "11",
        "12",
        "13",
        "14",
        "15",
        "16",
        "17",
        "18",
        "19",
        "20",
        "21",
        "22",
        "23",
        "24",
        "25",
        "26",
        "27",
        "28",
        "29",
        "30",
    ] = Field(
        default="auto",
        description=(
            "Duration of the video in seconds. Supports 4 to 30 seconds, or auto to let "
            "the model decide based on the prompt."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    draft: bool = Field(
        default=False,
        description=(
            "Generate a draft preview at 480p, overriding resolution. Returns a draft_id "
            "for completing the draft at 1080p or 4k within 14 days."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    output_format: Literal["mp4", "mov"] = Field(
        default="mp4",
        description=(
            "Output video format. 'mp4' is broadly compatible with browsers, mobile devices "
            "and media players. 'mov' targets professional post-production such as color "
            "grading, keying and compositing, but may not be supported by all players."
        ),
    )


class Seedance25UsImageToVideoConfig(Seedance25UsVideoConfig):
    app_id: ClassVar[str] = "bytedance/seedance-2.5/us/image-to-video"
    prompt: str | None = Field(
        default=None,
        description="The text prompt describing the desired motion and action for the video.",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    image_url: str = Field(
        ...,
        description=(
            "The URL of the starting frame image to animate. Supported formats: JPEG, PNG, "
            "WebP, BMP, TIFF, GIF, HEIC, HEIF. Max 30 MB."
        ),
    )
    end_image_url: str | None = Field(
        default=None,
        description=(
            "The URL of the image to use as the last frame of the video. When provided, "
            "the generated video will transition from the starting image to this ending "
            "image. Supported formats: JPEG, PNG, WebP, BMP, TIFF, GIF, HEIC, HEIF. Max 30 MB."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    aspect_ratio: Literal["auto"] = Field(
        default="auto",
        description='The aspect ratio of the generated video. Always "auto" for image-to-video',
    )


class Seedance25UsReferenceToVideoConfig(Seedance25UsVideoConfig):
    seed_field: ClassVar[str | None] = "seed"

    app_id: ClassVar[str] = "bytedance/seedance-2.5/us/reference-to-video"
    prompt: str | None = Field(
        default=None,
        description="The text prompt used to generate the video.",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    task: Literal["auto", "reference", "editing", "extension"] = Field(
        default="reference",
        description=(
            "The type of video generation task. Reference uses the supplied media as guidance. "
            "Editing modifies a reference video and automatically coerces aspect_ratio and "
            "duration to auto. Extension continues a reference video and automatically coerces "
            "aspect_ratio to auto. Auto leaves the task type unset so the model decides it "
            "from the prompt and references."
        ),
    )
    image_urls: list[str] = Field(
        default_factory=list,
        max_length=30,
        description=(
            "Reference images to guide video generation. Refer to them in the prompt as "
            "@Image1, @Image2, etc. Supported formats: JPG, PNG, WebP, BMP, TIFF, GIF, "
            "HEIC, HEIF. Max 30 MB per image. Up to 30 images. Total files across all "
            "modalities must not exceed 50."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    video_urls: list[str] = Field(
        default_factory=list,
        max_length=10,
        description=(
            "Reference videos to guide video generation. Refer to them in the prompt as "
            "@Video1, @Video2, etc. Supported formats: MP4, MOV. Up to 10 videos. Each "
            "video must be 1.8 to 30.2 seconds and no larger than 200 MB; combined duration "
            "must not exceed 30.2 seconds. An extension with a single video accepts up to "
            "120 seconds; only its last 30.2 seconds are sent to the model. Dimensions must "
            "be 300 to 6,000 pixels per side, aspect ratio 0.4 to 2.5, and frame rate 24 to 60 FPS."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    audio_urls: list[str] = Field(
        default_factory=list,
        max_length=10,
        description=(
            "Reference audio to guide video generation. Refer to them in the prompt as "
            "@Audio1, @Audio2, etc. Supported formats: MP3, WAV. Up to 10 files. Each file "
            "must be 1.8 to 30.2 seconds and no larger than 15 MB; combined duration must "
            "not exceed 30.2 seconds."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    seed: int | None = Field(
        default=None,
        description=(
            "Random seed for reproducibility. Note that results may still vary slightly "
            "even with the same seed."
        ),
    )


class Seedance25UsTextToVideoConfig(Seedance25UsVideoConfig):
    app_id: ClassVar[str] = "bytedance/seedance-2.5/us/text-to-video"
    prompt: str = Field(
        ...,
        description="The text prompt used to generate the video",
        json_schema_extra={"ui": {"field": "textarea"}},
    )


class Seedance2FastImageToVideoConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "bytedance/seedance-2.0/fast/image-to-video"
    prompt: str = Field(
        ...,
        description="Text prompt describing the desired motion and action for the video.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    image_url: str = Field(
        ...,
        description=(
            "URL of the starting frame image to animate. Supported formats are JPEG, PNG, and WebP."
        ),
    )
    end_image_url: str | None = Field(
        default=None,
        description=(
            "URL of the image to use as the final frame. When provided, the video "
            "transitions from the starting image to this ending image."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    resolution: Literal["480p", "720p"] = Field(
        default="720p",
        description=(
            "Video resolution. 480p is faster and 720p balances speed and quality. "
            "Fast tier does not offer 1080p or 4k."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    duration: Literal["auto", "4", "5", "6", "7", "8", "9", "10", "11", "12", "13", "14", "15"] = (
        Field(
            default="auto",
            description=(
                "Duration of the generated video in seconds. "
                "Allowed values: '4', '5', '6', '7', '8', '9', '10', '11', '12', "
                "'13', '14', '15' (string) or 'auto' (string) to let the model decide "
                "based on the prompt."
            ),
            json_schema_extra={"ui": {"important": True}},
        )
    )
    aspect_ratio: Literal["auto", "21:9", "16:9", "4:3", "1:1", "3:4", "9:16"] = Field(
        default="auto",
        description=(
            "Aspect ratio of the generated video. Use auto to infer it from the input image."
        ),
    )
    generate_audio: bool = Field(
        default=True,
        description=(
            "Whether to generate synchronized audio, including sound effects, ambient "
            "sounds, and lip-synced speech."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    bitrate_mode: Literal["standard", "high"] = Field(
        default="standard",
        description=(
            "Output bitrate mode. high requests a higher-quality, larger-file encode; "
            "standard uses the default bitrate."
        ),
    )
    codec: Literal["auto", "H264", "H265"] = Field(
        default="auto",
        description=(
            "'auto' uses the default video codec; US backend output is kept unchanged. "
            "'H264' and 'H265' select H.264 and H.265 respectively."
        ),
    )
    return_last_frame: bool = Field(
        default=False,
        description="If true, also return the last frame of the generated video as an image.",
    )
    end_user_id: str | None = Field(
        default=None,
        description="Unique user ID of the end user.",
        json_schema_extra={"ui": {"important": True}},
    )


class Seedance2FastReferenceToVideoConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "bytedance/seedance-2.0/fast/reference-to-video"
    prompt: str = Field(
        ...,
        description="Text prompt used to generate the video.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    image_urls: list[str] = Field(
        default_factory=list,
        max_length=9,
        description=(
            "Reference images that guide video generation. Refer to them in the "
            "prompt as @Image1, @Image2, and so on."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    video_urls: list[str] = Field(
        default_factory=list,
        max_length=3,
        description=(
            "Reference videos that guide video generation. Refer to them in the "
            "prompt as @Video1, @Video2, and so on."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    audio_urls: list[str] = Field(
        default_factory=list,
        max_length=3,
        description=(
            "Reference audio files that guide video generation. Refer to them in the "
            "prompt as @Audio1, @Audio2, and so on; audio requires at least one image "
            "or video reference."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    resolution: Literal["480p", "720p"] = Field(
        default="720p",
        description=(
            "Video resolution. 480p is faster and 720p balances speed and quality. "
            "Fast tier does not offer 1080p or 4k."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    duration: Literal["auto", "4", "5", "6", "7", "8", "9", "10", "11", "12", "13", "14", "15"] = (
        Field(
            default="auto",
            description=(
                "Duration of the generated video in seconds. "
                "Allowed values: '4', '5', '6', '7', '8', '9', '10', '11', '12', "
                "'13', '14', '15' (string) or 'auto' (string) to let the model decide "
                "based on the prompt."
            ),
            json_schema_extra={"ui": {"important": True}},
        )
    )
    aspect_ratio: Literal["auto", "21:9", "16:9", "4:3", "1:1", "3:4", "9:16"] = Field(
        default="auto",
        description=(
            "Aspect ratio of the generated video. Use auto to let the model decide from the prompt."
        ),
    )
    generate_audio: bool = Field(
        default=True,
        description=(
            "Whether to generate synchronized audio, including sound effects, ambient "
            "sounds, and lip-synced speech."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    bitrate_mode: Literal["standard", "high"] = Field(
        default="standard",
        description=(
            "Output bitrate mode. high requests a higher-quality, larger-file encode; "
            "standard uses the default bitrate."
        ),
    )
    codec: Literal["auto", "H264", "H265"] = Field(
        default="auto",
        description=(
            "'auto' uses the default video codec; US backend output is kept unchanged. "
            "'H264' and 'H265' select H.264 and H.265 respectively."
        ),
    )
    return_last_frame: bool = Field(
        default=False,
        description="If true, also return the last frame of the generated video as an image.",
    )
    end_user_id: str | None = Field(
        default=None,
        description="Unique user ID of the end user.",
        json_schema_extra={"ui": {"important": True}},
    )

    @model_validator(mode="after")
    def validate_reference_file_constraints(self) -> Self:
        validate_reference_files(self)
        return self


class Seedance2FastTextToVideoConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "bytedance/seedance-2.0/fast/text-to-video"
    prompt: str = Field(
        ...,
        description="Text prompt used to generate the video.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    resolution: Literal["480p", "720p"] = Field(
        default="720p",
        description=(
            "Video resolution. 480p is faster and 720p balances speed and quality. "
            "Fast tier does not offer 1080p or 4k."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    duration: Literal["auto", "4", "5", "6", "7", "8", "9", "10", "11", "12", "13", "14", "15"] = (
        Field(
            default="auto",
            description=(
                "Duration of the generated video in seconds. "
                "Allowed values: '4', '5', '6', '7', '8', '9', '10', '11', '12', "
                "'13', '14', '15' (string) or 'auto' (string) to let the model decide "
                "based on the prompt."
            ),
            json_schema_extra={"ui": {"important": True}},
        )
    )
    aspect_ratio: Literal["auto", "21:9", "16:9", "4:3", "1:1", "3:4", "9:16"] = Field(
        default="auto",
        description=(
            "Aspect ratio of the generated video. Use auto to let the model decide from the prompt."
        ),
    )
    generate_audio: bool = Field(
        default=True,
        description=(
            "Whether to generate synchronized audio, including sound effects, ambient "
            "sounds, and lip-synced speech."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    bitrate_mode: Literal["standard", "high"] = Field(
        default="standard",
        description=(
            "Output bitrate mode. high requests a higher-quality, larger-file encode; "
            "standard uses the default bitrate."
        ),
    )
    codec: Literal["auto", "H264", "H265"] = Field(
        default="auto",
        description=(
            "'auto' uses the default video codec; US backend output is kept unchanged. "
            "'H264' and 'H265' select H.264 and H.265 respectively."
        ),
    )
    return_last_frame: bool = Field(
        default=False,
        description="If true, also return the last frame of the generated video as an image.",
    )
    end_user_id: str | None = Field(
        default=None,
        description="Unique user ID of the end user.",
        json_schema_extra={"ui": {"important": True}},
    )


class Seedance2ImageToVideoConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "bytedance/seedance-2.0/image-to-video"
    prompt: str = Field(
        ...,
        description="Text prompt describing the desired motion and action for the video.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    image_url: str = Field(
        ...,
        description=(
            "URL of the starting frame image to animate. Supported formats are JPEG, PNG, and WebP."
        ),
    )
    end_image_url: str | None = Field(
        default=None,
        description=(
            "URL of the image to use as the final frame. When provided, the video "
            "transitions from the starting image to this ending image."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    resolution: Literal["480p", "720p", "1080p", "4k"] = Field(
        default="720p",
        description=(
            "Video resolution. 480p is faster, 720p balances speed and quality, and "
            "1080p gives the highest quality."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    duration: Literal["auto", "4", "5", "6", "7", "8", "9", "10", "11", "12", "13", "14", "15"] = (
        Field(
            default="auto",
            description=(
                "Duration of the generated video in seconds. "
                "Allowed values: '4', '5', '6', '7', '8', '9', '10', '11', '12', "
                "'13', '14', '15' (string) or 'auto' (string) to let the model decide "
                "based on the prompt."
            ),
            json_schema_extra={"ui": {"important": True}},
        )
    )
    aspect_ratio: Literal["auto", "21:9", "16:9", "4:3", "1:1", "3:4", "9:16"] = Field(
        default="auto",
        description=(
            "Aspect ratio of the generated video. Use auto to infer it from the input image."
        ),
    )
    generate_audio: bool = Field(
        default=True,
        description=(
            "Whether to generate synchronized audio, including sound effects, ambient "
            "sounds, and lip-synced speech."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    bitrate_mode: Literal["standard", "high"] = Field(
        default="standard",
        description=(
            "Output bitrate mode. high requests a higher-quality, larger-file encode; "
            "standard uses the default bitrate."
        ),
    )
    codec: Literal["auto", "H264", "H265"] = Field(
        default="auto",
        description=(
            "'auto' uses the default video codec; US backend output is kept unchanged. "
            "'H264' and 'H265' select H.264 and H.265 respectively."
        ),
    )
    return_last_frame: bool = Field(
        default=False,
        description="If true, also return the last frame of the generated video as an image.",
    )
    end_user_id: str | None = Field(
        default=None,
        description="Unique user ID of the end user.",
        json_schema_extra={"ui": {"important": True}},
    )


class Seedance2MiniImageToVideoConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "bytedance/seedance-2.0/mini/image-to-video"
    prompt: str = Field(
        ...,
        description="Text prompt describing the desired motion and action for the video.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    image_url: str = Field(
        ...,
        description=(
            "URL of the starting frame image to animate. Supported formats are JPEG, PNG, and WebP."
        ),
    )
    end_image_url: str | None = Field(
        default=None,
        description=(
            "URL of the image to use as the final frame. When provided, the video "
            "transitions from the starting image to this ending image."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    resolution: Literal["480p", "720p"] = Field(
        default="720p",
        description=(
            "Video resolution. 480p is faster and 720p balances speed and quality. "
            "Mini tier does not offer 1080p or 4k."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    duration: Literal["auto", "4", "5", "6", "7", "8", "9", "10", "11", "12", "13", "14", "15"] = (
        Field(
            default="auto",
            description=(
                "Duration of the generated video in seconds. "
                "Allowed values: '4', '5', '6', '7', '8', '9', '10', '11', '12', "
                "'13', '14', '15' (string) or 'auto' (string) to let the model decide "
                "based on the prompt."
            ),
            json_schema_extra={"ui": {"important": True}},
        )
    )
    aspect_ratio: Literal["auto", "21:9", "16:9", "4:3", "1:1", "3:4", "9:16"] = Field(
        default="auto",
        description=(
            "Aspect ratio of the generated video. Use auto to infer it from the input image."
        ),
    )
    generate_audio: bool = Field(
        default=True,
        description=(
            "Whether to generate synchronized audio, including sound effects, ambient "
            "sounds, and lip-synced speech."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    codec: Literal["auto", "H264", "H265"] = Field(
        default="auto",
        description=(
            "'auto' uses the default video codec; US backend output is kept unchanged. "
            "'H264' and 'H265' select H.264 and H.265 respectively."
        ),
    )
    return_last_frame: bool = Field(
        default=False,
        description="If true, also return the last frame of the generated video as an image.",
    )
    end_user_id: str | None = Field(
        default=None,
        description="Unique user ID of the end user.",
        json_schema_extra={"ui": {"important": True}},
    )


class Seedance2MiniReferenceToVideoConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "bytedance/seedance-2.0/mini/reference-to-video"
    prompt: str = Field(
        ...,
        description="Text prompt used to generate the video.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    image_urls: list[str] = Field(
        default_factory=list,
        max_length=9,
        description=(
            "Reference images that guide video generation. Refer to them in the "
            "prompt as @Image1, @Image2, and so on."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    video_urls: list[str] = Field(
        default_factory=list,
        max_length=3,
        description=(
            "Reference videos that guide video generation. Refer to them in the "
            "prompt as @Video1, @Video2, and so on."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    audio_urls: list[str] = Field(
        default_factory=list,
        max_length=3,
        description=(
            "Reference audio files that guide video generation. Refer to them in the "
            "prompt as @Audio1, @Audio2, and so on; audio requires at least one image "
            "or video reference."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    resolution: Literal["480p", "720p"] = Field(
        default="720p",
        description=(
            "Video resolution. 480p is faster and 720p balances speed and quality. "
            "Mini tier does not offer 1080p or 4k."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    duration: Literal["auto", "4", "5", "6", "7", "8", "9", "10", "11", "12", "13", "14", "15"] = (
        Field(
            default="auto",
            description=(
                "Duration of the generated video in seconds. "
                "Allowed values: '4', '5', '6', '7', '8', '9', '10', '11', '12', "
                "'13', '14', '15' (string) or 'auto' (string) to let the model decide "
                "based on the prompt."
            ),
            json_schema_extra={"ui": {"important": True}},
        )
    )
    aspect_ratio: Literal["auto", "21:9", "16:9", "4:3", "1:1", "3:4", "9:16"] = Field(
        default="auto",
        description=(
            "Aspect ratio of the generated video. Use auto to let the model decide from the prompt."
        ),
    )
    generate_audio: bool = Field(
        default=True,
        description=(
            "Whether to generate synchronized audio, including sound effects, ambient "
            "sounds, and lip-synced speech."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    codec: Literal["auto", "H264", "H265"] = Field(
        default="auto",
        description=(
            "'auto' uses the default video codec; US backend output is kept unchanged. "
            "'H264' and 'H265' select H.264 and H.265 respectively."
        ),
    )
    return_last_frame: bool = Field(
        default=False,
        description="If true, also return the last frame of the generated video as an image.",
    )
    end_user_id: str | None = Field(
        default=None,
        description="Unique user ID of the end user.",
        json_schema_extra={"ui": {"important": True}},
    )

    @model_validator(mode="after")
    def validate_reference_file_constraints(self) -> Self:
        validate_reference_files(self)
        return self


class Seedance2MiniTextToVideoConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "bytedance/seedance-2.0/mini/text-to-video"
    prompt: str = Field(
        ...,
        description="Text prompt used to generate the video.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    resolution: Literal["480p", "720p"] = Field(
        default="720p",
        description=(
            "Video resolution. 480p is faster and 720p balances speed and quality. "
            "Mini tier does not offer 1080p or 4k."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    duration: Literal["auto", "4", "5", "6", "7", "8", "9", "10", "11", "12", "13", "14", "15"] = (
        Field(
            default="auto",
            description=(
                "Duration of the generated video in seconds. "
                "Allowed values: '4', '5', '6', '7', '8', '9', '10', '11', '12', "
                "'13', '14', '15' (string) or 'auto' (string) to let the model decide "
                "based on the prompt."
            ),
            json_schema_extra={"ui": {"important": True}},
        )
    )
    aspect_ratio: Literal["auto", "21:9", "16:9", "4:3", "1:1", "3:4", "9:16"] = Field(
        default="auto",
        description=(
            "Aspect ratio of the generated video. Use auto to let the model decide from the prompt."
        ),
    )
    generate_audio: bool = Field(
        default=True,
        description=(
            "Whether to generate synchronized audio, including sound effects, ambient "
            "sounds, and lip-synced speech."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    codec: Literal["auto", "H264", "H265"] = Field(
        default="auto",
        description=(
            "'auto' uses the default video codec; US backend output is kept unchanged. "
            "'H264' and 'H265' select H.264 and H.265 respectively."
        ),
    )
    return_last_frame: bool = Field(
        default=False,
        description="If true, also return the last frame of the generated video as an image.",
    )
    end_user_id: str | None = Field(
        default=None,
        description="Unique user ID of the end user.",
        json_schema_extra={"ui": {"important": True}},
    )


class Seedance2ReferenceToVideoConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "bytedance/seedance-2.0/reference-to-video"
    prompt: str = Field(
        ...,
        description="Text prompt used to generate the video.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    image_urls: list[str] = Field(
        default_factory=list,
        max_length=9,
        description=(
            "Reference images that guide video generation. Refer to them in the "
            "prompt as @Image1, @Image2, and so on."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    video_urls: list[str] = Field(
        default_factory=list,
        max_length=3,
        description=(
            "Reference videos that guide video generation. Refer to them in the "
            "prompt as @Video1, @Video2, and so on."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    audio_urls: list[str] = Field(
        default_factory=list,
        max_length=3,
        description=(
            "Reference audio files that guide video generation. Refer to them in the "
            "prompt as @Audio1, @Audio2, and so on; audio requires at least one image "
            "or video reference."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    resolution: Literal["480p", "720p", "1080p", "4k"] = Field(
        default="720p",
        description=(
            "Video resolution. 480p is faster, 720p balances speed and quality, and "
            "1080p gives the highest quality."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    duration: Literal["auto", "4", "5", "6", "7", "8", "9", "10", "11", "12", "13", "14", "15"] = (
        Field(
            default="auto",
            description=(
                "Duration of the generated video in seconds. "
                "Allowed values: '4', '5', '6', '7', '8', '9', '10', '11', '12', "
                "'13', '14', '15' (string) or 'auto' (string) to let the model decide "
                "based on the prompt."
            ),
            json_schema_extra={"ui": {"important": True}},
        )
    )
    aspect_ratio: Literal["auto", "21:9", "16:9", "4:3", "1:1", "3:4", "9:16"] = Field(
        default="auto",
        description=(
            "Aspect ratio of the generated video. Use auto to let the model decide from the prompt."
        ),
    )
    generate_audio: bool = Field(
        default=True,
        description=(
            "Whether to generate synchronized audio, including sound effects, ambient "
            "sounds, and lip-synced speech."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    bitrate_mode: Literal["standard", "high"] = Field(
        default="standard",
        description=(
            "Output bitrate mode. high requests a higher-quality, larger-file encode; "
            "standard uses the default bitrate."
        ),
    )
    codec: Literal["auto", "H264", "H265"] = Field(
        default="auto",
        description=(
            "'auto' uses the default video codec; US backend output is kept unchanged. "
            "'H264' and 'H265' select H.264 and H.265 respectively."
        ),
    )
    return_last_frame: bool = Field(
        default=False,
        description="If true, also return the last frame of the generated video as an image.",
    )
    end_user_id: str | None = Field(
        default=None,
        description="Unique user ID of the end user.",
        json_schema_extra={"ui": {"important": True}},
    )

    @model_validator(mode="after")
    def validate_reference_file_constraints(self) -> Self:
        validate_reference_files(self)
        return self


class Seedance2TextToVideoConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "bytedance/seedance-2.0/text-to-video"
    prompt: str = Field(
        ...,
        description="Text prompt used to generate the video.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    resolution: Literal["480p", "720p", "1080p", "4k"] = Field(
        default="720p",
        description=(
            "Video resolution. 480p is faster, 720p balances speed and quality, and "
            "1080p gives the highest quality."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    duration: Literal["auto", "4", "5", "6", "7", "8", "9", "10", "11", "12", "13", "14", "15"] = (
        Field(
            default="auto",
            description=(
                "Duration of the generated video in seconds. "
                "Allowed values: '4', '5', '6', '7', '8', '9', '10', '11', '12', "
                "'13', '14', '15' (string) or 'auto' (string) to let the model decide "
                "based on the prompt."
            ),
            json_schema_extra={"ui": {"important": True}},
        )
    )
    aspect_ratio: Literal["auto", "21:9", "16:9", "4:3", "1:1", "3:4", "9:16"] = Field(
        default="auto",
        description=(
            "Aspect ratio of the generated video. Use auto to let the model decide from the prompt."
        ),
    )
    generate_audio: bool = Field(
        default=True,
        description=(
            "Whether to generate synchronized audio, including sound effects, ambient "
            "sounds, and lip-synced speech."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    bitrate_mode: Literal["standard", "high"] = Field(
        default="standard",
        description=(
            "Output bitrate mode. high requests a higher-quality, larger-file encode; "
            "standard uses the default bitrate."
        ),
    )
    codec: Literal["auto", "H264", "H265"] = Field(
        default="auto",
        description=(
            "'auto' uses the default video codec; US backend output is kept unchanged. "
            "'H264' and 'H265' select H.264 and H.265 respectively."
        ),
    )
    return_last_frame: bool = Field(
        default=False,
        description="If true, also return the last frame of the generated video as an image.",
    )
    end_user_id: str | None = Field(
        default=None,
        description="Unique user ID of the end user.",
        json_schema_extra={"ui": {"important": True}},
    )


class Seedance2UsImageToVideoConfig(SeedanceUsVideoConfig):
    app_id: ClassVar[str] = "bytedance/seedance-2.0/us/image-to-video"
    prompt: str = Field(
        ...,
        description="The text prompt describing the desired motion and action for the video.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    image_url: str = Field(
        ...,
        description=(
            "The URL of the starting frame image to animate. Supported formats: JPEG, PNG, "
            "WebP, BMP, TIFF, GIF, HEIC, HEIF. Max 30 MB."
        ),
    )
    end_image_url: str | None = Field(
        default=None,
        description=(
            "The URL of the image to use as the last frame of the video. When provided, "
            "the generated video will transition from the starting image to this ending "
            "image. Supported formats: JPEG, PNG, WebP, BMP, TIFF, GIF, HEIC, HEIF. Max 30 MB."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    aspect_ratio: Literal["auto", "21:9", "16:9", "4:3", "1:1", "3:4", "9:16"] = Field(
        default="auto",
        description=(
            "The aspect ratio of the generated video. Use 16:9 for landscape, 9:16 for "
            "portrait/vertical, 1:1 for square, 21:9 for ultrawide cinematic, or auto "
            "to infer from the input image."
        ),
    )


class Seedance2UsReferenceToVideoConfig(SeedanceUsVideoConfig):
    app_id: ClassVar[str] = "bytedance/seedance-2.0/us/reference-to-video"
    prompt: str = Field(
        ...,
        description="The text prompt used to generate the video.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    image_urls: list[str] = Field(
        default_factory=list,
        max_length=9,
        description=(
            "Reference images to guide video generation. Refer to them in the prompt as "
            "@Image1, @Image2, etc. Supported formats: JPEG, PNG, WebP, BMP, TIFF, GIF, "
            "HEIC, HEIF. Max 30 MB per image. Up to 9 images. Total files across all "
            "modalities must not exceed 12."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    video_urls: list[str] = Field(
        default_factory=list,
        max_length=3,
        description=(
            "Reference videos to guide video generation. Refer to them in the prompt as "
            "@Video1, @Video2, etc. Supported formats: MP4, MOV. Up to 3 videos, combined "
            "duration must be between 2 and 15 seconds, total size under 50 MB. Each video "
            "must be between ~480p (640x640) and ~720p (834x1112) in resolution."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    audio_urls: list[str] = Field(
        default_factory=list,
        max_length=3,
        description=(
            "Reference audio to guide video generation. Refer to them in the prompt as "
            "@Audio1, @Audio2, etc. Supported formats: MP3, WAV. Up to 3 files, combined "
            "duration must not exceed 15 seconds. Max 15 MB per file. At least one "
            "reference image or video is required."
        ),
        json_schema_extra={"ui": {"important": True}},
    )

    @model_validator(mode="after")
    def validate_reference_file_constraints(self) -> Self:
        validate_reference_files(self)
        return self


class Seedance2UsTextToVideoConfig(SeedanceUsVideoConfig):
    app_id: ClassVar[str] = "bytedance/seedance-2.0/us/text-to-video"
    prompt: str = Field(
        ...,
        description="The text prompt used to generate the video",
        json_schema_extra={"ui": {"field": "textarea"}},
    )


class Seedance26VideoConfig(FalModel):
    output_modalities = ("video",)
    output_format: Literal["mp4", "mov"] = Field(
        default="mp4", description="Video container. MP4 suits playback and MOV suits editing."
    )
    aspect_ratio: Literal["auto", "21:9", "16:9", "4:3", "1:1", "3:4", "9:16"] = Field(
        default="auto", description="Video aspect ratio. Use auto to let the model choose."
    )
    resolution: Literal["720p", "1080p", "4k"] = Field(
        default="720p",
        description="Output video resolution.",
        json_schema_extra={"ui": {"important": True}},
    )
    duration: Literal[
        "auto",
        "4",
        "5",
        "6",
        "7",
        "8",
        "9",
        "10",
        "11",
        "12",
        "13",
        "14",
        "15",
        "16",
        "17",
        "18",
        "19",
        "20",
        "21",
        "22",
        "23",
        "24",
        "25",
        "26",
        "27",
        "28",
        "29",
        "30",
    ] = Field(
        default="auto",
        description="Video duration in seconds. Use auto to let the model choose.",
        json_schema_extra={"ui": {"important": True}},
    )
    bitrate_mode: Literal["standard", "high"] = Field(
        default="standard", description="Select high for higher quality and a larger file."
    )
    generate_audio: bool = Field(
        default=True,
        description="Generate synchronized audio with the video.",
        json_schema_extra={"ui": {"important": True}},
    )
    return_last_frame: bool = Field(
        default=False, description="Also return the video's last frame as an image."
    )
    end_user_id: str | None = Field(
        default_factory=lambda: None,
        description="Unique identifier of the end user.",
        json_schema_extra={"ui": {"important": True}},
    )
    codec: Literal["auto", "H264", "H265"] = Field(
        default="auto", description="Video codec. Use auto for the provider's default."
    )


class Seedance26TextToVideoConfig(Seedance26VideoConfig):
    app_id: ClassVar[str] = "bytedance/seedance-2.6/text-to-video"
    prompt: str = Field(
        description="Text describing the video to generate.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )


class Seedance26ImageToVideoConfig(Seedance26VideoConfig):
    app_id: ClassVar[str] = "bytedance/seedance-2.6/image-to-video"
    prompt: str | None = Field(
        default_factory=lambda: None,
        description="Text describing the motion and action.",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    image_url: str = Field(description="The image to animate as the starting frame.")
    end_image_url: str | None = Field(
        default_factory=lambda: None,
        description="Target image for the animation's final frame.",
        json_schema_extra={"ui": {"important": True}},
    )
    aspect_ratio: Literal["auto"] = Field(
        default="auto", description="The aspect ratio follows the input image."
    )


class Seedance26ReferenceToVideoConfig(Seedance26VideoConfig):
    app_id: ClassVar[str] = "bytedance/seedance-2.6/reference-to-video"
    seed_field = "seed"

    task: Literal["auto", "reference", "editing", "extension"] = Field(
        default="reference",
        description=(
            "Editing and extension use a reference video. The provider sets aspect_ratio to "
            "auto for both tasks and duration to auto for editing."
        ),
    )
    prompt: str | None = Field(
        default_factory=lambda: None,
        description="Text describing the video and how to use the references.",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    image_urls: Omittable[list[str]] = Field(
        max_length=30,
        description="Reference images in prompt order, starting with @Image1.",
        json_schema_extra={"ui": {"important": True}},
    )
    video_urls: Omittable[list[str]] = Field(
        max_length=10,
        description="Reference videos in prompt order, starting with @Video1.",
        json_schema_extra={"ui": {"important": True}},
    )
    audio_urls: Omittable[list[str]] = Field(
        max_length=10,
        description="Reference audio in prompt order, starting with @Audio1.",
        json_schema_extra={"ui": {"important": True}},
    )
    seed: int | None = Field(
        default_factory=lambda: None, description="Random seed for reproducibility."
    )

    @model_validator(mode="after")
    def require_video_for_video_tasks(self) -> Self:
        if self.task in ("editing", "extension") and not self.video_urls:
            raise FieldRuleError(
                '{0} "{task}" requires a video. Write a video URL in {1}, or change {0}.',
                "task",
                "video_urls",
                rule_kind="requires",
                task=self.task,
            )
        return self


Seedance26FlashResolution = Annotated[
    Literal["720p", "1080p"],
    Field(description="Output video resolution.", json_schema_extra={"ui": {"important": True}}),
]


class Seedance26FlashTextToVideoConfig(Seedance26TextToVideoConfig):
    app_id: ClassVar[str] = "bytedance/seedance-2.6/flash/text-to-video"
    resolution: Seedance26FlashResolution = "720p"


class Seedance26FlashImageToVideoConfig(Seedance26ImageToVideoConfig):
    app_id: ClassVar[str] = "bytedance/seedance-2.6/flash/image-to-video"
    resolution: Seedance26FlashResolution = "720p"


class Seedance26FlashReferenceToVideoConfig(Seedance26ReferenceToVideoConfig):
    app_id: ClassVar[str] = "bytedance/seedance-2.6/flash/reference-to-video"
    resolution: Seedance26FlashResolution = "720p"
    image_urls: Omittable[list[str]] = Field(
        max_length=10,
        description="Up to 10 reference images. Refer to them as @Image1, @Image2, and so on.",
        json_schema_extra={"ui": {"important": True}},
    )
    video_urls: Omittable[list[str]] = Field(
        max_length=5,
        description="Up to 5 reference videos. Refer to them as @Video1, @Video2, and so on.",
        json_schema_extra={"ui": {"important": True}},
    )
    audio_urls: Omittable[list[str]] = Field(
        max_length=5,
        description="Up to 5 reference audio files. Refer to them as @Audio1, @Audio2, and so on.",
        json_schema_extra={"ui": {"important": True}},
    )
