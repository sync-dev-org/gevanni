"""Typed image and video parameters for fal's representative model endpoints."""

from pathlib import Path
from types import UnionType
from typing import Annotated, Any, ClassVar, Literal, Self, Union, get_args, get_origin
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, model_validator

from gevanni.core.inputs import FileURLFields
from gevanni.core.models import Model

ImageSizePreset = Literal[
    "square_hd", "square", "portrait_4_3", "portrait_16_9", "landscape_4_3", "landscape_16_9"
]


def _is_url_field(name: str) -> bool:
    return name.lower().endswith(("url", "urls"))


def _is_local_input(value: Any) -> bool:
    return (
        isinstance(value, str)
        and not value.startswith("data:")
        and urlparse(value).scheme not in {"http", "https"}
    )


def _local_input_paths(value: Any, *, url_field: bool = False):
    """Use the same media field and URL rules as resolution and upload."""
    if isinstance(value, dict):
        for key, item in value.items():
            yield from _local_input_paths(item, url_field=_is_url_field(key))
    elif isinstance(value, list):
        for item in value:
            yield from _local_input_paths(item, url_field=url_field)
    elif url_field and _is_local_input(value):
        yield Path(value)


def _resolve_inputs(value: Any, base_dir: Path, annotation: Any, *, url_field: bool = False) -> Any:
    """Resolve media references through the model's declared string fields."""
    origin = get_origin(annotation)
    if origin is Annotated:
        return _resolve_inputs(value, base_dir, get_args(annotation)[0], url_field=url_field)
    if origin in (Union, UnionType):
        for member in get_args(annotation):
            value = _resolve_inputs(value, base_dir, member, url_field=url_field)
        return value
    if (
        isinstance(value, dict)
        and isinstance(annotation, type)
        and issubclass(annotation, BaseModel)
    ):
        resolved = value.copy()
        for name, field in annotation.model_fields.items():
            if name in value:
                resolved[name] = _resolve_inputs(
                    value[name],
                    base_dir,
                    field.annotation,
                    url_field=_is_url_field(name),
                )
        return resolved
    if isinstance(value, list) and origin is list:
        return [
            _resolve_inputs(item, base_dir, get_args(annotation)[0], url_field=url_field)
            for item in value
        ]
    if not url_field or annotation is not str or not isinstance(value, str):
        return value
    parsed = urlparse(value)
    if value.startswith("data:") or (parsed.scheme in {"http", "https"} and parsed.netloc):
        return value
    path = (base_dir / Path(value).expanduser()).resolve()
    if path.is_file():
        return str(path)
    raise ValueError(f"Input must be a public URL or local file path: {value}")


class FalModel(Model, FileURLFields):
    @model_validator(mode="before")
    @classmethod
    def resolve_local_inputs(cls, value: Any, info: ValidationInfo) -> Any:
        return _resolve_inputs(value, (info.context or {}).get("base_dir", Path.cwd()), cls)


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


class KlingFlashElement(FileURLFields):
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
