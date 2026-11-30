"""The common, input-only job schema and JSON loading."""

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal, NoReturn, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PrivateAttr,
    ValidationError,
    field_validator,
    model_validator,
)

from gevanni.errors import validation_error
from gevanni.inputs import ResolvedInput


def _reject_json_constant(value: str) -> NoReturn:
    raise ValueError(f"Invalid JSON number: {value}")


class JobFields(BaseModel):
    """Shared schema parsing for mapping and JSON inputs."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    _base_dir: Path = PrivateAttr(default_factory=Path.cwd)

    def __init__(self, **data: Any) -> None:
        try:
            super().__init__(**data)
        except ValidationError as error:
            raise validation_error(error) from None

    @classmethod
    def from_mapping(cls, payload: Mapping[str, Any], *, base_dir: Path) -> Self:
        try:
            if not isinstance(payload, Mapping):
                raise ValueError("The job root must be a mapping")
            job = cls(**dict(payload))
        except ValueError as error:
            raise validation_error(error) from None
        job._base_dir = Path(base_dir).resolve()
        if isinstance(job, Output):
            job = job.model_copy(update={"output_dir": (job.base_dir / job.output_dir).resolve()})
        return job

    @classmethod
    def from_json(cls, path: Path) -> Self:
        path = Path(path)
        if path.suffix.lower() in {".yaml", ".yml"}:
            raise validation_error(ValueError("Use a JSON job file instead of .yaml or .yml"))
        path = path.resolve()
        try:
            payload = json.loads(
                path.read_text(encoding="utf-8"), parse_constant=_reject_json_constant
            )
        except (OSError, ValueError) as error:
            raise validation_error(error) from None
        return cls.from_mapping(payload, base_dir=path.parent)

    @property
    def base_dir(self) -> Path:
        return self._base_dir


class Output(JobFields):
    """Destination information used only when outputs are saved locally."""

    output_dir: Path
    slug: str = Field(min_length=1)
    version: int = Field(default=1, ge=1, strict=True)

    _output_dir_value: str = PrivateAttr()

    def __init__(self, **data: Any) -> None:
        super().__init__(**data)
        # Keep the supplied spelling separately from the path used for storage.
        self._output_dir_value = str(data["output_dir"])

    @field_validator("slug")
    @classmethod
    def filename_component(cls, value: str) -> str:
        if value in {".", ".."} or any(c in value for c in "/\\\x00"):
            raise ValueError("slug must be a single filename component")
        return value


class ModelJobFields(JobFields):
    """The model identifier shared by generation and stored-interaction jobs."""

    app_id: str = Field(min_length=1)

    _resolved_inputs: tuple[ResolvedInput, ...] | None = PrivateAttr(default=None)


class OutputJob(Output, ModelJobFields):
    """Model and destination fields needed by the CLI to retrieve an interaction."""

    parameters: dict[str, Any] = Field(default_factory=dict)


class MatrixAxis(BaseModel):
    """One parameter or a synchronized group of parameters in a Cartesian product."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    field: str | None = None
    values: list[Any] | None = Field(default=None, min_length=1)
    fields: list[str] | None = Field(default=None, min_length=1)
    value_set: list[list[Any]] | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def axis_shape(self) -> Self:
        single = self.field is not None or self.values is not None
        grouped = self.fields is not None or self.value_set is not None
        if single and grouped:
            raise ValueError("matrix axis field/values and fields/value_set are mutually exclusive")
        if single and self.field is not None and self.values is not None:
            return self
        if grouped and self.fields is not None and self.value_set is not None:
            if any(len(row) != len(self.fields) for row in self.value_set):
                raise ValueError("matrix axis value_set rows must match the number of fields")
            return self
        raise ValueError("matrix axis requires field/values or fields/value_set together")

    @property
    def parameter_fields(self) -> tuple[str, ...]:
        return tuple(self.fields) if self.fields is not None else (self.field,)

    @property
    def replacement_groups(self) -> tuple[tuple[Any, ...], ...]:
        if self.value_set is not None:
            return tuple(tuple(row) for row in self.value_set)
        return tuple((value,) for value in self.values)


class MatrixAxes(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    mode: Literal["cartesian"]
    axes: list[MatrixAxis] = Field(min_length=1)


class Job(ModelJobFields):
    """A generation job with parameters to validate before submission."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    parameters: dict[str, Any]
    iterations: int = Field(default=1, ge=1, strict=True)
    max_concurrency: int = Field(default=8, ge=1, strict=True)
    matrix_axes: MatrixAxes | None = None

    @model_validator(mode="after")
    def matrix_parameters_exist(self) -> Self:
        if self.matrix_axes is not None:
            missing = [
                field
                for axis in self.matrix_axes.axes
                for field in axis.parameter_fields
                if field not in self.parameters
            ]
            if missing:
                raise ValueError(f"matrix_axes references unknown parameter fields: {missing!r}")
        return self

    @classmethod
    def from_mapping(cls, payload: Mapping[str, Any], *, base_dir: Path) -> Self:
        if isinstance(payload, Mapping):
            payload = {
                name: value
                for name, value in payload.items()
                if name not in {"results", "input_files"}
            }
        if (
            cls is Job
            and isinstance(payload, Mapping)
            and {"output_dir", "slug", "version"}.intersection(payload)
        ):
            # A CLI JSON may contain a destination. Validate that full schema, then
            # leave saving to the caller's separate Output value.
            stored = StoredJob.from_mapping(payload, base_dir=base_dir)
            payload = {
                name: getattr(stored, name)
                for name in ("app_id", "parameters", "iterations", "max_concurrency", "matrix_axes")
            }
        return super().from_mapping(payload, base_dir=base_dir)


class StoredJob(Job, OutputJob):
    """The CLI job combines generation input and a required local destination."""

    model_config = ConfigDict(extra="forbid", frozen=True)


def load_job(path: Path) -> StoredJob:
    return StoredJob.from_json(path)


def load_output_job(path: Path) -> OutputJob:
    return OutputJob.from_json(path)
