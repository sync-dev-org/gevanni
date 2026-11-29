"""One atomic, secret-safe JSON record per REST submission."""

import json
import logging
import os
import tempfile
import warnings
from pathlib import Path
from typing import Any

from gevanni.auth import redact
from gevanni.results import _redact_value
from gevanni.server.validation import resolve_path


class JobStore:
    def __init__(self, root: Path, *, secrets: set[str]) -> None:
        self.folder = resolve_path(root, ".gevanni/jobs")
        self.folder.mkdir(parents=True, exist_ok=True)
        self.records = {}
        for path in self.folder.glob("*.json"):
            try:
                self.records[path.stem] = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, UnicodeError, json.JSONDecodeError):
                message = f"Could not read job record: {redact(str(path), secrets)}"
                logging.getLogger(__name__).warning(message)
                warnings.warn(message, RuntimeWarning, stacklevel=2)

    def write(self, record: dict[str, Any], secrets: set[str]) -> None:
        # No await separates reading the current record from replacing its file:
        # sibling notifications on this process's loop cannot overwrite each other.
        content = json.dumps(_redact_value(record, secrets), ensure_ascii=False, indent=2)
        descriptor, temporary = tempfile.mkstemp(prefix=".record-", dir=self.folder)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as file:
                file.write(content)
                file.flush()
                os.fsync(file.fileno())
            os.replace(temporary, self.folder / f"{record['id']}.json")
        finally:
            Path(temporary).unlink(missing_ok=True)
