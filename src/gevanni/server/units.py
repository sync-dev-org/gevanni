"""Expand a validated job once, retaining settled values and written input spelling."""

import copy
import json
import random
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from gevanni.core import (
    InputFile,
    Model,
    Provider,
    parameter_secrets,
    redact_value,
    validation_error,
)
from gevanni.server.matrix import validated_cells
from gevanni.server.schema import Job


def _written_parameters(value, written, paths):
    """Retain validated defaults while replacing resolved inputs by their written paths."""
    if isinstance(value, InputFile):
        return value.descriptor
    if isinstance(value, BaseModel):
        return {
            name: _written_parameters(
                getattr(value, name),
                written.get(name) if isinstance(written, Mapping) else None,
                paths,
            )
            for name in type(value).model_fields
        }
    if isinstance(value, Path) or (isinstance(value, str) and value in paths):
        return str(written) if written is not None else str(value)
    if isinstance(value, list | tuple):
        return [
            _written_parameters(
                v,
                written[i] if isinstance(written, list | tuple) and i < len(written) else None,
                paths,
            )
            for i, v in enumerate(value)
        ]
    if isinstance(value, dict):
        return {
            k: _written_parameters(
                v, written.get(k) if isinstance(written, Mapping) else None, paths
            )
            for k, v in value.items()
        }
    return value


@dataclass(frozen=True)
class GenerationUnit:
    number: int
    job: Job
    label: dict[str, Any] | None = None
    parameters: Model | None = None
    _secrets: frozenset[str] = field(default_factory=frozenset, repr=False)
    explicit_fields: Any = None

    @property
    def secrets(self):
        return self._secrets

    def to_json(self, *, secrets=()) -> str:
        return json.dumps(
            redact_value(
                {
                    "number": self.number,
                    "label": self.label,
                    "job": self.job.model_dump(mode="json"),
                    "explicit_fields": (
                        _explicit_fields(self.parameters)
                        if self.parameters is not None
                        else self.explicit_fields
                    ),
                },
                self._secrets.union(secrets),
            ),
            ensure_ascii=False,
            allow_nan=False,
        )

    @classmethod
    def from_json(cls, content: str, *, base_dir: Path, context=None):
        value = json.loads(content)
        secrets = set()

        def restore(item, given):
            if isinstance(item, str) and "[REDACTED]" in item:
                if not isinstance(given, str):
                    raise validation_error(
                        ValueError(
                            "Cannot recover task: job credentials are unavailable "
                            "after service restart"
                        )
                    )
                secrets.add(given)
                return given
            if isinstance(item, dict):
                return {
                    k: restore(v, given.get(k) if isinstance(given, dict) else None)
                    for k, v in item.items()
                }
            if isinstance(item, list):
                return [
                    restore(v, given[i] if isinstance(given, list) and i < len(given) else None)
                    for i, v in enumerate(item)
                ]
            return item

        job = Job.from_mapping(restore(value["job"], context), base_dir=base_dir)
        return cls(
            value["number"],
            job,
            value["label"],
            _secrets=frozenset(secrets),
            explicit_fields=value.get("explicit_fields"),
        )


def _explicit_fields(value):
    """Record field names, including nested models, without duplicating parameter values."""
    if isinstance(value, BaseModel):
        return {
            "fields": sorted(value.model_fields_set),
            "children": {
                name: _explicit_fields(getattr(value, name)) for name in type(value).model_fields
            },
        }
    if isinstance(value, Mapping):
        return {"items": {name: _explicit_fields(item) for name, item in value.items()}}
    if isinstance(value, list | tuple):
        return [_explicit_fields(item) for item in value]
    return None


def _explicit_values(value, fields):
    if fields is None:
        return value
    if isinstance(value, Mapping):
        names = fields.get("fields", value.keys())
        children = fields["children"] if "fields" in fields else fields["items"]
        return {name: _explicit_values(value[name], children.get(name)) for name in names}
    if isinstance(value, list | tuple):
        return [_explicit_values(item, child) for item, child in zip(value, fields, strict=True)]
    return value


def prepare_unit(unit, provider, *, store=None, original_job=None):
    """Validate written inputs once and replay the task's fixed values for both execution paths."""
    if unit.parameters is not None:
        return unit
    if original_job is not None:
        # A service task shares its parent's original job instead of storing a second copy.
        unit = GenerationUnit.from_json(unit.to_json(), base_dir=unit.job.base_dir)
        written = copy.deepcopy(original_job["parameters"])
        for name, value in (unit.label or {}).items():
            if value is not None:
                written[name] = copy.deepcopy(value)
        seed_field = provider.model_for(unit.job.app_id).seed_field
        if seed_field:
            written[seed_field] = unit.job.parameters[seed_field]
    else:
        written = _explicit_values(unit.job.parameters, unit.explicit_fields)
    original = Job.from_mapping(
        {"app_id": unit.job.app_id, "parameters": written}, base_dir=unit.job.base_dir
    )
    parameters = provider.validate(original, store=store)
    local_paths = {str(path) for path in provider.local_inputs(parameters)}
    parameters = replay_parameters(parameters, unit.job.parameters, local_paths)
    return replace(unit, parameters=parameters)


class GenerationPlan:
    def __init__(self, provider: type[Provider], job: Job, *, secrets=(), store=None):
        cells = validated_cells(provider, job, store=store) if job.matrix_axes else None
        pairs = (
            [(c.job, c.parameters, c.label) for c in cells]
            if cells
            else [(job, provider.validate(job, store=store), None)] * job.iterations
        )
        destinations = [p.external_destination() for _, p, _ in pairs if p.external_destination()]
        if len(destinations) != len(set(destinations)):
            raise validation_error(
                ValueError("Multiple tasks target the same external destination")
            )
        automatic = [
            p.seed_field is not None and j.parameters.get(p.seed_field) is None for j, p, _ in pairs
        ]
        seeds = iter(random.sample(range(2**31), sum(automatic)))
        units = []
        self.secrets = set(secrets)
        for number, ((child, parameters, label), assign) in enumerate(
            zip(pairs, automatic, strict=True), 1
        ):
            values = copy.deepcopy(child.parameters)
            if assign:
                values[parameters.seed_field] = next(seeds)
                parameters = type(parameters).model_validate(
                    values, context={"base_dir": child.base_dir, "store": store}
                )
            paths = {str(p) for p in provider.local_inputs(parameters) if isinstance(p, Path)}
            fixed = _written_parameters(parameters, child.parameters, paths)
            self.secrets.update(parameter_secrets(parameters))
            settled = child.model_copy(
                update={"parameters": fixed, "iterations": 1, "matrix_axes": None}
            )
            units.append(
                GenerationUnit(number, settled, label, parameters, frozenset(self.secrets))
            )
        self.units = tuple(units)


def replay_parameters(value, stored, local_paths):
    """Reuse fixed values while keeping validated input objects and explicitly supplied fields."""
    if isinstance(value, InputFile | Path) or isinstance(value, str) and value in local_paths:
        return value
    if isinstance(value, BaseModel):
        return type(value).model_construct(
            _fields_set=value.model_fields_set,
            **{
                name: replay_parameters(getattr(value, name), stored[name], local_paths)
                for name in type(value).model_fields
            },
        )
    if isinstance(value, list | tuple):
        return type(value)(
            replay_parameters(v, saved, local_paths) for v, saved in zip(value, stored, strict=True)
        )
    if isinstance(value, dict):
        return {
            key: replay_parameters(item, stored[key], local_paths) for key, item in value.items()
        }
    return stored
