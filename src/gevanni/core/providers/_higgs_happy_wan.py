"""Happy Wan and Happy Wan Prime video generation, editing, and extension."""

from typing import Annotated, ClassVar, Literal, Self

from pydantic import Field, model_validator

from gevanni.core.errors import FieldRuleError
from gevanni.core.providers._higgs_models import (
    HiggsfieldIntegerEnum,
    HiggsfieldModel,
    HiggsfieldURL,
)

_AspectRatio = Literal["auto", "21:9", "16:9", "4:3", "1:1", "3:4", "9:16"]
_OptionalFrame = Annotated[HiggsfieldURL, Field(json_schema_extra={"ui": {"important": True}})]
_SourceVideo = Annotated[
    HiggsfieldURL,
    Field(
        description="Source video up to 45 seconds.", json_schema_extra={"ui": {"important": True}}
    ),
]
_AudioReferences = Annotated[list[HiggsfieldURL], Field(min_length=1, max_length=10)]
_ImageReferences = Annotated[list[HiggsfieldURL], Field(min_length=1, max_length=50)]
_VideoReferences = Annotated[
    list[HiggsfieldURL],
    Field(min_length=1, max_length=10, description="Reference videos up to 45 seconds in total."),
]


class _HappyWan(HiggsfieldModel):
    output_modalities = ("video",)
    prompt: str = Field(
        min_length=1,
        max_length=25000,
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    duration: int = Field(default=5, ge=2, le=45)
    resolution: Literal["480p", "720p", "1080p"] = "1080p"
    generate_audio: bool = True


class _HappyWanWithAspectRatio(_HappyWan):
    aspect_ratio: _AspectRatio = "auto"


class HappyWanTextToVideo(_HappyWanWithAspectRatio):
    """Generate a video from text with Happy Wan."""

    app_id = "alibaba/happy-wan/text-to-video"

    mode: Literal["t2v"] = "t2v"


class HappyWanImageToVideo(_HappyWanWithAspectRatio):
    """Generate a video from a first frame, a last frame, or both with Happy Wan."""

    app_id = "alibaba/happy-wan/image-to-video"
    _reference_fields: ClassVar = ("image_url", "end_image_url")
    _input_choices = (("at_least_one_of", _reference_fields),)

    mode: Literal["i2v"] = "i2v"
    image_url: _OptionalFrame = Field(default_factory=lambda: None)
    end_image_url: _OptionalFrame = Field(default_factory=lambda: None)

    @model_validator(mode="after")
    def _require_frame(self) -> Self:
        if not (self.image_url or self.end_image_url):
            raise FieldRuleError.one_of(*self._reference_fields)
        return self


class HappyWanReferenceToVideo(_HappyWanWithAspectRatio):
    """Generate a video from image, video, or audio references with Happy Wan."""

    app_id = "alibaba/happy-wan/reference-to-video"
    _reference_fields: ClassVar = ("image_urls", "video_urls", "audio_urls")
    _input_choices = (("at_least_one_of", _reference_fields),)

    mode: Literal["omni_reference"] = "omni_reference"
    image_urls: _ImageReferences = Field(default_factory=list)
    video_urls: _VideoReferences = Field(default_factory=list)
    audio_urls: _AudioReferences = Field(default_factory=list)

    @model_validator(mode="after")
    def _require_reference(self) -> Self:
        if not (self.image_urls or self.video_urls or self.audio_urls):
            raise FieldRuleError.one_of(*self._reference_fields)
        return self


class HappyWanVideoEdit(_HappyWan):
    """Edit a video with Happy Wan, retaining its duration."""

    app_id = "alibaba/happy-wan/video-edit"

    mode: Literal["video_edit"] = "video_edit"
    duration: HiggsfieldIntegerEnum[Literal[-1]] = -1
    video_url: _SourceVideo
    image_urls: _ImageReferences = Field(default_factory=list)
    audio_urls: _AudioReferences = Field(default_factory=list)


class HappyWanVideoExtend(_HappyWan):
    """Extend the duration of a video with Happy Wan."""

    app_id = "alibaba/happy-wan/video-extend"

    mode: Literal["video_extend"] = "video_extend"
    video_url: _SourceVideo


class _HappyWanPrime(HiggsfieldModel):
    resolution: Literal["480p", "720p", "1080p", "4k"] = "1080p"
    dynamic_range: Literal["sdr", "hdr"] = Field(default_factory=lambda: None)

    @model_validator(mode="after")
    def _check_4k_options(self) -> Self:
        if self.dynamic_range and self.resolution != "4k":
            raise FieldRuleError(
                "{0} requires {1} to be 4k. Set {1} to 4k or omit {0}.",
                "dynamic_range",
                "resolution",
            )
        if self.resolution == "4k" and len(self.prompt) > 20000:
            raise FieldRuleError(
                "{0} can have at most 20000 characters when {1} is 4k. "
                "Shorten {0} or choose a lower {1}.",
                "prompt",
                "resolution",
            )
        return self


class _HappyWanPrimeWithAspectRatio(_HappyWanPrime):
    aspect_ratio: Literal[_AspectRatio, "UHD", "DCI"] = "auto"

    @model_validator(mode="after")
    def _check_4k_aspect_ratio(self) -> Self:
        if self.aspect_ratio in {"UHD", "DCI"} and self.resolution != "4k":
            raise FieldRuleError(
                "UHD and DCI in {0} require {1} to be 4k. Set {1} to 4k or change {0}.",
                "aspect_ratio",
                "resolution",
            )
        return self


class HappyWanPrimeTextToVideo(_HappyWanPrimeWithAspectRatio, HappyWanTextToVideo):
    """Generate a video from text with Happy Wan Prime."""

    app_id = "alibaba/happy-wan-prime/text-to-video"


class HappyWanPrimeImageToVideo(_HappyWanPrimeWithAspectRatio, HappyWanImageToVideo):
    """Generate a video from a first frame, a last frame, or both with Happy Wan Prime."""

    app_id = "alibaba/happy-wan-prime/image-to-video"


class HappyWanPrimeReferenceToVideo(_HappyWanPrimeWithAspectRatio, HappyWanReferenceToVideo):
    """Generate a video from image, video, or audio references with Happy Wan Prime."""

    app_id = "alibaba/happy-wan-prime/reference-to-video"


class HappyWanPrimeVideoEdit(_HappyWanPrime, HappyWanVideoEdit):
    """Edit a video with Happy Wan Prime, retaining its duration."""

    app_id = "alibaba/happy-wan-prime/video-edit"


class HappyWanPrimeVideoExtend(_HappyWanPrime, HappyWanVideoExtend):
    """Extend the duration of a video with Happy Wan Prime."""

    app_id = "alibaba/happy-wan-prime/video-extend"
