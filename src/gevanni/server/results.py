"""Saved results and whole-job positions, extending provider outcomes."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from gevanni.core import Artifact as CoreArtifact
from gevanni.core import ExternalReceipt as CoreReceipt
from gevanni.core import GenerationEvent as CoreEvent
from gevanni.core import Result as CoreResult
from gevanni.core.results import redact_result, redact_value
from gevanni.server.schema import Job


@dataclass(frozen=True)
class Artifact(CoreArtifact):
    file_path: Path | None = None


@dataclass(frozen=True)
class ExternalReceipt(CoreReceipt):
    file_path: Path | None = None


@dataclass(frozen=True)
class Result(CoreResult):
    artifacts: tuple[Artifact, ...] = ()
    receipt: ExternalReceipt | None = None
    take: int | None = None
    iteration: int | None = None
    cell: int | None = None


@dataclass(frozen=True)
class GenerationEvent(CoreEvent):
    iteration: int | None = None
    cell: int | None = None


GenerationObserver = Callable[[GenerationEvent], Awaitable[None] | None]


@dataclass(frozen=True)
class CellResult:
    """One submitted matrix cell; exceptions retain a None result in their position."""

    cell: int
    coords: dict[str, Any]
    result: Result | None
    job: Job | None = None


@dataclass(frozen=True)
class SkippedCell:
    """A cell whose existing output proves completion in the shared take."""

    cell: int
    take: int


@dataclass(frozen=True)
class MatrixResult:
    """Submitted cells in cell order and the cells omitted when resuming."""

    cells: tuple[CellResult, ...]
    skipped_cells: tuple[SkippedCell, ...] = ()


def _redact_matrix_result(result: MatrixResult, secrets: Iterable[str]) -> MatrixResult:
    return replace(
        result,
        cells=tuple(
            replace(
                cell,
                coords=redact_value(cell.coords, secrets),
                result=redact_result(cell.result, secrets) if cell.result is not None else None,
                job=cell.job.model_copy(update=redact_value(cell.job.model_dump(), secrets))
                if cell.job is not None
                else None,
            )
            for cell in result.cells
        ),
    )
