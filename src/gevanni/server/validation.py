"""Parse and settle a whole job without contacting a provider."""

import copy
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from gevanni.core import InputResolver, Provider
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
