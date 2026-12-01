"""Notifications combine job, outcome and error types without making them depend on events."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Literal

from gevanni.core.errors import GevanniError
from gevanni.core.jobs import Job
from gevanni.core.results import Result


@dataclass(frozen=True)
class GenerationEvent:
    """Acceptance, completed submission or outcome of one provider operation."""

    kind: Literal["accepted", "submitted", "finished"]
    job: Job
    result: Result | None = None
    error: GevanniError | None = None


GenerationObserver = Callable[[GenerationEvent], Awaitable[None] | None]
