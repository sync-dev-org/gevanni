"""Wan 3.0 and Wan 3.0 Prime video generation."""

from typing import Literal

from pydantic import Field

from gevanni.core.providers._higgs_models import HiggsfieldModel, HiggsfieldURL


class _Wan30(HiggsfieldModel):
    output_modalities = ("video",)
    seed_field = "seed"

    seed: int = Field(
        default_factory=lambda: None,
        ge=0,
        le=2147483647,
        description="The API accepts zero and forwards nonzero seeds to the model.",
    )
    prompt: str = Field(json_schema_extra={"ui": {"important": True, "field": "textarea"}})
    duration: int = Field(default=5, ge=2, le=30)
    resolution: Literal["480p", "720p", "1080p"] = "1080p"
    aspect_ratio: Literal["16:9", "4:3", "1:1", "3:4", "9:16", "adaptive"] = "adaptive"
    generate_audio: bool = True
    enable_thinking: bool = False


class Wan30TextToVideo(_Wan30):
    """Generate a video from text with Wan 3.0."""

    app_id = "alibaba/wan-3.0/text-to-video"


class Wan30ImageToVideo(_Wan30):
    """Animate a first frame with Wan 3.0."""

    app_id = "alibaba/wan-3.0/image-to-video"

    image_url: HiggsfieldURL = Field(json_schema_extra={"ui": {"important": True}})
    end_image_url: HiggsfieldURL = Field(default_factory=lambda: None)


class Wan30ReferenceToVideo(_Wan30):
    """Generate a video with optional image, video, audio, document, and webpage references."""

    app_id = "alibaba/wan-3.0/reference-to-video"

    file_url: HiggsfieldURL = Field(
        default_factory=lambda: None,
        description="Reference document URL. The API gives it priority over a webpage reference.",
    )
    link_url: HiggsfieldURL = Field(default_factory=lambda: None, description="Public webpage URL.")
    audio_urls: list[HiggsfieldURL] = Field(
        default_factory=list,
        max_length=5,
        description="WAV or MP3 references up to 30 seconds total.",
    )
    image_urls: list[HiggsfieldURL] = Field(
        default_factory=list, max_length=10, json_schema_extra={"ui": {"important": True}}
    )
    video_urls: list[HiggsfieldURL] = Field(
        default_factory=list,
        max_length=5,
        description="Video references of 1 to 30 seconds each and up to 30 seconds total.",
    )
    prompt_extend: bool = Field(
        default=False,
        description="Enable prompt rewriting. A document or webpage reference forces rewriting.",
    )


class Wan30PrimeTextToVideo(Wan30TextToVideo):
    """Generate a video from text with Wan 3.0 Prime."""

    app_id = "alibaba/wan-3.0-prime/text-to-video"


class Wan30PrimeImageToVideo(Wan30ImageToVideo):
    """Animate a first frame with Wan 3.0 Prime."""

    app_id = "alibaba/wan-3.0-prime/image-to-video"


class Wan30PrimeReferenceToVideo(Wan30ReferenceToVideo):
    """Generate a video with optional references using Wan 3.0 Prime."""

    app_id = "alibaba/wan-3.0-prime/reference-to-video"
