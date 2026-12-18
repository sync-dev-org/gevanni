"""Stored input descriptors and bounded access to their local content."""

import re
from collections.abc import Callable, Mapping
from contextlib import contextmanager, nullcontext, suppress
from copy import copy
from dataclasses import dataclass
from itertools import tee
from os import PathLike
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, Tag, ValidationError, ValidationInfo, ValidatorFunctionWrapHandler
from pydantic_core import InitErrorDetails, PydanticCustomError, core_schema

from gevanni.core.media import extension_for_mime, mime_for_filename

INPUT_KIND = "gevanni.input_kind"
_MIME_PATTERN = r"^[^\s/;]+/[^\s/;]+(?:;.*)?$"
ReferenceKind = Literal["url", "invalid_url", "path"]

_HTTP_PREFIX = re.compile(r"https?://([^/?#]*)", re.IGNORECASE | re.ASCII)
_URI_NAME_CHAR = r"(?:[a-z0-9._~!$&'()*+,;=-]|%[0-9a-f]{2})"
_NAME_CHAR = rf"(?:{_URI_NAME_CHAR}|[^\x00-\x7f])"
_IP_LITERAL = r"\[(?:[a-f0-9:.]+|v[0-9a-f]+\.[a-z0-9._~!$&'()*+,;=:-]+)\]"
_HTTP_AUTHORITY = re.compile(
    rf"(?:(?:{_NAME_CHAR}|:)*@)?(?:{_NAME_CHAR}+|{_IP_LITERAL})(?::[0-9]*)?",
    re.IGNORECASE | re.ASCII,
)
# RFC 3986 §3, including path, query, fragment, and their percent-encoding.
_HTTP_URI = re.compile(
    rf"https?://[^/?#]+"
    rf"(?:/(?:{_URI_NAME_CHAR}|[:@/])*)?"
    rf"(?:\?(?:{_URI_NAME_CHAR}|[:@/?])*)?"
    rf"(?:#(?:{_URI_NAME_CHAR}|[:@/?])*)?",
    re.IGNORECASE | re.ASCII,
)


def http_reference_kind(value: str) -> ReferenceKind:
    """Check the original HTTP(S) authority without rewriting the URL or opening a file."""
    unpadded = value.lstrip()
    match = _HTTP_PREFIX.match(unpadded)
    if match is None:
        return "path"
    authority = match[1]
    if (
        value != unpadded
        or not _HTTP_AUTHORITY.fullmatch(authority)
        or any(char.isspace() for char in authority)
    ):
        return "invalid_url"
    try:
        parsed = urlsplit(value)
        # Accessing port checks its range. Parsing also checks bracketed IP literals.
        _ = parsed.port
    except ValueError:
        return "invalid_url"
    return "url"


def is_http_url(value: str) -> bool:
    """Check the complete HTTP(S) URL without changing its spelling."""
    return (
        http_reference_kind(value) == "url"
        and value.isascii()
        and _HTTP_URI.fullmatch(value) is not None
    )


class InputFile:
    """A readable path with its original filename and MIME, valid while the caller lends it."""

    def __init__(self, path: Path, filename: str, mime_type: str) -> None:
        if not filename or not re.fullmatch(_MIME_PATTERN, mime_type):
            raise ValueError("An input file requires a filename and a valid MIME type")
        self.path = Path(path)
        self.filename = filename
        self.mime_type = mime_type
        self._descriptor: dict[str, str] | None = None

    @classmethod
    def __get_pydantic_core_schema__(cls, source, handler):
        descriptor = core_schema.typed_dict_schema(
            {
                "digest": core_schema.typed_dict_field(
                    core_schema.str_schema(pattern=r"^sha256:[0-9a-f]{64}$", strict=True)
                ),
                "filename": core_schema.typed_dict_field(
                    core_schema.str_schema(min_length=1, strict=True)
                ),
                "mime_type": core_schema.typed_dict_field(
                    core_schema.str_schema(pattern=_MIME_PATTERN, strict=True)
                ),
            },
            extra_behavior="forbid",
        )

        def resolve(value, validate, info):
            if isinstance(value, cls):
                result = value
            else:
                descriptor = validate(value)
                resolver = (info.context or {}).get("input_resolver")
                if resolver is None:
                    raise ValueError("Input descriptors require an input resolver")
                # Preserve dict subclasses and their per-input annotations for the resolver.
                result = resolver(copy(value) if isinstance(value, dict) else descriptor.copy())
                if not isinstance(result, cls):
                    raise ValueError("An input resolver must return an InputFile")
                result = copy(result)
                result._descriptor = descriptor
            if not result.is_file():
                raise ValueError(f"Input file does not exist: {result}")
            return result

        return core_schema.with_info_wrap_validator_function(
            resolve,
            descriptor,
            metadata={INPUT_KIND: "file"},
            serialization=core_schema.plain_serializer_function_ser_schema(
                lambda value, info: (
                    (value.descriptor or value.filename) if info.mode == "json" else value
                ),
                info_arg=True,
            ),
        )

    @property
    def descriptor(self) -> dict[str, str] | None:
        return self._descriptor.copy() if self._descriptor is not None else None

    @property
    def name(self) -> str:
        return self.filename

    @property
    def suffix(self) -> str:
        return Path(self.name).suffix or extension_for_mime(self.mime_type) or ""

    @property
    def stem(self) -> str:
        return Path(self.name).stem

    def is_file(self) -> bool:
        return self.path.is_file()

    def exists(self) -> bool:
        return self.is_file()

    def resolve(self):
        return self

    expanduser = resolve

    def materialize(self):
        return nullcontext(self.path)

    @contextmanager
    def open(self, mode="rb"):
        with self.materialize() as path, path.open(mode) as source:
            yield source

    def read_bytes(self) -> bytes:
        with self.open() as source:
            return source.read()

    def stat(self):
        with self.materialize() as path:
            return path.stat()

    def __str__(self) -> str:
        return self._descriptor["digest"] if self._descriptor is not None else self.filename

    def __deepcopy__(self, memo):
        return self


InputResolver = Callable[[dict[str, str]], InputFile]


LocalFile = Annotated[Path, Tag("path")] | Annotated[InputFile, Tag("stored_input")]


@dataclass(frozen=True)
class ResolvedInput:
    file: LocalFile
    written: str | dict[str, str]
    location: tuple[str | int, ...]


def resolved_inputs(
    parameters, written, local_paths, string_locations
) -> tuple[ResolvedInput, ...]:
    """Pair validated inputs with their positions and spelling in the supplied parameters."""

    def visit(value, original, location):
        if isinstance(value, InputFile):
            yield ResolvedInput(value, value.descriptor or value.filename, location)
        elif isinstance(value, Path) or (
            isinstance(value, str)
            and value in local_paths
            and (isinstance(original, Path) or location in string_locations)
        ):
            spelling = str(original) if original is not None else str(value)
            yield ResolvedInput(Path(value), spelling, location)
        elif isinstance(value, BaseModel):
            for name in type(value).model_fields:
                yield from visit(
                    getattr(value, name),
                    original.get(name) if isinstance(original, Mapping) else None,
                    (*location, name),
                )
        elif isinstance(value, Mapping):
            for name, item in value.items():
                yield from visit(
                    item,
                    original.get(name) if isinstance(original, Mapping) else None,
                    (*location, name),
                )
        elif isinstance(value, list | tuple):
            for index, item in enumerate(value):
                yield from visit(
                    item,
                    original[index]
                    if isinstance(original, list | tuple) and index < len(original)
                    else None,
                    (*location, index),
                )

    return tuple(visit(parameters, written, ()))


def input_mime(value: LocalFile) -> str | None:
    return value.mime_type if isinstance(value, InputFile) else mime_for_filename(value.name)


def job_local_path(value: str | PathLike[str], base_dir: Path) -> Path:
    """Interpret written paths relative to the job, expanding an initial tilde."""
    path = Path(value)
    if isinstance(value, str) and value.startswith("~"):
        path = path.expanduser()
    return base_dir / path


UNREADABLE_LOCAL_FILE_MESSAGE = (
    "The local file in {0} exists but cannot be read. "
    "Grant read permission to the file or write the path to a readable file in {0}."
)


class UnreadableLocalFileError(OSError):
    """An existing local file could not be opened for reading."""


def resolve_local_path(value: str | PathLike[str], base_dir: Path) -> Path | None:
    """Find a readable local file while keeping its written filename for MIME lookup."""
    try:
        path = job_local_path(value, base_dir).absolute()
        if not path.is_file():
            return None
    except (OSError, RuntimeError, ValueError):
        return None
    try:
        with path.open("rb"):
            pass
    except (FileNotFoundError, NotADirectoryError, IsADirectoryError):
        return None
    except OSError as error:
        raise UnreadableLocalFileError from error
    return path


def resolve_local(
    value: Any, handler: ValidatorFunctionWrapHandler, info: ValidationInfo
) -> LocalFile | list[LocalFile] | None:
    """Resolve local-only fields from the supplied spelling, preserving error indices."""
    original = value
    if type(value) not in (list, tuple, set, frozenset) and not isinstance(
        value, str | bytes | bytearray | Mapping | InputFile
    ):
        # Share one traversal of a Python iterable that may yield its items only once.
        # Leave values that cannot be iterated to the field validator.
        with suppress(Exception):
            value, original = tee(value)
    parsed = handler(value)
    if parsed is None:
        return None
    base_dir = (info.context or {}).get("base_dir") or Path.cwd()
    multiple = isinstance(parsed, list)
    paths = parsed if multiple else (parsed,)
    originals = original if multiple else (original,)
    resolved: list[LocalFile] = []
    errors: list[InitErrorDetails] = []
    for index, (path, written) in enumerate(zip(paths, originals, strict=True)):
        if isinstance(path, InputFile):
            if not path.is_file():
                raise ValueError(f"Local input file does not exist: {path}")
            resolved.append(path)
            continue
        try:
            local = resolve_local_path(written if isinstance(written, str) else path, base_dir)
        except UnreadableLocalFileError:
            template = UNREADABLE_LOCAL_FILE_MESSAGE.format("{field}")
        else:
            if local is not None:
                resolved.append(local)
                continue
            template = (
                "{field} does not resolve to an existing local file. "
                "Correct the file path in {field}."
            )
        location = (index,) if multiple else ()
        field = (info.field_name or "input") + "".join(f"[{i}]" for i in location)
        errors.append(
            {
                "type": PydanticCustomError("local_file", template, {"field": field}),
                "loc": location,
                "input": path,
            }
        )
    if errors:
        raise ValidationError.from_exception_data("Local file", errors)
    return resolved if multiple else resolved[0]


def materialize(value: LocalFile):
    return value.materialize() if isinstance(value, InputFile) else nullcontext(value)


def is_file_url_field(name: str) -> bool:
    return name.lower().endswith(("url", "urls"))


def file_url_schema(schema: Any, handler):
    """Extend only fal's declared URL string leaves, including nested model fields."""
    stored = handler.generate_schema(InputFile)
    stored = {**stored, "metadata": {**stored["metadata"], INPUT_KIND: "file_url"}}

    def add(value):
        if not isinstance(value, dict) or value.get("metadata", {}).get("gevanni.input"):
            return value
        if value.get("type") == "str":
            result = core_schema.union_schema([(value, "path_or_url"), (stored, "stored_input")])
            result["metadata"] = {"gevanni.input": True}
            return result
        result = value.copy()
        for key in ("schema", "items_schema"):
            if key in result:
                result[key] = add(result[key])
        if "choices" in result:
            result["choices"] = [add(choice) for choice in result["choices"]]
        return result

    def visit(value):
        if isinstance(value, list):
            for item in value:
                visit(item)
        elif isinstance(value, dict):
            if value.get("type") == "model-fields":
                for name, field in value["fields"].items():
                    if is_file_url_field(name):
                        field["schema"] = add(field["schema"])
                    visit(field["schema"])
            else:
                for item in value.values():
                    visit(item)

    visit(schema)
    return schema


class FileURLFields(BaseModel):
    """fal input structs whose URL strings also accept local files."""

    @classmethod
    def __get_pydantic_core_schema__(cls, source, handler):
        return file_url_schema(handler(source), handler)
