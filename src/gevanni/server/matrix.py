"""Cartesian parameter combinations, validated before any task is sent."""

import copy
import itertools
from dataclasses import dataclass
from typing import Any

from gevanni.core import JobValidationError, Model, Provider, ValidationIssue, validation_error
from gevanni.server.schema import Job


@dataclass(frozen=True)
class Cell:
    number: int
    label: dict[str, Any]
    job: Job
    parameters: Model


def validated_cells(
    provider: Provider | type[Provider], job: Job, *, store=None
) -> tuple[Cell, ...]:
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
            cells.append(Cell(number, coords, child, validated))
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
