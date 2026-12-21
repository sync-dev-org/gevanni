"""Build provider operations and their display values in one validation pass."""

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, replace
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
        value = value.model_dump(exclude_unset=True, by_alias=False)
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
            parameters=_portable(unit.spec.parameters, task_inputs),
            label=_portable(unit.spec.label, task_inputs),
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


def public_job(job: WholeJob, inputs: _InputPaths, model: type[Model]) -> dict:
    written = job.model_dump(exclude_unset=True, exclude={"client_metadata"})
    written["parameters"] = model.parameters_for_writeback(
        _portable(written["parameters"], inputs), target="record"
    )

    def write_axis_value(name, value):
        values = model.parameters_for_writeback(_portable({name: value}, inputs), target="record")
        return values.get(name)

    if matrix := written.get("matrix_axes"):
        for axis in matrix["axes"]:
            if axis.get("field") is not None:
                name = axis["field"]
                axis["values"] = [write_axis_value(name, item) for item in axis["values"]]
            else:
                names = axis["fields"]
                for row in axis["value_set"]:
                    row[:] = [
                        write_axis_value(name, item) for name, item in zip(names, row, strict=True)
                    ]
    return written


def _draw_seeds(choices: range, count: int) -> Iterator[int]:
    while count:
        batch = min(count, len(choices))
        yield from sample(choices, batch)
        count -= batch


def expand(
    provider: type[Provider],
    job: WholeJob,
    input_resolver: InputResolver | None,
) -> tuple[GenerationUnit, ...]:
    try:
        job_model = provider.model_for(job.app_id)
    except ValueError as error:
        raise validation_error(error) from None

    candidates = tuple(cells(job))
    seed_field = job_model.seed_field
    seed_count = sum(
        seed_field is not None and values.get(seed_field) is None for values, _ in candidates
    )
    choices = job_model.automatic_seed_range() if seed_count else range(0)
    seeds = _draw_seeds(choices, seed_count)
    issues = []
    units = []
    destinations = set()
    for number, (values, label) in enumerate(candidates, 1):
        child = Job.from_mapping(
            {"app_id": job.app_id, "parameters": values}, base_dir=job.base_dir
        )
        try:
            parameters = provider.validate(child, input_resolver=input_resolver)
        except ValueError as error:
            failures = validation_error(error).issues
            if job.matrix_axes is None:
                raise JobValidationError(failures) from None
            issues.extend(
                ValidationIssue(("cells", number, *(issue.location or ())), issue.message)
                for issue in failures
            )
            continue

        if (
            seed_field is not None
            and choices
            and values.get(seed_field) is None
            and parameters.accepts_automatic_seed()
        ):
            seed = {seed_field: next(seeds)}
            parameters = parameters.model_copy(update=seed)
            child = child.model_copy(update={"parameters": {**child.parameters, **seed}})

        if destination := parameters.external_destination():
            if destination in destinations:
                issues.append(
                    ValidationIssue(
                        ("parameters",), "Multiple tasks target the same external destination"
                    )
                )
            destinations.add(destination)
        model = type(parameters)
        # Only the resolved task includes defaults that were absent from the submitted job.
        display = model.parameters_for_writeback(
            parameters.model_dump(by_alias=False), target="record"
        )
        if label is not None:
            label = model.parameters_for_writeback(label, target="record")
        spec = TaskSpec(number, display, display.get(seed_field), label)
        units.append(GenerationUnit(spec, child, parameters))

    if issues:
        raise JobValidationError(tuple(issues))
    return tuple(units)
