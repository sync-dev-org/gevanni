"""Resolve and upload the local files declared by a backend's model schema."""

from collections.abc import Iterator
from contextlib import ExitStack
from errno import ENAMETOOLONG
from pathlib import Path
from typing import BinaryIO

from gevanni_cli.client import _INPUT_UPLOAD_PATH, Client, JSONObject, ServiceError, _field_name

type _Location = tuple[str | int, ...]
type _InputValue = tuple[_Location, str]

_DESCRIPTOR_FIELDS = {"digest", "filename", "mime_type"}
_URL_PREFIXES = ("http://", "https://", "data:")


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
    field = _field_name(location)
    reason = error.strerror if isinstance(error, OSError) and error.strerror else str(error)
    return ValueError(f"{field}: Could not read local input {value!r}: {reason}")


def _is_input_file(path: Path) -> bool:
    try:
        return path.is_file()
    except OSError as error:
        if error.errno != ENAMETOOLONG:
            raise
        # A URL such as a data URI can exceed the filesystem's filename limit.
        return False


async def upload_job_inputs(client: Client, provider: str, job: JSONObject, job_file: Path) -> None:
    """Replace each local file with the upload descriptor after checking every file."""
    model = job.get("app_id")
    if not isinstance(model, str) or not model:
        return
    try:
        schema = await client.get_schema(provider, model)
    except ServiceError as error:
        if error.status_code == 404:
            raise ValueError(f"Unknown model or model schema unavailable: {error}") from error
        raise
    directory = job_file.expanduser().parent
    files: dict[Path, tuple[str, BinaryIO, _Location, str]] = {}
    paths = {}
    descriptors = {}
    with ExitStack() as sources:
        for location, value in dict(_job_input_values(job, schema)).items():
            try:
                path = directory / Path(value).expanduser()
                if not _is_input_file(path):
                    if value.startswith(_URL_PREFIXES):
                        continue
                    raise ValueError("no regular file at this path")
                canonical = path.resolve()
                if canonical not in files:
                    source = sources.enter_context(path.open("rb"))
                    files[canonical] = path.name, source, location, value
            except (OSError, RuntimeError, ValueError) as error:
                raise _read_error(location, value, error) from None
            paths[location] = canonical

        for canonical, (filename, source, location, value) in files.items():
            try:
                result = await client._upload_file(_INPUT_UPLOAD_PATH, filename, source)
                descriptors[canonical] = result["input"]
            except OSError as error:
                raise _read_error(location, value, error) from None

    for location, path in paths.items():
        parent = job
        for part in location[:-1]:
            parent = parent[part]
        parent[location[-1]] = descriptors[path]
