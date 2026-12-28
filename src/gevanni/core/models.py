"""Base class for provider-specific model parameter schemas."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from math import ceil, floor
from typing import Any, ClassVar, Literal

from pydantic import BaseModel, ConfigDict, TypeAdapter, ValidationError
from pydantic.json_schema import JsonSchemaValue
from pydantic_core import SchemaValidator

from gevanni.core.inputs import INPUT_KIND, InputFile, ReferenceKind

_Location = tuple[str | int, ...]
_ReferenceProblem = Literal["path", "invalid_url"]
_WritebackTarget = Literal["record", "image"]
_OutputModality = Literal["image", "video", "audio", "3d", "text", "data"]
_InputChoice = tuple[Literal["at_least_one_of", "exactly_one_of"], tuple[str, ...]]
_WRITEBACK_TARGETS = "gevanni.writeback_exclusions"
# Keep non-finite numbers intact so strict JSON writers reject them instead of writing null.
_PARAMETER_JSON = TypeAdapter(Any, config=ConfigDict(ser_json_inf_nan="constants"))


def _parameter_json_value(value):
    if isinstance(value, Mapping):
        return dict(value)
    if isinstance(value, InputFile):
        return value.descriptor or value.filename
    raise TypeError(f"Unsupported parameter type: {type(value).__name__}")


@dataclass(frozen=True)
class _ExcludeFromWriteback:
    targets: tuple[_WritebackTarget, ...]

    def __get_pydantic_core_schema__(self, source, handler):
        schema = handler(source)
        return {
            **schema,
            "metadata": {**schema.get("metadata", {}), _WRITEBACK_TARGETS: self.targets},
        }


def _lookup(value, alias):
    """Return the first matching validation alias and its actual indices in the JSON."""
    if isinstance(alias, str):
        alias = [alias]
    for path in alias if isinstance(alias[0], list) else [alias]:
        current = value
        location = []
        for part in path:
            if isinstance(current, Mapping) and part in current:
                current = current[part]
            elif (
                isinstance(current, list | tuple)
                and isinstance(part, int)
                and -len(current) <= part < len(current)
            ):
                if part < 0:
                    part += len(current)
                current = current[part]
            else:
                break
            location.append(part)
        else:
            return tuple(location), current
    return None


def _fields(node, value, config):
    fields = node["fields"]
    items = fields.items() if isinstance(fields, dict) else ((f["name"], f) for f in fields)
    used = set()
    for name, field in items:
        alias = field.get("validation_alias")
        found = None
        if alias is not None and config.get("validate_by_alias", True):
            found = _lookup(value, alias)
        if not found and (
            alias is None or config.get("validate_by_name", config.get("populate_by_name"))
        ):
            found = _lookup(value, name)
        if found:
            path, child = found
            used.add(path[0])
            yield field["schema"], path, child
    if "extras_schema" in node:
        for key, item in value.items():
            if key not in used:
                yield node["extras_schema"], (key,), item


def _contains_marker(node, definitions, marker, refs=frozenset()):
    """Inspect an unsupported branch only. Ignore metadata, serializers and default values."""
    if isinstance(node, dict):
        if not isinstance(node.get("type"), str):
            # A mapping of field names can itself have a key named "metadata".
            return any(
                _contains_marker(child, definitions, marker, refs) for child in node.values()
            )
        if node.get("type") == "definition-ref":
            ref = node["schema_ref"]
            return ref not in refs and _contains_marker(
                definitions[ref], definitions, marker, refs | {ref}
            )
        if marker in node.get("metadata", {}):
            return True
        return any(
            _contains_marker(child, definitions, marker, refs)
            for key, child in node.items()
            if key not in {"metadata", "serialization", "default", "json_schema_input_schema"}
        )
    if isinstance(node, list | tuple):
        return any(_contains_marker(child, definitions, marker, refs) for child in node)
    return False


def _branches(node, value, definitions, strict, marker):
    """Expand alternatives at one JSON location, without evaluating user validators."""
    kind = node["type"]
    if marker in node.get("metadata", {}):
        yield node
    elif kind == "definitions":
        definitions.update((item["ref"], item) for item in node["definitions"])
        yield from _branches(node["schema"], value, definitions, strict, marker)
    elif kind == "definition-ref":
        yield from _branches(definitions[node["schema_ref"]], value, definitions, strict, marker)
    elif kind in {
        "default",
        "nullable",
        "function-before",
        "function-after",
        "function-wrap",
        "custom-error",
    }:
        yield from _branches(node["schema"], value, definitions, strict, marker)
    elif kind == "union":
        choices = [c[0] if isinstance(c, tuple) else c for c in node["choices"]]
        if isinstance(value, str) and node.get("mode", "smart") == "smart":
            # An exact text match precedes conversions such as URL and Path.
            choices.sort(key=lambda choice: choice["type"] != "str")
        for choice in choices:
            yield from _branches(choice, value, definitions, strict, marker)
    elif kind == "tagged-union":
        options = node["choices"]
        tag = node["discriminator"]
        found = None if callable(tag) else _lookup(value, tag)
        # A partial job can omit the discriminator. In that case retain every possible input.
        if found and isinstance(found[1], str | int) and found[1] in options:
            yield from _branches(options[found[1]], value, definitions, strict, marker)
        else:
            for choice in options.values():
                yield from _branches(choice, value, definitions, strict, marker)
    elif kind == "json-or-python":
        # Provider.validate calls model_validate on the decoded mapping.
        yield from _branches(node["python_schema"], value, definitions, strict, marker)
    elif kind == "lax-or-strict":
        branch = "strict_schema" if node.get("strict", strict) else "lax_schema"
        yield from _branches(node[branch], value, definitions, strict, marker)
    elif kind == "chain":
        for step in node["steps"]:
            yield from _branches(step, value, definitions, strict, marker)
    else:
        yield node


def _items(node, value):
    if node["type"] == "tuple":
        items = node["items_schema"]
        repeat = node.get("variadic_item_index")
        for index, item in enumerate(value):
            slot = index
            if repeat is not None and index >= repeat:
                slot = max(repeat, len(items) - (len(value) - index))
            if slot < len(items):
                yield items[slot], (index,), item
    elif "items_schema" in node:
        for index, item in enumerate(value):
            yield node["items_schema"], (index,), item


def _marked_parameter_paths(schema, parameters, marker):
    """Find written parameters with the given declaration, preserving their JSON paths."""
    definitions = {}

    def visit(schema, value, location, config):
        branches = tuple(_branches(schema, value, definitions, config.get("strict", False), marker))
        if any(marker in node.get("metadata", {}) for node in branches):
            yield location, value, branches
        for node in branches:
            kind = node["type"]
            if marker in node.get("metadata", {}):
                continue
            if kind in {"model", "dataclass"}:
                yield from visit(node["schema"], value, location, node.get("config", {}))
            elif kind in {"model-fields", "typed-dict", "dataclass-args"}:
                if isinstance(value, Mapping):
                    field_config = node.get("config", config)
                    for child, path, item in _fields(node, value, field_config):
                        yield from visit(child, item, location + path, field_config)
            elif kind in {"list", "tuple", "set", "frozenset", "generator"}:
                if isinstance(value, list | tuple):
                    for child, path, item in _items(node, value):
                        yield from visit(child, item, location + path, config)
            elif kind == "dict":
                if _contains_marker(node.get("keys_schema"), definitions, marker):
                    raise RuntimeError(f"Cannot locate {marker} declarations in dictionary keys")
                if isinstance(value, Mapping) and "values_schema" in node:
                    for key, item in value.items():
                        yield from visit(node["values_schema"], item, (*location, key), config)
            elif _contains_marker(node, definitions, marker):
                raise RuntimeError(
                    f"Cannot locate {marker} declarations under core schema {kind!r}"
                )

    yield from visit(schema, parameters, (), {})


def _requires_file_upload(branches, value):
    # Validate only primitive choices. In particular, the string accepted by
    # Path's lax branch suffices without constructing a Path or running validators.
    if not any(node["type"] == "url" for node in branches):
        return True
    for node in branches:
        if node["type"] in {"str", "url"}:
            try:
                SchemaValidator(node).validate_python(value)
            except ValidationError:
                continue
            return node["type"] != "url"
    return True


def map_input_strings(
    model, parameters, transform: Callable[[str, _Location, _ReferenceProblem], str]
):
    """Copy only the containers on the way to inputs resolved by the provider."""
    result = parameters
    for location, problem in model.input_reference_problems(parameters).items():
        source = parameters
        if result is parameters:
            result = dict(parameters)
        target = result
        for part in location[:-1]:
            source = source[part]
            if target[part] is source:
                target[part] = dict(source) if isinstance(source, Mapping) else list(source)
            target = target[part]
        target[location[-1]] = transform(source[location[-1]], location, problem)
    return result


# Nested parameter models have their own Pydantic configuration.
_PARAMETER_CONFIG = ConfigDict(extra="forbid", allow_inf_nan=False)


class Model(BaseModel, frozen=True):
    model_config = _PARAMETER_CONFIG

    app_id: ClassVar[str]
    # Intended products of the model. None means the output kinds are unknown.
    output_modalities: ClassVar[tuple[_OutputModality, ...] | None] = None
    seed_field: ClassVar[str | None] = None
    _input_choices: ClassVar[tuple[_InputChoice, ...]] = ()
    poll_interval: ClassVar[float | None] = None
    poll_timeout: ClassVar[float | None] = None

    @staticmethod
    def _file_url_kind(value: str) -> ReferenceKind:
        return "path"

    @classmethod
    def _parameter_declarations(cls, parameters: Mapping[str, Any], marker: str):
        return _marked_parameter_paths(TypeAdapter(cls).core_schema, parameters, marker)

    @classmethod
    def inputs_requiring_upload(cls, parameters: Mapping[str, Any]) -> tuple[_Location, ...]:
        """Locate strings in file inputs that are not accepted remote references.

        Use input_reference_problems to distinguish local paths from invalid URLs.
        """
        return tuple(cls.input_reference_problems(parameters))

    @classmethod
    def input_reference_problems(
        cls, parameters: Mapping[str, Any]
    ) -> dict[_Location, _ReferenceProblem]:
        """Locate file input strings that need an upload or a URL correction.

        The values are "path" for a local file and "invalid_url" for a malformed URL.
        Parameters may be partial. Locations use JSON keys and array indices.
        This does not validate the job, access files or resolve descriptors.
        An unsupported declaration containing a file raises RuntimeError instead
        of returning an incomplete set of locations.
        """
        problems: dict[_Location, _ReferenceProblem] = {}
        for location, value, branches in cls._parameter_declarations(parameters, INPUT_KIND):
            if not isinstance(value, str):
                continue
            if any(n.get("metadata", {}).get(INPUT_KIND) == "file_url" for n in branches):
                kind = cls._file_url_kind(value)
                if kind != "url":
                    problems[location] = kind
            elif _requires_file_upload(branches, value):
                problems[location] = "path"
        return problems

    @classmethod
    def excluded_parameter_paths(
        cls, parameters: Mapping[str, Any], *, target: _WritebackTarget
    ) -> tuple[_Location, ...]:
        """Locate present fields omitted from written job records or embedded image metadata.

        Use `target="record"` for jobs, notifications and JSON records and
        `target="image"` for embedded records. The returned paths use the supplied
        JSON keys and array indices. Partial parameters need not pass validation.
        """
        locations = cls._parameter_declarations(parameters, _WRITEBACK_TARGETS)
        return tuple(
            dict.fromkeys(
                path
                for path, _, branches in locations
                if any(
                    target in node.get("metadata", {}).get(_WRITEBACK_TARGETS, ())
                    for node in branches
                )
            )
        )

    @classmethod
    def parameters_for_writeback(
        cls, parameters: Mapping[str, Any] | BaseModel, *, target: _WritebackTarget
    ) -> dict[str, Any]:
        """Copy parameters to JSON values, omitting fields declared for the target.

        Partial parameters and validated values need no further validation.
        Each occurrence of a shared container gets its own copy, so an omission
        at one location cannot affect a different field or the caller's input.
        """
        written = _PARAMETER_JSON.dump_python(
            parameters,
            mode="json",
            exclude_unset=True,
            by_alias=False,
            fallback=_parameter_json_value,
        )
        for path in cls.excluded_parameter_paths(written, target=target):
            parent = written
            for part in path[:-1]:
                parent = parent[part]
            del parent[path[-1]]
        return written

    @classmethod
    def parameter_schema(cls) -> JsonSchemaValue:
        """Return the model's parameter JSON Schema used by the REST API.

        The seed marker and input choices are UI metadata. The model's field definitions
        still govern validation and the values sent to the provider.
        """
        schema = cls.model_json_schema()
        if cls._input_choices:
            schema["ui"] = {
                **schema.get("ui", {}),
                "input_choices": [
                    {"rule_kind": kind, "fields": list(fields)}
                    for kind, fields in cls._input_choices
                ],
            }
        seed_field = cls.seed_field
        properties = schema.get("properties", {})
        if seed_field is None or seed_field not in properties:
            return schema

        field = properties[seed_field]
        ui = {**field.get("ui", {}), "seed": True}
        return {**schema, "properties": {**properties, seed_field: {**field, "ui": ui}}}

    @classmethod
    def automatic_seed_range(cls) -> range:
        """Return the declared field's integer range for server-assigned seeds."""
        if cls.seed_field is None:
            return range(0)
        field = cls.model_fields[cls.seed_field]
        schema = TypeAdapter(field.rebuild_annotation()).json_schema()
        # Optional seed fields put their integer constraints in a nullable union.
        schema = next(
            (branch for branch in schema.get("anyOf", ()) if branch.get("type") == "integer"),
            schema,
        )
        cap = 2**31 - 1
        lower = max(
            0, ceil(schema.get("minimum", 0)), floor(schema.get("exclusiveMinimum", -1)) + 1
        )
        upper = min(
            cap,
            floor(schema.get("maximum", cap)),
            ceil(schema.get("exclusiveMaximum", cap + 1)) - 1,
        )
        return range(lower, upper + 1)

    def accepts_automatic_seed(self) -> bool:
        """Return whether this validated set of parameters can receive an automatic seed."""
        return self.seed_field is not None

    def external_destination(self) -> str | None:
        """Return the external output location without requiring generation inputs.

        Recovery may call this on a model constructed from the retained parameters
        without running generation validators. Validate any destination fields used.
        """
        return None
