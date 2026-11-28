"""Typed image and video parameters for fal's representative model endpoints."""

from pathlib import Path
from typing import Any, ClassVar, Literal, Self
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, model_validator

from gevanni.models import Model

ImageSizePreset = Literal[
    "square_hd", "square", "portrait_4_3", "portrait_16_9", "landscape_4_3", "landscape_16_9"
]


def _resolve_inputs(value: Any, base_dir: Path, *, url_field: bool = False) -> Any:
    if isinstance(value, dict):
        return {
            key: _resolve_inputs(item, base_dir, url_field=key.lower().endswith(("url", "urls")))
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_resolve_inputs(item, base_dir, url_field=url_field) for item in value]
    if not url_field or value is None:
        return value
    if isinstance(value, str):
        parsed = urlparse(value)
        if parsed.scheme in {"http", "https"} and parsed.netloc:
            return value
        path = (base_dir / Path(value).expanduser()).resolve()
        if path.is_file():
            return str(path)
    raise ValueError(f"Input must be a public URL or local file path: {value}")


class FalModel(Model):
    @model_validator(mode="before")
    @classmethod
    def resolve_local_inputs(cls, value: Any, info: ValidationInfo) -> Any:
        return _resolve_inputs(value, (info.context or {}).get("base_dir", Path.cwd()))


class ImageSize(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    width: int = Field(default=512, gt=0, le=14142)
    height: int = Field(default=512, gt=0, le=14142)


class QwenImage3Common(FalModel):
    seed_field: ClassVar[str | None] = "seed"

    prompt: str = Field(min_length=1, max_length=5000)
    negative_prompt: str | None = Field(default="", max_length=500)
    image_size: ImageSizePreset | ImageSize = "square_hd"
    enable_prompt_expansion: bool = True
    seed: int | None = Field(default=None, ge=0, le=2147483647)
    enable_safety_checker: bool = True
    sync_mode: bool = False
    num_images: int = Field(default=1, ge=1, le=6)
    output_format: Literal["jpeg", "png", "webp"] = "png"


class QwenImage3TextToImage(QwenImage3Common):
    app_id = "alibaba/qwen-image-3/text-to-image"


class QwenImage3Edit(QwenImage3Common):
    app_id = "alibaba/qwen-image-3/edit"

    image_size: ImageSizePreset | ImageSize | None = None
    image_urls: list[str]


class KlingFlashElement(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    frontal_image_url: str | None = None
    reference_image_urls: list[str] | None = Field(default=None, min_length=1, max_length=3)
    video_url: str | None = None


class KlingV4FlashReferenceToVideo(FalModel):
    app_id = "kling/v4/flash/reference-to-video"

    prompt: str = Field(max_length=26000)
    duration: int = Field(default=5, ge=3, le=20)
    start_image_url: str | None = None
    image_urls: list[str] | None = Field(default=None, max_length=10)
    video_urls: list[str] | None = Field(default=None, max_length=5)
    elements: list[KlingFlashElement] | None = Field(default=None, max_length=7)
    keep_audio: bool = False
    resolution: Literal["720p"] = "720p"
    aspect_ratio: Literal["auto", "16:9", "9:16", "1:1", "4:3", "3:4", "21:9"] = "16:9"

    @model_validator(mode="after")
    def reference_limits(self) -> Self:
        if sum(element.video_url is not None for element in self.elements or []) > 3:
            raise ValueError("at most 3 video elements are allowed")
        if len(self.image_urls or []) + (self.start_image_url is not None) > 10:
            raise ValueError("at most 10 image references, including keyframes, are allowed")
        return self
