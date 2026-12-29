"""Typed image and video parameters for fal's representative model endpoints."""

import math
import re
from pathlib import Path
from typing import Annotated, Any, ClassVar, Literal, Self, TypeVar
from unicodedata import decimal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    GetPydanticSchema,
    ValidationError,
    ValidationInfo,
    model_validator,
)

from gevanni.core.errors import FieldRuleError
from gevanni.core.inputs import (
    UNREADABLE_LOCAL_FILE_MESSAGE,
    FileURLFields,
    ReferenceKind,
    UnreadableLocalFileError,
    http_reference_kind,
    is_file_url_field,
    resolve_local_path,
)
from gevanni.core.models import _PARAMETER_CONFIG, Model, map_input_strings

ImageSizePreset = Literal[
    "square_hd", "square", "portrait_4_3", "portrait_16_9", "landscape_4_3", "landscape_16_9"
]


def require_png_for_transparency(model: BaseModel) -> None:
    """Enforce the endpoint's PNG requirement for transparent output."""
    if model.background == "transparent" and model.output_format != "png":
        raise FieldRuleError(
            '{0} "transparent" requires {1} "png", but {1} is "{format}". '
            'Set {1} to "png", or choose another {0}.',
            "background",
            "output_format",
            format=model.output_format,
        )


T = TypeVar("T")
# Omission retains the Python default used by payload serialization. Explicit
# inputs use the inner schema, so Pydantic reports its normal field type error.
Omittable = Annotated[
    T | None,
    GetPydanticSchema(lambda source, handler: handler(source)["schema"]),
    Field(default_factory=lambda: None),
]


def _file_url_kind(value: str) -> ReferenceKind:
    return "url" if value.startswith("data:") else http_reference_kind(value)


def _is_local_input(value: Any) -> bool:
    return isinstance(value, str) and _file_url_kind(value) == "path"


def _local_input_paths(value: Any, *, url_field: bool = False):
    """Use the same media field and URL rules as resolution and upload."""
    if isinstance(value, dict):
        for key, item in value.items():
            yield from _local_input_paths(item, url_field=is_file_url_field(key))
    elif isinstance(value, list):
        for item in value:
            yield from _local_input_paths(item, url_field=url_field)
    elif url_field and _is_local_input(value):
        yield Path(value)


class FalParameterFields(BaseModel):
    """Nested parameters share the numeric constraints of a generation model."""

    model_config = _PARAMETER_CONFIG


class FalModel(Model, FileURLFields):
    _file_url_kind = staticmethod(_file_url_kind)

    @model_validator(mode="wrap")
    @classmethod
    def resolve_local_inputs(cls, value: Any, handler, info: ValidationInfo) -> Self:
        base_dir = (info.context or {}).get("base_dir") or Path.cwd()
        issues = []

        def resolve(reference, location, problem):
            if problem == "invalid_url":
                rule = FieldRuleError(
                    "{0} is not a valid public HTTP or HTTPS URL. Correct the host or port in {0}.",
                    location,
                )
            else:
                try:
                    path = resolve_local_path(reference, base_dir)
                except UnreadableLocalFileError:
                    rule = FieldRuleError(UNREADABLE_LOCAL_FILE_MESSAGE, location)
                else:
                    if path is not None:
                        return str(path)
                    rule = FieldRuleError(
                        "{0} must be a public http or https URL or the path of an existing local "
                        "file, but no file exists at {value}. Write a URL, or fix the path "
                        "of the file in {0}.",
                        location,
                        value=reference,
                    )
            issues.append(
                {
                    "type": "value_error",
                    "loc": (),
                    "input": reference,
                    "ctx": {"error": rule},
                }
            )
            return reference

        parameters = map_input_strings(cls, value, resolve)
        if not issues:
            return handler(parameters)
        try:
            handler(parameters)
        except ValidationError as error:
            issues.extend(error.errors(include_url=False))
        raise ValidationError.from_exception_data(cls.__name__, issues)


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


def validate_kling_storyboard(model: BaseModel) -> None:
    """Shots in multi_prompt stay within 15 seconds and exclude the options they cannot use."""
    if model.multi_prompt is None:
        return
    total = sum(int(shot.duration) for shot in model.multi_prompt)
    if total > 15:
        raise FieldRuleError(
            "The shot durations in {0} add up to {total} seconds, but they may add up "
            "to at most 15 seconds. Shorten or remove shots in {0}.",
            "multi_prompt",
            total=total,
        )
    shot_type = getattr(model, "shot_type", "customize")
    if shot_type != "customize":
        raise FieldRuleError(
            '{0} requires {1} to be "customize", but {1} is "{shot_type}". '
            'Set {1} to "customize", or leave {0} empty and write a single prompt.',
            "multi_prompt",
            "shot_type",
            shot_type=shot_type,
        )
    if getattr(model, "end_image_url", None) is not None:
        raise FieldRuleError.conflict("multi_prompt", "end_image_url")


_REFERENCE_TAGS = {"elements": "@Element", "image_urls": "@Image"}


def validate_prompt_references(
    model: BaseModel, *fields: str, alternate_tags: dict[str, str] | None = None
) -> None:
    """Check that numbered prompt tags refer to entries, including any supplied alternate tags."""
    prompts: list[tuple[str | tuple[str | int, ...], str]] = []
    if model.prompt is not None:
        prompts.append(("prompt", model.prompt))
    for index, shot in enumerate(getattr(model, "multi_prompt", None) or []):
        prompts.append((("multi_prompt", index, "prompt"), shot.prompt))
    for location, text in prompts:
        for field in fields:
            tags = re.escape(_REFERENCE_TAGS[field])
            if alternate_tags and field in alternate_tags:
                tags += "|" + re.escape(alternate_tags[field])
            count = len(getattr(model, field) or [])
            max_index = str(count)
            for match in re.finditer(rf"({tags})(\d+)", text):
                tag, number = match.groups()
                digits = number if number.isascii() else "".join(str(decimal(d)) for d in number)
                digits = digits.lstrip("0")
                # Decimal strings sort numerically by length and then by digits.
                if not (1, "1") <= (len(digits), digits) <= (len(max_index), max_index):
                    raise FieldRuleError(
                        "{0} refers to {tag}{number}, but {1} holds {count} {entries}, "
                        "numbered from 1. Add entries to {1}, or change {tag}{number} in {0}.",
                        location,
                        field,
                        tag=tag,
                        number=number,
                        count=count,
                        entries="entry" if count == 1 else "entries",
                    )


class ImageSize(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    width: int = Field(default=512, gt=0, le=14142)
    height: int = Field(default=512, gt=0, le=14142)


class QwenImage3Common(FalModel):
    output_modalities = ("image",)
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
    output_modalities = ("video",)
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
    round_to: int = 1,
) -> None:
    """A custom size stays within its stated area and aspect ratio, named on both sides."""
    size = getattr(model, field)
    if not hasattr(size, "width"):
        return
    width = ((size.width + round_to - 1) // round_to) * round_to
    height = ((size.height + round_to - 1) // round_to) * round_to
    area = width * height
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
