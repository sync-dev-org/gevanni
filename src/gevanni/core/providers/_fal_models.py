"""Typed image and video parameters for fal's representative model endpoints."""

import math
import re
from pathlib import Path
from types import UnionType
from typing import Annotated, Any, ClassVar, Literal, Self, Union, get_args, get_origin
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, model_validator

from gevanni.core.errors import FieldRuleError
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


def _resolve_inputs(
    value: Any,
    base_dir: Path,
    annotation: Any,
    *,
    url_field: bool = False,
    location: tuple[str | int, ...] = (),
) -> Any:
    """Resolve media references through the model's declared string fields."""
    origin = get_origin(annotation)
    if origin is Annotated:
        return _resolve_inputs(
            value, base_dir, get_args(annotation)[0], url_field=url_field, location=location
        )
    if origin in (Union, UnionType):
        for member in get_args(annotation):
            value = _resolve_inputs(value, base_dir, member, url_field=url_field, location=location)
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
                    location=(*location, name),
                )
        return resolved
    if isinstance(value, list) and origin is list:
        return [
            _resolve_inputs(
                item,
                base_dir,
                get_args(annotation)[0],
                url_field=url_field,
                location=(*location, index),
            )
            for index, item in enumerate(value)
        ]
    if not url_field or annotation is not str or not isinstance(value, str):
        return value
    parsed = urlparse(value)
    if value.startswith("data:") or (parsed.scheme in {"http", "https"} and parsed.netloc):
        return value
    path = (base_dir / Path(value).expanduser()).resolve()
    if path.is_file():
        return str(path)
    raise FieldRuleError(
        "{0} must be a public http or https URL or the path of an existing local file, "
        "but no file exists at {value}. Write a URL, or fix the path of the file in {0}.",
        location,
        value=value,
    )


class FalModel(Model, FileURLFields):
    @model_validator(mode="before")
    @classmethod
    def resolve_local_inputs(cls, value: Any, info: ValidationInfo) -> Any:
        return _resolve_inputs(value, (info.context or {}).get("base_dir", Path.cwd()), cls)


def _count(value: Any) -> int:
    if value is None:
        return 0
    return len(value) if isinstance(value, list) else 1


def limit_total(
    model: BaseModel, limit: int, *fields: str, unit: str = "files", when: str = ""
) -> None:
    """Reject more than `limit` items across fields; a field with one value counts as one."""
    count = sum(_count(getattr(model, field)) for field in fields)
    if count > limit:
        raise FieldRuleError(
            "{all_fields} together allow at most {limit} {unit}{when}, but they have {count}. "
            "Remove {unit} from {any_field}.",
            *fields,
            limit=limit,
            unit=unit,
            when=when,
            count=count,
        )


def limit_video_elements(elements: list[Any] | None, limit: int = 3) -> int:
    """Reject more than `limit` elements with a video; return how many have one."""
    videos = [
        ("elements", index, "video_url")
        for index, element in enumerate(elements or [])
        if element.video_url is not None
    ]
    if len(videos) > limit:
        raise FieldRuleError(
            "At most {limit} {elements} may have a video, but {all_fields} have values. "
            "Leave {any_field} empty so that at most {limit} {elements} {keep} a video.",
            *videos,
            limit=limit,
            elements="element" if limit == 1 else "elements",
            keep="keeps" if limit == 1 else "keep",
        )
    return len(videos)


def validate_kling_image_element(element: BaseModel) -> None:
    """A Kling image element needs a frontal image or reference images."""
    if element.frontal_image_url is None and element.reference_image_urls is None:
        raise FieldRuleError.one_of("frontal_image_url", "reference_image_urls")


def reject_element_images_with_video(element: BaseModel) -> None:
    """A Kling element's video is used instead of its images, so it takes one or the other."""
    images = [
        name
        for name in ("frontal_image_url", "reference_image_urls")
        if getattr(element, name) is not None
    ]
    if images and element.video_url is not None:
        raise FieldRuleError(
            "An element takes images or a video, not both, but {all_fields} have values. "
            "Leave {any_field} empty so that only images or only the video remain.",
            *images,
            "video_url",
        )


def validate_kling_combo_element(element: BaseModel) -> None:
    """A Kling element takes images or one video, and only a video element binds a voice."""
    has_video = element.video_url is not None
    if element.frontal_image_url is None and element.reference_image_urls is None and not has_video:
        raise FieldRuleError.one_of("frontal_image_url", "reference_image_urls", "video_url")
    reject_element_images_with_video(element)
    if element.voice_id is not None and not has_video:
        raise FieldRuleError(
            "{0} requires {1}, because only a video element binds a voice. "
            "Write a video in {1}, or leave {0} empty.",
            "voice_id",
            "video_url",
        )


def validate_prompt_choice(
    model: BaseModel, *, required: bool = True, exclusive: bool = True
) -> None:
    """A Kling job writes its prompt in prompt or as shots in multi_prompt."""
    if required and model.prompt is None and model.multi_prompt is None:
        raise FieldRuleError.one_of("prompt", "multi_prompt")
    if exclusive and model.prompt is not None and model.multi_prompt is not None:
        raise FieldRuleError.conflict("prompt", "multi_prompt")


_REFERENCE_TAGS = {"elements": "@Element", "image_urls": "@Image"}


def validate_prompt_references(model: BaseModel, *fields: str) -> None:
    """@ElementN and @ImageN in the prompts refer to entries that exist in the named fields."""
    prompts: list[tuple[str | tuple[str | int, ...], str]] = []
    if model.prompt is not None:
        prompts.append(("prompt", model.prompt))
    for index, shot in enumerate(getattr(model, "multi_prompt", None) or []):
        prompts.append((("multi_prompt", index, "prompt"), shot.prompt))
    for location, text in prompts:
        for field in fields:
            tag = _REFERENCE_TAGS[field]
            count = len(getattr(model, field) or [])
            for match in re.finditer(rf"{tag}(\d+)", text):
                index = int(match.group(1))
                if not 1 <= index <= count:
                    raise FieldRuleError(
                        "{0} refers to {tag}{index}, but {1} holds {count} {entries}. "
                        "Add entries to {1}, or change {tag}{index} in {0}.",
                        location,
                        field,
                        tag=tag,
                        index=index,
                        count=count,
                        entries="entry" if count == 1 else "entries",
                    )


class ImageSize(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    width: int = Field(default=512, gt=0, le=14142)
    height: int = Field(default=512, gt=0, le=14142)


class QwenImage3Common(FalModel):
    seed_field: ClassVar[str | None] = "seed"

    prompt: str = Field(
        min_length=1, max_length=5000, json_schema_extra={"ui": {"field": "textarea"}}
    )
    negative_prompt: str | None = Field(
        default="", max_length=500, json_schema_extra={"ui": {"field": "textarea"}}
    )
    image_size: ImageSizePreset | ImageSize = "square_hd"
    enable_prompt_expansion: bool = Field(
        default=True, json_schema_extra={"ui": {"important": True}}
    )
    seed: int | None = Field(default=None, ge=0, le=2147483647)
    enable_safety_checker: bool = True
    sync_mode: bool = False
    num_images: int = Field(default=1, ge=1, le=6)
    output_format: Literal["jpeg", "png", "webp"] = "png"

    @model_validator(mode="after")
    def validate_custom_image_size(self) -> Self:
        # fal's OpenAPI: "Total number of pixels must be between 512x512 and 2048x2048."
        limit_image_size(self, min_area=512 * 512, max_area=2048 * 2048)
        return self


class QwenImage3TextToImage(QwenImage3Common):
    app_id = "alibaba/qwen-image-3/text-to-image"


class QwenImage3Edit(QwenImage3Common):
    app_id = "alibaba/qwen-image-3/edit"

    image_size: ImageSizePreset | ImageSize | None = None
    # fal's OpenAPI: "Reference images for editing (1-3 images required)."
    image_urls: list[str] = Field(min_length=1, max_length=3)


class KlingFlashElement(FileURLFields):
    model_config = ConfigDict(extra="forbid", frozen=True)

    frontal_image_url: str | None = None
    reference_image_urls: list[str] | None = Field(default=None, min_length=1, max_length=3)
    video_url: str | None = None

    @model_validator(mode="after")
    def validate_element_kind(self) -> Self:
        # fal's OpenAPI: "A video of the element, used instead of images (3-8s)."
        reject_element_images_with_video(self)
        return self


class KlingV4FlashReferenceToVideo(FalModel):
    app_id = "kling/v4/flash/reference-to-video"

    prompt: str = Field(
        max_length=26000,
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    duration: int = Field(
        default=5,
        ge=3,
        le=20,
        json_schema_extra={"ui": {"important": True}},
    )
    start_image_url: str | None = Field(default=None, json_schema_extra={"ui": {"important": True}})
    image_urls: list[str] | None = Field(
        default=None,
        max_length=10,
        json_schema_extra={"ui": {"important": True}},
    )
    video_urls: list[str] | None = Field(
        default=None,
        max_length=5,
        json_schema_extra={"ui": {"important": True}},
    )
    elements: list[KlingFlashElement] | None = Field(
        default=None,
        max_length=7,
        json_schema_extra={"ui": {"important": True}},
    )
    keep_audio: bool = Field(default=False, json_schema_extra={"ui": {"important": True}})
    resolution: Literal["720p"] = Field(
        default="720p", json_schema_extra={"ui": {"important": True}}
    )
    aspect_ratio: Literal["auto", "16:9", "9:16", "1:1", "4:3", "3:4", "21:9"] = Field(
        default="16:9", json_schema_extra={"ui": {"important": True}}
    )

    @model_validator(mode="after")
    def reference_limits(self) -> Self:
        limit_video_elements(self.elements)
        limit_total(self, 10, "image_urls", "start_image_url", unit="images")
        return self


def limit_image_size(
    model: BaseModel,
    *,
    min_area: int | None = None,
    max_area: int | None = None,
    max_ratio: int | None = None,
    field: str = "image_size",
) -> None:
    """A custom size stays within its stated area and aspect ratio, named on both sides."""
    size = getattr(model, field)
    if not hasattr(size, "width"):
        return
    width, height, area = size.width, size.height, size.width * size.height
    if (min_area is not None and area < min_area) or (max_area is not None and area > max_area):
        bounds = (
            f"between {min_area} and {max_area}"
            if min_area is not None and max_area is not None
            else f"at least {min_area}"
            if min_area is not None
            else f"at most {max_area}"
        )
        raise FieldRuleError(
            "{0} and {1} give {area} pixels, but the image must have {bounds} pixels. "
            "Change {0} or {1}.",
            (field, "width"),
            (field, "height"),
            area=area,
            bounds=bounds,
        )
    if max_ratio is not None and max(width, height) > max_ratio * min(width, height):
        divisor = math.gcd(width, height)
        raise FieldRuleError(
            "{0} and {1} give an aspect ratio of {ratio}, but it must be within 1:{limit} and "
            "{limit}:1. Change {0} or {1}.",
            (field, "width"),
            (field, "height"),
            ratio=f"{width // divisor}:{height // divisor}",
            limit=max_ratio,
        )
