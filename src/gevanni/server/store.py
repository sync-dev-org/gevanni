"""Atomic, secret-safe submission history in one SQLite database."""

import json
import logging
import sqlite3
import warnings
from contextlib import closing
from pathlib import Path
from typing import Any

from gevanni.core.auth import redact
from gevanni.core.results import redact_value
from gevanni.server.validation import resolve_path


class JobStore:
    def __init__(self, root: Path, *, secrets: set[str]) -> None:
        self.path = resolve_path(root, ".gevanni/jobs.sqlite3")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as connection:
            if connection.execute("PRAGMA user_version").fetchone()[0] == 0:
                connection.execute("BEGIN")
                connection.execute(
                    "CREATE TABLE jobs "
                    "(id TEXT PRIMARY KEY, accepted_at TEXT, record TEXT NOT NULL)"
                )
                connection.execute("CREATE INDEX jobs_accepted_at ON jobs (accepted_at DESC, id)")
                folder = resolve_path(root, ".gevanni/jobs")
                for path in sorted(folder.glob("*.json")):
                    try:
                        record = json.loads(path.read_text(encoding="utf-8"))
                    except (OSError, UnicodeError, json.JSONDecodeError):
                        message = f"Could not read job record: {redact(str(path), secrets)}"
                        logging.getLogger(__name__).warning(message)
                        warnings.warn(message, RuntimeWarning, stacklevel=2)
                        continue
                    record.setdefault("accepted_at", None)
                    self._write(connection, record, secrets)
                # Import and its completion marker commit together. Retained JSON
                # files cannot resurrect deleted records after an interrupted import.
                connection.execute("PRAGMA user_version = 1")
                connection.commit()
            self.records = {
                record["id"]: record
                for (content,) in connection.execute("SELECT record FROM jobs")
                for record in (json.loads(content),)
            }

    @staticmethod
    def _write(connection, record: dict[str, Any], secrets: set[str]) -> None:
        content = json.dumps(redact_value(record, secrets), ensure_ascii=False)
        connection.execute(
            "INSERT INTO jobs (id, accepted_at, record) VALUES (?, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET "
            "accepted_at = excluded.accepted_at, record = excluded.record",
            (record["id"], record.get("accepted_at"), content),
        )

    def write(self, record: dict[str, Any], secrets: set[str]) -> None:
        # No await separates reading the current record from committing it:
        # sibling notifications on this process's loop cannot overwrite each other.
        with closing(sqlite3.connect(self.path)) as connection:
            self._write(connection, record, secrets)
            connection.commit()

    def identifiers(self) -> list[str]:
        with closing(sqlite3.connect(self.path)) as connection:
            # SQLite sorts NULL after known dates in descending order.
            return [
                identifier
                for (identifier,) in connection.execute(
                    "SELECT id FROM jobs ORDER BY accepted_at DESC, id"
                )
            ]

    def delete(self, identifier: str) -> None:
        with closing(sqlite3.connect(self.path)) as connection:
            connection.execute("DELETE FROM jobs WHERE id = ?", (identifier,))
            connection.commit()
        del self.records[identifier]
