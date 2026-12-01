"""The common, input-only job schema and JSON loading."""

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any, NoReturn, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PrivateAttr,
    ValidationError,
)

from gevanni.core.errors import validation_error
from gevanni.core.inputs import ResolvedInput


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


class ModelJobFields(JobFields):
    """The model identifier shared by generation and stored-interaction jobs."""

    app_id: str = Field(min_length=1)

    _resolved_inputs: tuple[ResolvedInput, ...] | None = PrivateAttr(default=None)

    @property
    def resolved_inputs(self):
        """Local input records produced by provider parameter validation."""
        return self._resolved_inputs


class Job(ModelJobFields):
    """Model and inputs for one provider generation, without execution or storage layout."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    parameters: dict[str, Any]


def parameter_secrets(value: Any) -> set[str]:
    if isinstance(value, BaseModel):
        values = (
            set(value.configured_secret_values())
            if hasattr(value, "configured_secret_values")
            else set()
        )
        return values.union(
            *(parameter_secrets(getattr(value, n)) for n in type(value).model_fields)
        )
    if isinstance(value, Mapping):
        return set().union(*(parameter_secrets(item) for item in value.values()))
    if isinstance(value, list | tuple):
        return set().union(*(parameter_secrets(item) for item in value))
    return set()
