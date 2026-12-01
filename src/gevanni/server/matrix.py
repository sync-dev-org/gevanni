"""Cartesian job expansion, validation and storage for resumable matrix runs."""

import asyncio
import copy
import itertools
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from weakref import WeakValueDictionary

from gevanni.core.errors import JobValidationError, ValidationIssue, validation_error
from gevanni.core.models import Model
from gevanni.core.providers.base import Provider
from gevanni.core.results import redact_value
from gevanni.helper._naming import _output_entry_id
from gevanni.server.media import (
    _make_output_dir,
    _output_stem,
    _saved_output_exists,
)
from gevanni.server.schema import Job, Output, StoredJob

_output_locks: WeakValueDictionary[tuple[asyncio.AbstractEventLoop, Path, int], asyncio.Lock] = (
    WeakValueDictionary()
)


def _matrix_lock(output: Output) -> asyncio.Lock:
    """Share an output/version lock across sessions on the current event loop."""
    key = (asyncio.get_running_loop(), output.output_dir.resolve(), output.version)
    lock = _output_locks.get(key)
    if lock is None:
        lock = asyncio.Lock()
        _output_locks[key] = lock
    return lock


@dataclass(frozen=True)
class _Cell:
    cell: int
    coords: dict[str, Any]
    job: Job
    parameters: Model


def _validated_cells(
    provider: Provider | type[Provider], job: Job, *, store=None
) -> tuple[_Cell, ...]:
    if job.matrix_axes is None:
        raise validation_error(ValueError("Use run_all for jobs without matrix_axes"))
    axes = job.matrix_axes.axes
    cells = []
    issues = []
    for number, combo in enumerate(
        itertools.product(*(axis.replacement_groups for axis in axes)), start=1
    ):
        parameters = copy.deepcopy(job.parameters)
        coords = {}
        for axis, values in zip(axes, combo, strict=True):
            for field, value in zip(axis.parameter_fields, values, strict=True):
                coords[field] = copy.deepcopy(value)
                if value is not None:
                    parameters[field] = copy.deepcopy(value)
        child = Job.from_mapping(
            {
                "app_id": job.app_id,
                "parameters": parameters,
                "max_concurrency": job.max_concurrency,
            },
            base_dir=job.base_dir,
        )
        try:
            validated = provider.validate(child, store=store)
        except ValueError as error:
            issues.extend(
                ValidationIssue(("cells", number, *(issue.location or ())), issue.message)
                for issue in validation_error(error).issues
            )
        else:
            cells.append(_Cell(number, coords, child, validated))
    if issues:
        raise JobValidationError(tuple(issues))
    destinations = [
        destination
        for cell in cells
        if (destination := cell.parameters.external_destination()) is not None
    ]
    if len(destinations) != len(set(destinations)):
        raise validation_error(
            ValueError("Multiple matrix cells target the same external destination")
        )
    return tuple(cells)


def _cell_dir(output: Output, cell: int, take: int) -> Path:
    return _output_stem(output, take, cell=cell).parent


def _cell_completed(output: Output, cell: int, take: int) -> bool:
    folder = _cell_dir(output, cell, take)
    if not folder.is_dir():
        return False
    if _saved_output_exists(output, take, cell=cell):
        return True
    for path in folder.iterdir():
        match = re.fullmatch(r"v([1-9][0-9]*)-([1-9][0-9]*)", path.name)
        if path.is_dir() and match:
            child_output = Output(output_dir=folder, slug=output.slug, version=int(match[1]))
            if _saved_output_exists(child_output, int(match[2])):
                return True
    return False


def _matrix_take(output: Output, cells: tuple[_Cell, ...]) -> int:
    takes = []
    if output.output_dir.is_dir():
        for path in output.output_dir.iterdir():
            match = re.fullmatch(rf"c[1-9]\d*-v{output.version}-([1-9]\d*)", path.name)
            if path.is_dir() and match:
                takes.append(int(match[1]))
    if not takes:
        return 1
    latest = max(takes)
    return (
        latest + 1 if all(_cell_completed(output, cell.cell, latest) for cell in cells) else latest
    )


def _cell_job(cell: _Cell, parameters: Model, output: Output | None, take: int | None) -> Job:
    values = copy.deepcopy(cell.job.parameters)
    if parameters.seed_field is not None:
        values[parameters.seed_field] = getattr(parameters, parameters.seed_field)
    payload = {
        "app_id": cell.job.app_id,
        "parameters": values,
        "iterations": 1,
        "max_concurrency": cell.job.max_concurrency,
    }
    if output is None:
        return Job.from_mapping(payload, base_dir=cell.job.base_dir)
    folder = _cell_dir(output, cell.cell, take)
    child = StoredJob.from_mapping(
        {
            **payload,
            "output_dir": folder.resolve(),
            "slug": output.slug,
            "version": output.version,
        },
        base_dir=cell.job.base_dir,
    )
    # Saving follows Output's base; input paths still follow the original job's base.
    child._output_dir_value = str(Path(output._output_dir_value) / folder.name)
    child._resolved_inputs = cell.job._resolved_inputs
    return child


def _write_child(cell: _Cell, output: Output, take: int, job: Job, *, secrets=()) -> None:
    folder = _cell_dir(output, cell.cell, take)
    _make_output_dir(folder, exist_ok=True)
    entry = _output_entry_id(output)
    prefix = f"{entry}_" if entry is not None else ""
    # Compiled child files retain their standalone path resolution. The cell job
    # supplied to observers and result helpers keeps the caller's input spelling.
    parameters = cell.parameters.model_dump(mode="json", exclude_unset=True)
    if cell.parameters.seed_field is not None:
        parameters[cell.parameters.seed_field] = job.parameters[cell.parameters.seed_field]
    with (folder / f"{prefix}{folder.name}-job.json").open("w", encoding="utf-8") as file:
        json.dump(
            redact_value(
                {**job.model_dump(mode="json", exclude_unset=True), "parameters": parameters},
                secrets,
            ),
            file,
            ensure_ascii=False,
            allow_nan=False,
            indent=2,
        )
        file.write("\n")
