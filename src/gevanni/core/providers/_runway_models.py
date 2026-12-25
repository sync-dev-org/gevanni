"""Shared Runway model declarations.

Declare each model as a RunwayModel subclass with its endpoint (without /v1/)
and model_name. For a recipe, set model_name to None. Declare provider fields
with their original JSON names. Use ImageURI, VideoURI or AudioURI for
media-specific inputs. Specialize RunwayURI with the OpenAPI data URI string
for inputs that allow all supported media types. These declarations
also identify the input positions for the CLI and REST server.
Register the class in RunwayProvider.models and declare its dependencies in tach.toml.
"""

import re
from functools import partial
from pathlib import Path
from typing import Annotated, ClassVar, Literal, TypeVar
from urllib.parse import urlsplit

from pydantic import (
    AfterValidator,
    BeforeValidator,
    ConfigDict,
    Field,
    GetPydanticSchema,
    ValidationError,
    ValidationInfo,
    model_validator,
)
from pydantic_core import PydanticCustomError

from gevanni.core.errors import FieldRuleError
from gevanni.core.inputs import (
    INPUT_KIND,
    UNREADABLE_LOCAL_FILE_MESSAGE,
    LocalFile,
    ReferenceKind,
    UnreadableLocalFileError,
    input_mime,
    is_http_url,
    resolve_local_path,
    resolved_inputs,
)
from gevanni.core.models import Model, _OutputModality

_ENDPOINT_OUTPUT_MODALITIES: dict[str, tuple[_OutputModality, ...]] = {
    "audio_to_audio": ("audio",),
    "avatar_videos": ("video",),
    "character_performance": ("video",),
    "image_to_mesh": ("3d",),
    "image_to_vector": ("image",),
    "image_to_video": ("video",),
    "image_upscale": ("image",),
    "sound_effect": ("audio",),
    "speech_to_speech": ("audio",),
    "text_to_image": ("image",),
    "text_to_mesh": ("3d",),
    "text_to_music": ("audio",),
    "text_to_speech": ("audio",),
    "text_to_video": ("video",),
    "video_to_audio": ("audio",),
    "video_to_hdr": ("video",),
    "video_to_video": ("video",),
    "video_upscale": ("video",),
    "voice_dubbing": ("audio",),
    "voice_isolation": ("audio",),
}

# https://docs.dev.runwayml.com/assets/inputs/#type-specific-requirements
_MIME_TYPES = {
    "image": frozenset({"image/jpeg", "image/jpg", "image/png", "image/webp"}),
    "video": frozenset(
        {
            "video/mp4",
            "video/quicktime",
            "video/x-matroska",
            "video/webm",
            "video/3gpp",
            "video/ogg",
            "video/x-msvideo",
            "video/x-flv",
            "video/mpeg",
        }
    ),
    "audio": frozenset(
        {
            "audio/mpeg",
            "audio/mp3",
            "audio/wav",
            "audio/wave",
            "audio/x-wav",
            "audio/flac",
            "audio/x-flac",
            "audio/mp4",
            "audio/x-m4a",
            "audio/aac",
            "audio/x-aac",
        }
    ),
}
UPLOAD_MIME_TYPES = frozenset().union(*_MIME_TYPES.values())
_MEDIA_KIND = "gevanni.runway_media_kind"


def upload_mime(file: LocalFile) -> str | None:
    """Return the file's MIME type as Runway's input guide spells it."""
    mime = input_mime(file)
    return "video/x-matroska" if mime == "video/matroska" else mime


def _reference_kind(value: str) -> ReferenceKind:
    if value.startswith(("https://", "runway://", "data:")):
        return "url"
    return "invalid_url" if "://" in value else "path"


def _is_https_domain_url(value: str) -> bool:
    if not value.startswith("https://") or not is_http_url(value):
        return False
    host = (urlsplit(value).hostname or "").removesuffix(".")
    labels = host.split(".")
    # A numeric final label would admit IPv4. IPv6 literals cannot form DNS labels.
    return (
        len(host) <= 253
        and not labels[-1].isdigit()
        and all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label) for label in labels)
    )


def _allowed_mimes(kinds):
    if not kinds:
        return UPLOAD_MIME_TYPES
    return frozenset().union(*(_MIME_TYPES[kind] for kind in kinds))


def _validate_uri(value: str, location, kinds):
    if value.startswith("runway://"):
        return
    if value.startswith("data:"):
        header = re.match(r"data:([^;,]+);base64,.", value)
        if not header:
            raise FieldRuleError(
                "{0} is not a base64 data URI. Use data:<MIME>;base64,<payload> in {0}.",
                location,
            )
        if header[1].lower() not in _allowed_mimes(kinds):
            raise FieldRuleError(
                "{0} has an unsupported MIME type. Use a supported {media} MIME type in {0}.",
                location,
                media=" or ".join(sorted(kinds)) or "media",
            )
    elif not _is_https_domain_url(value):
        raise FieldRuleError(
            "{0} is not a valid Runway URL. Use an HTTPS URL with a domain name in {0}.",
            location,
        )


def _resolve_input(value, info: ValidationInfo):
    if isinstance(value, Path) or isinstance(value, str) and _reference_kind(value) == "path":
        directory = (info.context or {}).get("base_dir") or Path.cwd()
        try:
            local = resolve_local_path(value, directory)
        except UnreadableLocalFileError:
            template = UNREADABLE_LOCAL_FILE_MESSAGE
        else:
            if local is not None:
                return local
            template = "{0} does not point to an existing file. Correct the file path in {0}."
        raise PydanticCustomError(
            "runway_local_input", template, {"0": info.field_name, "template": template}
        )
    return value


def _mark_upload(source, handler):
    schema = handler(source)
    return {**schema, "metadata": {**schema.get("metadata", {}), INPUT_KIND: "file_url"}}


HTTPS = Annotated[str, Field(min_length=13, max_length=2048, pattern=r"^https:\/\/.*")]
UploadURI = Annotated[str, Field(min_length=13, max_length=5000, pattern=r"^runway:\/\/.*")]
DataURI = TypeVar("DataURI")
RunwayURI = Annotated[
    HTTPS | UploadURI | DataURI | LocalFile,
    BeforeValidator(_resolve_input),
    GetPydanticSchema(_mark_upload),
]


def _mark_media_kind(kind, source, handler):
    schema = handler(source)
    return {**schema, "metadata": {**schema.get("metadata", {}), _MEDIA_KIND: kind}}


def _media_uri(kind):
    data = Annotated[str, Field(min_length=13, max_length=5242880, pattern=rf"^data:{kind}\/.*")]
    return Annotated[RunwayURI[data], GetPydanticSchema(partial(_mark_media_kind, kind))]


ImageURI = _media_uri("image")
VideoURI = _media_uri("video")
AudioURI = _media_uri("audio")


def _check_prompt_length(value: str, info: ValidationInfo) -> str:
    if len(value.encode("utf-16-le", errors="surrogatepass")) > 2000:
        raise PydanticCustomError(
            "runway_prompt_length",
            "{field} is too long. Use at most 1000 UTF-16 code units in {field}.",
            {"field": info.field_name},
        )
    return value


VisualPrompt = Annotated[
    str, Field(min_length=1, max_length=1000), AfterValidator(_check_prompt_length)
]
Seed = Annotated[int, Field(ge=0, le=4294967295)]


class ContentModeration(Model):
    model_config = ConfigDict(strict=True)
    publicFigureThreshold: Literal["auto", "low"] = Field(default_factory=lambda: None)


class RunwayModel(Model):
    """Provider routing and validation shared by Runway's JSON request bodies."""

    model_config = ConfigDict(strict=True)
    endpoint: ClassVar[str]
    model_name: ClassVar[str | None]

    _file_url_kind = staticmethod(_reference_kind)

    @classmethod
    def __pydantic_init_subclass__(cls, **kwargs) -> None:
        super().__pydantic_init_subclass__(**kwargs)
        if "endpoint" in cls.__dict__ and "model_name" in cls.__dict__:
            cls.app_id = (
                cls.endpoint if cls.model_name is None else f"{cls.endpoint}/{cls.model_name}"
            )
        if "endpoint" in cls.__dict__ and "output_modalities" not in cls.__dict__:
            cls.output_modalities = _ENDPOINT_OUTPUT_MODALITIES.get(cls.endpoint)

    @classmethod
    def _check_references(cls, parameters, failures):
        # Multiple alternatives can declare the same JSON field with different media kinds.
        references = {}
        for location, value, branches in cls._parameter_declarations(parameters, INPUT_KIND):
            _, kinds = references.setdefault(location, (value, set()))
            kinds.update(
                kind for node in branches if (kind := node.get("metadata", {}).get(_MEDIA_KIND))
            )
        for location, (value, kinds) in references.items():
            if isinstance(value, str | Path) and value in failures:
                raise FieldRuleError(failures[value], location)
            if isinstance(value, str) and _reference_kind(value) != "path":
                _validate_uri(value, location, kinds)
        return references

    @model_validator(mode="wrap")
    @classmethod
    def _validate_inputs(cls, parameters, handler):
        try:
            model = handler(parameters)
        except ValidationError as error:
            # A union adds branch names and unrelated errors. Locate the failed references
            # by their original spelling in the job, before reporting any library errors.
            failures = {
                item["input"]: item["ctx"]["template"]
                for item in error.errors(include_url=False)
                if item["type"] == "runway_local_input"
            }
            cls._check_references(parameters, failures)
            raise

        references = cls._check_references(model.model_dump(exclude_unset=True), {})
        for source in resolved_inputs(model, {}, set(), set()):
            mime = upload_mime(source.file)
            _, kinds = references.get(source.location, (None, set()))
            if mime not in _allowed_mimes(kinds):
                media = " or ".join(sorted(kinds)) if kinds else "media"
                raise FieldRuleError(
                    "{0} has local MIME type {mime}, which Runway does not accept for this input. "
                    "Supply a supported {media} file or an HTTPS URI in {0}.",
                    source.location,
                    mime=mime or "unknown",
                    media=media,
                )
        return model
