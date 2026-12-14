"""Build provider operations and their display values in one validation pass."""

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from hashlib import file_digest
from pathlib import Path
from random import sample

from pydantic import BaseModel

from gevanni.core import (
    InputFile,
    InputResolver,
    Job,
    JobValidationError,
    Model,
    Provider,
    ValidationIssue,
    input_mime,
    parameter_secrets,
    redact_value,
    validation_error,
)
from gevanni.server.contracts import TaskSpec
from gevanni.server.matrix import cells
from gevanni.server.schema import Job as WholeJob

type _Location = tuple[str | int, ...]
type _Descriptor = dict[str, str]
type _InputPaths = dict[_Location, dict[str | InputFile, _Descriptor]]


@dataclass(frozen=True)
class GenerationUnit:
    spec: TaskSpec
    job: Job
    parameters: Model
    secrets: frozenset[str] = field(repr=False)
    record_job: Job | None = None
    record_inputs: tuple[dict, ...] | None = None

    @property
    def needs_input_hashes(self) -> bool:
        return any(
            isinstance(item.file, Path) or item.file.descriptor is None
            for item in self.job.resolved_inputs or ()
        )


def _portable(value, inputs: _InputPaths, location: _Location = ()):
    if isinstance(value, BaseModel):
        return {
            name: _portable(getattr(value, name), inputs, (*location, name))
            for name in type(value).model_fields
        }
    if isinstance(value, Mapping):
        return {key: _portable(item, inputs, (*location, key)) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [_portable(item, inputs, (*location, index)) for index, item in enumerate(value)]
    if isinstance(value, InputFile):
        return inputs.get(location, {}).get(value, value.descriptor or value.filename)
    if isinstance(value, str | Path):
        return inputs.get(location, {}).get(str(value), value)
    return value


def public_inputs(
    units: tuple[GenerationUnit, ...],
) -> tuple[tuple[GenerationUnit, ...], _InputPaths]:
    """Describe each local input once for admission, task state and generation records."""
    digests: dict[Path, str] = {}
    job_inputs: _InputPaths = {}
    public_units = []
    for unit in units:
        inputs = unit.job.resolved_inputs or ()
        if not unit.needs_input_hashes:
            public_units.append(unit)
            continue

        task_inputs: _InputPaths = {}
        by_identity = {}
        for item in inputs:
            file = item.file
            descriptor = file.descriptor if isinstance(file, InputFile) else None
            if descriptor is None:
                path = file.path if isinstance(file, InputFile) else file
                digest = digests.get(path)
                if digest is None:
                    try:
                        with file.open("rb") as contents:
                            digest = file_digest(contents, "sha256").hexdigest()
                    except OSError:
                        raise validation_error(
                            ValueError("Could not read a local input file")
                        ) from None
                    digests[path] = digest
                filename = file.filename if isinstance(file, InputFile) else Path(item.written).name
                descriptor = {
                    "digest": f"sha256:{digest}",
                    "filename": filename,
                    "mime_type": input_mime(file) or "application/octet-stream",
                }
                # Each position belongs to one resolved file in this task. The
                # original job can use other files at that position in other cells.
                key = file if isinstance(file, InputFile) else item.written
                task_inputs[item.location] = {key: descriptor, str(file): descriptor}
                job_inputs.setdefault(item.location, {})[key] = descriptor
            by_identity[
                tuple(descriptor[field] for field in ("digest", "filename", "mime_type"))
            ] = {
                "input": descriptor,
                "sha256": descriptor["digest"].removeprefix("sha256:"),
            }

        parameters = _portable(unit.job.parameters, task_inputs)
        spec = replace(
            unit.spec,
            parameters=redact_value(_portable(unit.spec.parameters, task_inputs), unit.secrets),
            label=redact_value(_portable(unit.spec.label, task_inputs), unit.secrets),
        )
        public_units.append(
            replace(
                unit,
                spec=spec,
                record_job=unit.job.model_copy(update={"parameters": parameters}),
                record_inputs=tuple(by_identity.values()),
            )
        )
    return tuple(public_units), job_inputs


def public_job(job: WholeJob, inputs: _InputPaths) -> dict:
    borrowed = {
        file: descriptor
        for entries in inputs.values()
        for file, descriptor in entries.items()
        if isinstance(file, InputFile)
    }
    written = job.model_dump(
        mode="json",
        exclude_unset=True,
        exclude={"client_metadata"},
        fallback=lambda value: (
            borrowed.get(value, value.descriptor or value.filename)
            if isinstance(value, InputFile)
            else None
        ),
    )
    if not inputs:
        return written
    written["parameters"] = _portable(written["parameters"], inputs)
    if matrix := written.get("matrix_axes"):
        for axis in matrix["axes"]:
            if axis.get("field") is not None:
                axis["values"] = [
                    _portable(item, inputs, (axis["field"],)) for item in axis["values"]
                ]
            else:
                axis["value_set"] = [
                    [
                        _portable(item, inputs, (name,))
                        for name, item in zip(axis["fields"], row, strict=True)
                    ]
                    for row in axis["value_set"]
                ]
    return written


def expand(
    provider: type[Provider],
    job: WholeJob,
    input_resolver: InputResolver | None,
) -> tuple[GenerationUnit, ...]:
    try:
        seed_field = provider.model_for(job.app_id).seed_field
    except ValueError as error:
        raise validation_error(error) from None

    candidates = tuple(cells(job))
    seed_count = sum(
        seed_field is not None and values.get(seed_field) is None for values, _ in candidates
    )
    seeds = iter(sample(range(2**31), seed_count))
    issues = []
    units = []
    destinations = set()
    for number, (values, label) in enumerate(candidates, 1):
        if seed_field is not None and values.get(seed_field) is None:
            values[seed_field] = next(seeds)
        child = Job.from_mapping(
            {"app_id": job.app_id, "parameters": values}, base_dir=job.base_dir
        )
        try:
            parameters = provider.validate(child, input_resolver=input_resolver)
        except ValueError as error:
            failures = validation_error(error, provider.known_secrets()).issues
            if job.matrix_axes is None:
                raise JobValidationError(failures) from None
            issues.extend(
                ValidationIssue(("cells", number, *(issue.location or ())), issue.message)
                for issue in failures
            )
            continue

        if destination := parameters.external_destination():
            if destination in destinations:
                issues.append(
                    ValidationIssue(
                        ("parameters",), "Multiple tasks target the same external destination"
                    )
                )
            destinations.add(destination)
        secrets = frozenset(parameter_secrets(parameters) | provider.known_secrets())
        settled = child.model_copy(update={"parameters": _portable(parameters, {})})
        display = redact_value(settled.model_dump(mode="json")["parameters"], secrets)
        spec = TaskSpec(number, display, display.get(seed_field), redact_value(label, secrets))
        units.append(GenerationUnit(spec, child, parameters, secrets))

    if issues:
        raise JobValidationError(tuple(issues))
    return tuple(units)
