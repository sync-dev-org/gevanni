"""Expand an ordered Cartesian product without validating provider parameters."""

from collections.abc import Iterator
from copy import deepcopy
from itertools import product
from typing import Any

from gevanni.server.schema import Job


def cells(job: Job) -> Iterator[tuple[dict[str, Any], dict[str, Any] | None]]:
    if job.matrix_axes is None:
        for _ in range(job.iterations):
            yield deepcopy(job.parameters), None
        return

    axes = job.matrix_axes.axes
    for combination in product(*(axis.replacement_groups for axis in axes)):
        label = {
            field: value
            for axis, values in zip(axes, combination, strict=True)
            for field, value in zip(axis.parameter_fields, values, strict=True)
        }
        replacements = {key: value for key, value in label.items() if value is not None}
        yield deepcopy({**job.parameters, **replacements}), deepcopy(label)
