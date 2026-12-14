"""Shared OpenAI Images API models, requests and synchronous response interpretation."""

import base64
from contextlib import ExitStack
from pathlib import Path
from typing import Annotated, Any, Literal, Self

import httpx
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    ValidationInfo,
    field_validator,
    model_validator,
)
from pydantic.json_schema import SkipJsonSchema

from gevanni.core.errors import FieldRuleError
from gevanni.core.http import RestClient
from gevanni.core.inputs import LocalFile, input_mime, resolve_local
from gevanni.core.media import Media
from gevanni.core.models import Model
from gevanni.core.providers.base import Interaction
from gevanni.core.results import InteractionReference


class RequestFields(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


def _important_without_default(schema: dict[str, Any]) -> None:
    schema.pop("default", None)
    schema["ui"] = {"important": True}


def local_file(path: LocalFile, info: ValidationInfo) -> LocalFile:
    base_dir = (info.context or {}).get("base_dir", Path.cwd())
    path = resolve_local(path, base_dir)
    if not path.is_file():
        raise ValueError(f"Local input file does not exist: {path}")
    return path


_EDIT_IMAGE_TYPES = {"image/png", "image/jpeg", "image/webp"}


def check_edit_images(model: BaseModel, field: str = "image") -> None:
    """Local edit images are 1 to 16 PNG, JPEG or WebP files."""
    value = getattr(model, field)
    if value is None:
        return
    paths = value if isinstance(value, list) else [value]
    if not 1 <= len(paths) <= 16:
        raise FieldRuleError(
            "{0} holds {count} files, but it takes 1 to 16. Give {0} between 1 and 16 images.",
            field,
            count=len(paths),
        )
    for index, path in enumerate(paths):
        if input_mime(path) not in _EDIT_IMAGE_TYPES:
            raise FieldRuleError(
                "{0} is not a PNG, JPEG or WebP file. "
                "Use a .png, .jpg, .jpeg or .webp file in {0}.",
                (field, index) if isinstance(value, list) else field,
            )


class ImageURL(RequestFields):
    image_url: HttpUrl


class GPTImageModel(Model):
    """Generate static PNG, JPEG or WebP images without source images."""

    prompt: str = Field(
        min_length=1, max_length=32000, json_schema_extra={"ui": {"field": "textarea"}}
    )
    n: int = Field(
        default=1, ge=1, le=10, strict=True, json_schema_extra={"ui": {"important": True}}
    )
    output_format: Literal["png", "jpeg", "webp"] = "png"
    size: Literal["auto", "1024x1024", "1536x1024", "1024x1536"] | None = Field(
        default=None, json_schema_extra={"ui": {"important": True}}
    )
    quality: Literal["auto", "low", "medium", "high"] | None = Field(
        default=None, json_schema_extra={"ui": {"important": True}}
    )
    background: Literal["auto", "transparent", "opaque"] | None = None
    output_compression: int | None = Field(default=None, ge=0, le=100, strict=True)
    moderation: Literal["auto", "low"] | None = None

    @model_validator(mode="after")
    def valid_output_options(self) -> Self:
        if self.background == "transparent" and self.output_format == "jpeg":
            raise FieldRuleError(
                '{0} "transparent" requires {1} "png" or "webp", but {1} is "jpeg". '
                'Set {1} to "png" or "webp", or choose another {0}.',
                "background",
                "output_format",
            )
        if self.output_compression is not None and self.output_format not in {"jpeg", "webp"}:
            raise FieldRuleError(
                '{0} requires {1} "jpeg" or "webp", but {1} is "{format}". '
                'Set {1} to "jpeg" or "webp", or leave {0} empty.',
                "output_compression",
                "output_format",
                format=self.output_format,
            )
        return self

    def _request(self) -> tuple[str, dict[str, Any]]:
        return "images/generations", {
            "model": self.app_id,
            **self.model_dump(mode="json", exclude_none=True),
        }


class GPTImageEditModel(GPTImageModel):
    """Edit images using either multipart local files or JSON URL references."""

    image: LocalFile | list[LocalFile] | SkipJsonSchema[None] = Field(
        default=None, json_schema_extra=_important_without_default
    )
    images: Annotated[list[ImageURL], Field(min_length=1, max_length=16)] | SkipJsonSchema[None] = (
        Field(
            default=None,
            json_schema_extra=_important_without_default,
        )
    )

    @field_validator("image")
    @classmethod
    def local_images(
        cls, value: LocalFile | list[LocalFile] | None, info: ValidationInfo
    ) -> LocalFile | list[LocalFile] | None:
        if value is None:
            return None
        paths = value if isinstance(value, list) else [value]
        resolved = [local_file(path, info) for path in paths]
        return resolved if isinstance(value, list) else resolved[0]

    @model_validator(mode="after")
    def valid_edit_inputs(self) -> Self:
        if self.image is None and self.images is None:
            raise FieldRuleError.one_of("image", "images")
        if self.image is not None and self.images is not None:
            raise FieldRuleError.conflict("image", "images")
        for name in ("image", "images"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise FieldRuleError(
                    "{0} is null, but it must hold edit inputs when it is given. "
                    "Write edit inputs in {0}, or leave {0} out of the job.",
                    name,
                )
        check_edit_images(self)
        return self

    def _request(self) -> tuple[str, dict[str, Any]]:
        return "images/edits", {
            "model": self.app_id.removesuffix("/edit"),
            **self.model_dump(mode="json", exclude_none=True, exclude={"image"}),
        }


class GPTImage25Sunburst(GPTImageModel):
    app_id = "gpt-image-2.5-sunburst"


class GPTImage25Flare(GPTImageModel):
    app_id = "gpt-image-2.5-flare"


class GPTImage2(GPTImageModel):
    app_id = "gpt-image-2"


class GPTImage25SunburstEdit(GPTImageEditModel):
    app_id = GPTImage25Sunburst.app_id + "/edit"


class GPTImage25FlareEdit(GPTImageEditModel):
    app_id = GPTImage25Flare.app_id + "/edit"


class GPTImage2Edit(GPTImageEditModel):
    app_id = GPTImage2.app_id + "/edit"


async def send_request(
    client: RestClient, path: str, body: dict[str, Any], files: list[tuple[str, LocalFile]]
) -> httpx.Response:
    """Post JSON, or the body as multipart form fields beside the named local file parts."""
    if not files:
        return await client.request("POST", path, json=body, create=True, generation=True)
    with ExitStack() as stack:
        parts = [
            (
                name,
                (
                    source.name,
                    stack.enter_context(source.open("rb")),
                    input_mime(source) or "application/octet-stream",
                ),
            )
            for name, source in files
        ]
        return await client.request(
            "POST",
            path,
            data={key: str(value) for key, value in body.items()},
            files=parts,
            create=True,
            generation=True,
        )


def completed_interaction(response: httpx.Response, parameters: Model, app_id: str) -> Interaction:
    """Interpret a synchronous response as decoded images, or else as its complete JSON value."""
    payload = response.json()
    metadata = {
        key: value for key, value in payload.items() if key not in {"data", "answers", "text"}
    }
    if "x-request-id" in response.headers:
        metadata["request_id"] = response.headers["x-request-id"]
    common = {
        "request_id": None,
        "status": "completed",
        "reference": InteractionReference(None, model=app_id),
        "metadata": metadata,
    }
    if isinstance(parameters, GPTImageModel):
        fmt = payload.get("output_format") or parameters.output_format
        mime = {"png": "image/png", "jpeg": "image/jpeg", "webp": "image/webp"}[fmt]
        media = tuple(
            Media(mime, data=base64.b64decode(item["b64_json"], validate=True))
            for item in payload.get("data", [])
        )
        return Interaction(**common, media=media)
    return Interaction(**common, value=payload)


async def create_image(
    client: RestClient, parameters: GPTImageModel, app_id: str, *, path_prefix: str = ""
) -> Interaction:
    """Generate or edit images below path_prefix, sending local edit inputs as image[] parts."""
    path, body = parameters._request()
    image = parameters.image if isinstance(parameters, GPTImageEditModel) else None
    images = image if isinstance(image, list) else [image]
    files = [("image[]", image) for image in images if image is not None]
    response = await send_request(client, path_prefix + path, body, files)
    return completed_interaction(response, parameters, app_id)
