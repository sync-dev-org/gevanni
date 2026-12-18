"""Shared Higgsfield parameter types and validation."""

import re
from dataclasses import asdict, dataclass
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Any, Self, TypeVar
from urllib.parse import urlsplit

from pydantic import (
    BeforeValidator,
    ConfigDict,
    Field,
    GetPydanticSchema,
    StrictInt,
    TypeAdapter,
    ValidationError,
    ValidationInfo,
    WithJsonSchema,
    model_validator,
)
from pydantic_core import PydanticCustomError, PydanticKnownError, core_schema

from gevanni.core.errors import FieldRuleError
from gevanni.core.inputs import INPUT_KIND, LocalFile, input_mime, resolved_inputs
from gevanni.core.models import Model

UPLOAD_MIME_TYPES = frozenset(
    {
        "image/jpeg",
        "image/jpg",
        "image/png",
        "image/webp",
        "image/gif",
        "audio/wav",
        "audio/x-wav",
        "video/mp4",
    }
)

EnumValues = TypeVar("EnumValues")
# Literal validation can equate an integer choice with a floating-point value.
HiggsfieldIntegerEnum = Annotated[
    EnumValues, BeforeValidator(TypeAdapter(StrictInt).validate_python)
]


def _validate_number(value: Any, handler) -> int | float:
    if type(value) not in {int, float}:
        raise PydanticKnownError("float_type")
    # Check the decimal spelling sent in JSON, but keep the original int or float.
    handler(Decimal(str(value)))
    return value


@dataclass(frozen=True, kw_only=True)
class HiggsfieldNumber:
    """Constrain JSON numbers with Annotated[int | float, HiggsfieldNumber(ge=0, le=1)]."""

    ge: float | None = None
    le: float | None = None
    gt: float | None = None
    lt: float | None = None
    multiple_of: float | None = None

    def __get_pydantic_core_schema__(self, source, handler):
        return core_schema.no_info_wrap_validator_function(
            _validate_number,
            handler.generate_schema(Annotated[Decimal, Field(**asdict(self))]),
            serialization=core_schema.plain_serializer_function_ser_schema(lambda value: value),
        )

    def __get_pydantic_json_schema__(self, schema, handler):
        # Decimal's default schema also advertises strings, which the API rejects.
        return handler(core_schema.float_schema(**asdict(self)))


# RFC 3986 §3. Check the original spelling because urlsplit strips some whitespace
# and does not validate registered names or percent escapes.
_NAME_CHAR = r"(?:[a-z0-9._~!$&'()*+,;=-]|%[0-9a-f]{2})"
_IP_LITERAL = r"\[(?:[a-f0-9:.]+|v[0-9a-f]+\.[a-z0-9._~!$&'()*+,;=:-]+)\]"
_HTTP_URI = re.compile(
    rf"https?://(?:(?:{_NAME_CHAR}|:)*@)?(?:{_NAME_CHAR}+|{_IP_LITERAL})(?::[0-9]*)?"
    rf"(?:/(?:{_NAME_CHAR}|[:@/])*)?"
    rf"(?:\?(?:{_NAME_CHAR}|[:@/?])*)?"
    rf"(?:#(?:{_NAME_CHAR}|[:@/?])*)?",
    re.IGNORECASE | re.ASCII,
)


def _is_local(value: str) -> bool:
    if not _HTTP_URI.fullmatch(value):
        return True
    try:
        # Parse bracketed IPv6 addresses and check the numeric port range.
        _ = urlsplit(value).port
    except ValueError:
        return True
    return False


def _resolve_input(value, info: ValidationInfo):
    if isinstance(value, str):
        if not _is_local(value):
            return value
        if "://" in value:
            raise PydanticCustomError("higgs_media", "Invalid public URL")
        value = Path(value)
    if isinstance(value, Path):
        try:
            base_dir = (info.context or {}).get("base_dir") or Path.cwd()
            path = (base_dir / value.expanduser()).resolve()
            if path.is_file():
                return path
        except (OSError, RuntimeError, ValueError):
            pass
        raise PydanticCustomError("higgs_media", "Cannot resolve local file")
    return value


def _mark_upload(source, handler):
    # The CLI uses the same declaration to locate files before sending a job.
    schema = handler(source)
    return {**schema, "metadata": {**schema.get("metadata", {}), INPUT_KIND: "file_url"}}


HiggsfieldURL = Annotated[
    Annotated[str, WithJsonSchema({"type": "string", "format": "uri"})] | LocalFile,
    BeforeValidator(_resolve_input),
    GetPydanticSchema(_mark_upload),
]


class HiggsfieldModel(Model):
    """Base for Higgsfield parameter models."""

    model_config = ConfigDict(strict=True)

    _file_url_requires_upload = staticmethod(_is_local)

    @model_validator(mode="wrap")
    @classmethod
    def _validate_uploads(cls, value, handler) -> Self:
        try:
            model = handler(value)
        except ValidationError as error:
            # Only the enclosing model knows the full field names and array indices.
            items = error.errors(include_url=False)
            if not any(item["type"] == "higgs_media" for item in items):
                raise
            for item in items:
                if item["type"] == "higgs_media":
                    rule = FieldRuleError(
                        "{0} must be a public HTTP or HTTPS URL or an existing local file. "
                        "Write a valid public URL or correct the file path in {0}.",
                        item["loc"],
                    )
                    item.update(type="value_error", loc=(), ctx={"error": rule})
            raise ValidationError.from_exception_data(error.title, items) from None
        for source in resolved_inputs(model, {}, set(), set()):
            mime = input_mime(source.file)
            if mime not in UPLOAD_MIME_TYPES:
                raise FieldRuleError(
                    "{0} has local MIME type {mime}, which Higgsfield cannot upload. "
                    "Write a public URL in {0}.",
                    source.location,
                    mime=mime or "unknown",
                )
        return model
