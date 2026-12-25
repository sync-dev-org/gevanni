"""Parse and settle a whole job without contacting a provider."""

import copy
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from gevanni.core import (
    InputResolver,
    Provider,
    ValidationIssue,
    default_registry,
    validation_error,
)
from gevanni.server.schema import Job
from gevanni.server.units import GenerationUnit, expand


def prepare(
    provider: type[Provider],
    payload: Job | Mapping[str, Any],
    *,
    base_dir: Path | None,
    input_resolver: InputResolver | None,
) -> tuple[Job, tuple[GenerationUnit, ...]]:
    job = (
        copy.deepcopy(payload)
        if isinstance(payload, Job)
        else Job.from_mapping(copy.deepcopy(payload), base_dir=base_dir or Path.cwd())
    )
    return job, expand(provider, job, input_resolver)


def input_reference_issues(provider: str, job: Mapping[str, Any]) -> tuple[ValidationIssue, ...]:
    """Locate the broken URLs and local file paths that the standard server rejects in a job.

    The issues have the locations and messages of the standard server's validation.
    Both the original parameters and the matrix values are checked, and each location
    is the position written in the job. The result is empty when there is no such reference.

    This opens no files, contacts no provider and needs no credentials. It does not
    validate the rest of the job. An unknown provider or model and a malformed job
    raise JobValidationError.
    """
    for declared in default_registry().all():
        if declared.name == provider:
            return provider_reference_issues(declared, job)
    raise validation_error(ValueError(f"Unknown provider: {provider}"))


def provider_reference_issues(
    provider: type[Provider], payload: Mapping[str, Any]
) -> tuple[ValidationIssue, ...]:
    """Check the original fields and each replacement, even if no task uses the original."""
    job = Job.from_mapping(payload, base_dir=Path.cwd())
    try:
        model = provider.model_for(job.app_id)
    except ValueError as error:
        raise validation_error(error) from None
    issues = [
        _reference_issue(location, problem)
        for location, problem in model.input_reference_problems(job.parameters).items()
    ]
    if job.matrix_axes:
        for index, axis in enumerate(job.matrix_axes.axes):
            for row, values in enumerate(axis.replacement_groups):
                for column, name in enumerate(axis.parameter_fields):
                    value = values[column]
                    if value is None:
                        continue
                    path = ("values", row) if axis.field is not None else ("value_set", row, column)
                    for location, problem in model.input_reference_problems({name: value}).items():
                        written = ("matrix_axes", "axes", index, *path, *location[1:])
                        issues.append(_reference_issue(written, problem))
    return tuple(issues)


def _reference_issue(location: tuple[str | int, ...], problem: str) -> ValidationIssue:
    name = "".join(
        f"[{part}]" if isinstance(part, int) else f".{part}" for part in location
    ).lstrip(".")
    if problem == "invalid_url":
        return ValidationIssue(
            location,
            f"{name} is not a valid public HTTP or HTTPS URL. Write a valid URL in {name}.",
        )
    return ValidationIssue(
        location,
        f"{name} is not an uploaded input or a URL accepted by this field. "
        "Use POST /api/uploads and put the returned input object here.",
    )
