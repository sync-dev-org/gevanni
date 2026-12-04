"""Stored input descriptors and bounded access to their local content."""

from collections.abc import Mapping
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any

from digestore import Store
from pydantic import BaseModel, Tag
from pydantic_core import core_schema

from gevanni.core.media import extension_for_mime, mime_for_filename


class InputFile:
    """A validated descriptor, retaining metadata rather than a borrowed path."""

    def __init__(self, descriptor: dict[str, str], store: Store) -> None:
        self._descriptor = descriptor.copy()
        self.store = store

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
                    core_schema.str_schema(pattern=r"^[^\s/;]+/[^\s/;]+(?:;.*)?$", strict=True)
                ),
            },
            extra_behavior="forbid",
        )

        def resolve(value, validate, info):
            if isinstance(value, cls):
                return value
            value = validate(value)
            store = (info.context or {}).get("store")
            if store is None:
                raise ValueError("Stored inputs require a store")
            result = cls(value, store)
            if not result.is_file():
                raise ValueError(f"Stored input does not exist: {value['digest']}")
            return result

        return core_schema.with_info_wrap_validator_function(
            resolve,
            descriptor,
            serialization=core_schema.plain_serializer_function_ser_schema(
                lambda value, info: value.descriptor if info.mode == "json" else value,
                info_arg=True,
            ),
        )

    @property
    def descriptor(self) -> dict[str, str]:
        return self._descriptor.copy()

    @property
    def sha256(self) -> str:
        return self._descriptor["digest"][len("sha256:") :]

    @property
    def name(self) -> str:
        return self._descriptor["filename"]

    @property
    def suffix(self) -> str:
        return Path(self.name).suffix or extension_for_mime(self.mime_type) or ""

    @property
    def stem(self) -> str:
        return Path(self.name).stem

    @property
    def mime_type(self) -> str:
        return self._descriptor["mime_type"]

    def is_file(self) -> bool:
        return self.store.exists(self.sha256)

    exists = is_file

    def resolve(self):
        return self

    expanduser = resolve

    @contextmanager
    def materialize(self):
        with self.store.materialize(self.sha256, suffix=self.suffix or None) as path:
            yield path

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
        return self._descriptor["digest"]

    def __deepcopy__(self, memo):
        return self


LocalFile = Annotated[Path, Tag("path")] | Annotated[InputFile, Tag("stored_input")]


@dataclass(frozen=True)
class ResolvedInput:
    file: LocalFile
    written: str | dict[str, str]


def resolved_inputs(parameters, written, paths) -> tuple[ResolvedInput, ...]:
    """Retain one resolution for validation, units, provider access and result helpers."""
    local_paths = {str(path) for path in paths if isinstance(path, Path)}

    def visit(value, original):
        if isinstance(value, InputFile):
            yield ResolvedInput(value, value.descriptor)
        elif isinstance(value, Path) or (isinstance(value, str) and value in local_paths):
            yield ResolvedInput(Path(value), str(original) if original is not None else str(value))
        elif isinstance(value, BaseModel):
            for name in type(value).model_fields:
                yield from visit(
                    getattr(value, name),
                    original.get(name) if isinstance(original, Mapping) else None,
                )
        elif isinstance(value, Mapping):
            for name, item in value.items():
                yield from visit(
                    item, original.get(name) if isinstance(original, Mapping) else None
                )
        elif isinstance(value, list | tuple):
            for index, item in enumerate(value):
                yield from visit(
                    item,
                    original[index]
                    if isinstance(original, list | tuple) and index < len(original)
                    else None,
                )

    return tuple(visit(parameters, written))


def input_mime(value: LocalFile) -> str | None:
    return value.mime_type if isinstance(value, InputFile) else mime_for_filename(value.name)


def resolve_local(value: LocalFile, base_dir: Path) -> LocalFile:
    return value if isinstance(value, InputFile) else (base_dir / value).resolve()


def materialize(value: LocalFile):
    return value.materialize() if isinstance(value, InputFile) else nullcontext(value)


def file_url_schema(schema: Any, handler):
    """Extend only fal's declared URL string leaves, including nested model fields."""
    stored = handler.generate_schema(InputFile)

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
                    if name.lower().endswith(("url", "urls")):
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
