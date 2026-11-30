"""Validated generation units and the lifetime of their shared storage layout."""

import copy
import json
import random
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Self

from pydantic import BaseModel

from gevanni.errors import validation_error
from gevanni.inputs import InputFile
from gevanni.jobs import Job, Output, StoredJob
from gevanni.matrix import (
    _Cell,
    _cell_completed,
    _cell_job,
    _matrix_lock,
    _matrix_take,
    _validated_cells,
    _write_child,
)
from gevanni.media import _make_output_dir, _output_stem, next_take
from gevanni.models import Model
from gevanni.providers.base import Provider
from gevanni.results import _redact_value


def _require_plain(job: Job, *, single: bool = False) -> None:
    if job.matrix_axes is not None:
        raise validation_error(ValueError("Use run_matrix for jobs with matrix_axes"))
    if single and job.iterations != 1:
        raise validation_error(ValueError("Use run_all for jobs with multiple iterations"))


def _validated_parameters(provider, job, *, store=None) -> Model:
    _require_plain(job)
    parameters = provider.validate(job, store=store)
    if job.iterations > 1 and parameters.external_destination() is not None:
        raise validation_error(
            ValueError("Multiple generations target the same external destination")
        )
    return parameters


def _parameter_secrets(value: Any) -> set[str]:
    if isinstance(value, BaseModel):
        values = (
            set(value.configured_secret_values())
            if hasattr(value, "configured_secret_values")
            else set()
        )
        return values.union(
            *(_parameter_secrets(getattr(value, n)) for n in type(value).model_fields)
        )
    if isinstance(value, Mapping):
        return set().union(*(_parameter_secrets(item) for item in value.values()))
    if isinstance(value, list | tuple):
        return set().union(*(_parameter_secrets(item) for item in value))
    return set()


def _job_payload(job: Job | Output) -> dict[str, Any]:
    payload = job.model_dump(mode="json")
    if isinstance(job, Output):
        payload["output_dir"] = job._output_dir_value
    return payload


def _restore(value, context, secrets):
    if isinstance(value, str) and "[REDACTED]" in value:
        if context is None:
            raise validation_error(ValueError("Redacted unit values require execution context"))
        if isinstance(context, str):
            secrets.add(context)
        return context
    if isinstance(value, dict):
        return {
            k: _restore(v, context.get(k) if isinstance(context, Mapping) else None, secrets)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [
            _restore(
                v, context[i] if isinstance(context, list) and i < len(context) else None, secrets
            )
            for i, v in enumerate(value)
        ]
    return value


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


def _replay_parameters(value, stored, paths):
    """Rebase input paths through job validation and retain all other settled values."""
    if isinstance(value, BaseModel):
        return type(value).model_construct(
            _fields_set=value.model_fields_set,
            **{
                name: _replay_parameters(getattr(value, name), stored[name], paths)
                for name in type(value).model_fields
            },
        )
    if isinstance(value, Path | InputFile) or (isinstance(value, str) and value in paths):
        return value
    if isinstance(value, list | tuple):
        return type(value)(
            _replay_parameters(v, saved, paths) for v, saved in zip(value, stored, strict=True)
        )
    if isinstance(value, dict):
        return {k: _replay_parameters(v, stored[k], paths) for k, v in value.items()}
    return stored


@dataclass(frozen=True)
class GenerationUnit:
    """One fixed generation; JSON retains written paths and omits known credentials."""

    job: Job = field(repr=False)
    parameters: Model | None = field(default=None, repr=False)
    output: Output | None = field(default=None, repr=False)
    iteration: int | None = 1
    cell: int | None = None
    coords: dict[str, Any] | None = None
    take: int | None = None
    skipped: bool = False
    _secrets: frozenset[str] = field(default_factory=frozenset, repr=False)
    _parameter_values: dict[str, Any] | None = field(default=None, repr=False)
    _local_paths: frozenset[str] = field(default_factory=frozenset, repr=False)

    def to_json(self, *, secrets: Iterable[str] = ()) -> str:
        """Serialize without base directories, credentials, or resolved input paths."""
        return json.dumps(
            _redact_value(
                {
                    "job": _job_payload(self.job),
                    "parameters": _written_parameters(
                        self.parameters, self.job.parameters, self._local_paths
                    )
                    if self.parameters is not None
                    else self._parameter_values,
                    "output": _job_payload(self.output) if self.output is not None else None,
                    "iteration": self.iteration,
                    "cell": self.cell,
                    "coords": self.coords,
                    "take": self.take,
                    "skipped": self.skipped,
                },
                self._secrets.union(secrets),
            ),
            ensure_ascii=False,
            allow_nan=False,
        )

    @classmethod
    def from_json(
        cls,
        content: str,
        *,
        base_dir: Path,
        output_base_dir: Path | None = None,
        context: Mapping[str, Any] | None = None,
    ) -> Self:
        """Restore paths against caller bases and redacted job fields from context."""
        payload = json.loads(content)
        secrets = set()
        job_payload = _restore(payload.pop("job"), context, secrets)
        parameter_values = _restore(
            payload.pop("parameters"),
            context.get("parameters") if context is not None else None,
            secrets,
        )
        output_payload = payload.pop("output")
        job_type = StoredJob if "output_dir" in job_payload else Job
        job = job_type.from_mapping(job_payload, base_dir=base_dir)
        output = (
            Output.from_mapping(output_payload, base_dir=output_base_dir or base_dir)
            if output_payload is not None
            else None
        )
        return cls(
            job=job,
            output=output,
            _secrets=frozenset(secrets),
            _parameter_values=parameter_values,
            **payload,
        )


class GenerationPlan:
    """Inspect validated units, then enter to allocate and protect matrix storage.

    Execute all saved matrix units before leaving the context. The lock spans
    the complete run, so a queued invocation can resume its predecessor's cells.
    """

    def __init__(
        self,
        provider: Provider | type[Provider],
        job: Job,
        *,
        output: Output | None = None,
        secrets: Iterable[str] = (),
        store=None,
    ) -> None:
        self.output = output if output is not None else job if isinstance(job, StoredJob) else None
        self._cells = (
            _validated_cells(provider, job, store=store) if job.matrix_axes is not None else None
        )
        generations = (
            [(c.job, c.parameters) for c in self._cells]
            if self._cells is not None
            else [(job, _validated_parameters(provider, job, store=store))] * job.iterations
        )
        automatic = [
            p.seed_field is not None and j.parameters.get(p.seed_field) is None
            for j, p in generations
        ]
        seeds = iter(random.sample(range(2**31), sum(automatic)))
        units = []
        for index, ((child, parameters), assign) in enumerate(
            zip(generations, automatic, strict=True)
        ):
            if assign:
                parameters = type(parameters).model_validate(
                    {**child.parameters, parameters.seed_field: next(seeds)},
                    context={"base_dir": child.base_dir, "store": store},
                )
            values = copy.deepcopy(child.parameters)
            if parameters.seed_field is not None:
                values[parameters.seed_field] = getattr(parameters, parameters.seed_field)
            child = child.model_copy(update={"parameters": values, "iterations": 1})
            cell = self._cells[index] if self._cells is not None else None
            units.append(
                GenerationUnit(
                    child,
                    parameters,
                    self.output,
                    iteration=None if cell else index + 1,
                    cell=cell.cell if cell else None,
                    coords=cell.coords if cell else None,
                    _secrets=frozenset(set(secrets) | _parameter_secrets(parameters)),
                    _local_paths=frozenset(
                        str(path)
                        for path in provider._local_inputs(parameters)
                        if isinstance(path, Path)
                    ),
                )
            )
        self.units = tuple(units)
        self._lock = None
        self._entered = False

    @classmethod
    def _from_units(cls, provider, units, *, store=None):
        """Reuse persisted units without expanding jobs or assigning seeds again."""
        plan = object.__new__(cls)
        plan.units = tuple(units)
        plan.output = units[0].output if units else None
        plan._cells = None
        plan._lock = None
        plan._entered = False
        if units and units[0].cell is not None and any(u.take is None for u in units):
            restored = []
            for unit in units:
                parameters = provider.validate(unit.job, store=store)
                if unit._parameter_values is not None:
                    paths = {str(path) for path in provider._local_inputs(parameters)}
                    parameters = _replay_parameters(parameters, unit._parameter_values, paths)
                restored.append(replace(unit, parameters=parameters))
            plan.units = tuple(restored)
            plan._cells = tuple(_Cell(u.cell, u.coords, u.job, u.parameters) for u in plan.units)
        return plan

    def _reserve_plain(self):
        """Reserve durable service layouts before sending, using the normal take rule."""
        units = []
        for unit in self.units:
            if unit.take is None:
                take = next_take(unit.output.output_dir)
                while True:
                    try:
                        _make_output_dir(_output_stem(unit.output, take).parent)
                        break
                    except FileExistsError:
                        take += 1
                unit = replace(unit, take=take)
            units.append(unit)
        self.units = tuple(units)
        return self.units

    async def __aenter__(self) -> tuple[GenerationUnit, ...]:
        if self._entered:
            raise RuntimeError("The generation plan is already entered")
        self._entered = True
        if self.output is None:
            return self.units
        if self.units[0].cell is None:
            return self.units
        self._lock = _matrix_lock(self.output)
        try:
            await self._lock.acquire()
        except BaseException:
            self._lock = None
            raise
        try:
            if self._cells is None:
                return self.units
            take = _matrix_take(self.output, self._cells)
            units = []
            for cell, unit in zip(self._cells, self.units, strict=True):
                skipped = _cell_completed(self.output, cell.cell, take)
                child = _cell_job(cell, unit.parameters, self.output, take)
                unit = replace(unit, job=child, take=take, skipped=skipped)
                if not skipped:
                    _write_child(cell, self.output, take, child, secrets=unit._secrets)
                units.append(unit)
            self.units = tuple(units)
            return self.units
        except BaseException:
            self._lock.release()
            self._lock = None
            raise

    async def __aexit__(self, *args: Any) -> None:
        if self._lock is not None:
            self._lock.release()
            self._lock = None
