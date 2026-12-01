"""Identity formatting shared by saved-file records and application output names."""

import re

from gevanni.helper._types import Output

_ENTRY_NAME = re.compile(r"(G-[0-9]{4})_.+")


def _output_entry_id(job: Output) -> str | None:
    match = _ENTRY_NAME.fullmatch(job.output_dir.parent.name)
    return match[1] if match is not None else None


def _output_identity(job: Output) -> str:
    return job.output_dir.parent.name if _output_entry_id(job) is not None else job.slug
