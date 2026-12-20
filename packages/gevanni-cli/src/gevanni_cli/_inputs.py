"""Resolve and upload the local files declared by a backend's model schema."""

import re
from collections.abc import Awaitable, Callable, Iterator, Sequence
from contextlib import ExitStack
from dataclasses import dataclass
from errno import ENAMETOOLONG
from pathlib import Path
from typing import Any, BinaryIO

from gevanni_cli._cleanup import TransferResource

type JSONObject = dict[str, Any]

type _Location = tuple[str | int, ...]
type _InputValue = tuple[_Location, str]

_DESCRIPTOR_FIELDS = {"digest", "filename", "mime_type"}
_HTTP_URL_PREFIX = re.compile(r"https?://", re.IGNORECASE | re.ASCII)


def field_name(location: Sequence[str | int]) -> str:
    name = ""
    for part in location:
        name += f"[{part}]" if isinstance(part, int) else f".{part}" if name else part
    return name


def _variants(field: JSONObject, definitions: JSONObject) -> Iterator[JSONObject]:
    reference = field.get("$ref")
    if isinstance(reference, str) and reference.startswith("#/$defs/"):
        name = reference.removeprefix("#/$defs/").replace("~1", "/").replace("~0", "~")
        if name in definitions:
            yield from _variants(definitions[name], definitions)
    elif choices := field.get("anyOf") or field.get("oneOf"):
        for choice in choices:
            yield from _variants(choice, definitions)
    else:
        yield field


def _input_values(
    value: object, field: JSONObject, definitions: JSONObject, location: _Location
) -> Iterator[_InputValue]:
    choices = tuple(_variants(field, definitions))
    if isinstance(value, str):
        if value.startswith("runway://") and any(
            choice.get("type") == "string"
            and choice.get("format") != "path"
            and choice.get("pattern", "").replace(r"\/", "/").startswith("^runway://")
            for choice in choices
        ):
            return
        # Path types and file-or-URL fields both advertise the persistent descriptor.
        if any(
            choice.get("format") == "path"
            or choice.get("properties", {}).keys() == _DESCRIPTOR_FIELDS
            for choice in choices
        ):
            yield location, value
    elif isinstance(value, list):
        for choice in choices:
            if "items" in choice:
                for index, item in enumerate(value):
                    yield from _input_values(item, choice["items"], definitions, (*location, index))
    elif isinstance(value, dict) and "cache_id" not in value:
        for choice in choices:
            for name, child in choice.get("properties", {}).items():
                if name in value:
                    yield from _input_values(value[name], child, definitions, (*location, name))


def _job_input_values(job: JSONObject, schema: JSONObject) -> Iterator[_InputValue]:
    definitions = schema.get("$defs", {})
    yield from _input_values(job.get("parameters"), schema, definitions, ("parameters",))
    matrix = job.get("matrix_axes")
    if not isinstance(matrix, dict) or not isinstance(axes := matrix.get("axes"), list):
        return
    fields = schema.get("properties", {})
    for index, axis in enumerate(axes):
        if not isinstance(axis, dict):
            continue
        location = ("matrix_axes", "axes", index)
        field = axis.get("field")
        values = axis.get("values")
        if isinstance(field, str) and field in fields and isinstance(values, list):
            for row, value in enumerate(values):
                yield from _input_values(
                    value, fields[field], definitions, (*location, "values", row)
                )
        names = axis.get("fields")
        rows = axis.get("value_set")
        if isinstance(names, list) and isinstance(rows, list):
            for row, values in enumerate(rows):
                if isinstance(values, list):
                    for column, (name, value) in enumerate(zip(names, values, strict=False)):
                        if isinstance(name, str) and name in fields:
                            yield from _input_values(
                                value,
                                fields[name],
                                definitions,
                                (*location, "value_set", row, column),
                            )


def _read_error(location: _Location, value: str, error: Exception) -> ValueError:
    field = field_name(location)
    reason = error.strerror if isinstance(error, OSError) and error.strerror else str(error)
    return ValueError(f"{field}: Could not read local input {value!r}: {reason}")


@dataclass
class JobInput:
    """Let HTTPX stream the open file and identify failures of the read itself."""

    source: BinaryIO
    location: _Location
    value: str

    def read(self, size: int = -1) -> bytes:
        try:
            return self.source.read(size)
        except OSError as error:
            raise _read_error(self.location, self.value, error) from None

    def __getattr__(self, name: str) -> Any:
        return getattr(self.source, name)


def _is_input_file(path: Path) -> bool:
    try:
        return path.is_file()
    except OSError as error:
        if error.errno != ENAMETOOLONG:
            raise
        # A URL such as a data URI can exceed the filesystem's filename limit.
        return False


async def replace_local_inputs(
    job: JSONObject,
    schema: JSONObject,
    directory: Path,
    upload: Callable[[str, JobInput], Awaitable[JSONObject]],
) -> None:
    """Open all local inputs before uploading them and replacing paths in the job."""
    files: dict[Path, tuple[str, JobInput]] = {}
    paths = {}
    descriptors = {}
    with ExitStack() as sources:
        for location, value in dict(_job_input_values(job, schema)).items():
            if _HTTP_URL_PREFIX.match(value):
                continue
            try:
                path = Path(value)
                if value.startswith("~"):
                    path = path.expanduser()
                path = directory / path
                if not _is_input_file(path):
                    if value.startswith("data:"):
                        continue
                    raise ValueError("no regular file at this path")
                canonical = path.resolve()
                if canonical not in files:
                    source = sources.enter_context(TransferResource(path.open("rb")))
                    files[canonical] = path.name, JobInput(source, location, value)
            except (OSError, RuntimeError, ValueError) as error:
                raise _read_error(location, value, error) from None
            paths[location] = canonical

        for canonical, (filename, source) in files.items():
            result = await upload(filename, source)
            descriptors[canonical] = result["input"]

    for location, path in paths.items():
        parent = job
        for part in location[:-1]:
            parent = parent[part]
        parent[location[-1]] = descriptors[path]
