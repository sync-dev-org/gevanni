"""Whole-job input and Cartesian expansion settings."""

from collections.abc import Iterable, Iterator, Mapping
from json import dumps
from math import isfinite
from pathlib import Path
from typing import Annotated, Any, Literal, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    ValidationError,
    field_validator,
    model_validator,
)
from pydantic_core import InitErrorDetails, PydanticCustomError

from gevanni.core import ModelJobFields


def _items(value: Any) -> Iterable[tuple[str | int, Any]]:
    if isinstance(value, Mapping):
        return value.items()
    if isinstance(value, BaseModel):
        return value
    if isinstance(value, list | tuple):
        return enumerate(value)
    return ()


def _finite_numbers(value: Any, path: tuple[str | int, ...] = ()) -> Any:
    """Check numbers retained in the submitted job, including values replaced in every cell."""
    if isinstance(value, float) and not isfinite(value):
        raise ValidationError.from_exception_data(
            "Job", [{"type": "finite_number", "loc": path, "input": value}]
        )
    for key, item in _items(value):
        _finite_numbers(item, (*path, key))
    return value


def _is_utf8_text(value: str) -> bool:
    try:
        value.encode()
    except UnicodeEncodeError:
        return False
    return True


def _text_errors(value: Any, path: tuple[str | int, ...] = ()) -> Iterator[InitErrorDetails]:
    """Locate text that no UTF-8 response or record could hold, such as half of an emoji."""
    if isinstance(value, str) and not _is_utf8_text(value):
        error = PydanticCustomError(
            "unpaired_surrogate",
            "The text contains an unpaired surrogate, which UTF-8 cannot represent. "
            "Write the complete character or remove it.",
        )
        yield {"type": error, "loc": path, "input": value}
    for key, item in _items(value):
        if isinstance(key, str) and not _is_utf8_text(key):
            # The response can hold neither this name nor a location containing it.
            error = PydanticCustomError(
                "unpaired_surrogate",
                "The field name {name} contains an unpaired surrogate, which UTF-8 cannot "
                "represent. Write the complete character or remove it.",
                {"name": ascii(key)},
            )
            yield {"type": error, "loc": path, "input": item}
        else:
            yield from _text_errors(item, (*path, key))


_ParameterValue = Annotated[Any, AfterValidator(_finite_numbers)]


class MatrixAxis(BaseModel):
    """One parameter or a synchronized group of parameters in a Cartesian product."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    field: str | None = None
    values: list[_ParameterValue] | None = Field(default=None, min_length=1)
    fields: list[str] | None = Field(default=None, min_length=1)
    value_set: list[list[_ParameterValue]] | None = Field(default=None, min_length=1)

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

    parameters: dict[str, _ParameterValue]
    iterations: int = Field(default=1, ge=1, strict=True)
    max_concurrency: int = Field(default=8, ge=1, strict=True)
    matrix_axes: MatrixAxes | None = None
    client_metadata: dict[str, JsonValue] | None = None

    @model_validator(mode="before")
    @classmethod
    def text_is_utf8(cls, value):
        if errors := list(_text_errors(value)):
            raise ValidationError.from_exception_data("Job", errors)
        return value

    @field_validator("client_metadata", mode="before")
    @classmethod
    def metadata_is_an_object(cls, value):
        if not isinstance(value, dict):
            raise ValueError("client_metadata must be a JSON object")
        return value

    @field_validator("client_metadata")
    @classmethod
    def metadata_is_finite(cls, value):
        try:
            dumps(value, allow_nan=False)
        except ValueError:
            raise ValueError("client_metadata must contain JSON values") from None
        return value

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
        return super().from_mapping(payload, base_dir=base_dir)


def load_job(path: Path) -> Job:
    return Job.from_json(path)
