"""Atomic job, task and artifact records in one SQLite database."""

import copy
import json
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from gevanni.core import redact_value
from gevanni.server.failures import RecordWriteError
from gevanni.server.paths import resolve_path
from gevanni.server.records import apply_task_change, task_snapshot

SCHEMA_VERSION = 2


class JobStore:
    def __init__(self, root: Path, *, secrets=()):
        self.path = resolve_path(root, ".gevanni/jobs.sqlite3")
        if self.path.exists():
            # Inspect the fixed SQLite header before opening a connection. A read-only
            # SQLite connection cannot roll back a hot journal after a process exit.
            # Only our schema is opened for writing/recovery; legacy bytes stay intact.
            with self.path.open("rb") as source:
                header = source.read(100)
            version = (
                int.from_bytes(header[60:64], "big")
                if header[:16] == b"SQLite format 3\x00" and len(header) == 100
                else None
            )
            if version != SCHEMA_VERSION:
                raise ValueError(
                    "This root contains an unsupported job record format; specify"
                    " a new root. Old data was not changed."
                )
        elif resolve_path(root, ".gevanni/jobs").exists():
            raise ValueError(
                "This root contains legacy JSON job records; specify a new "
                "root. Old data was not changed."
            )
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as db:
            db.executescript(
                "\n"
                "                CREATE TABLE IF NOT EXISTS jobs (\n"
                "                    id TEXT PRIMARY KEY, accepted_at TEXT NO"
                "T NULL, record TEXT NOT NULL);\n"
                "                CREATE TABLE IF NOT EXISTS tasks (\n"
                "                    job_id TEXT NOT NULL REFERENCES jobs(id)"
                " ON DELETE CASCADE,\n"
                "                    number INTEGER NOT NULL, record TEXT NOT"
                " NULL,\n"
                "                    PRIMARY KEY(job_id, number));\n"
                "                CREATE TABLE IF NOT EXISTS artifacts (\n"
                "                    job_id TEXT NOT NULL, task_number INTEGE"
                "R NOT NULL, number INTEGER NOT NULL,\n"
                "                    record TEXT NOT NULL, PRIMARY KEY(job_id"
                ", task_number, number),\n"
                "                    FOREIGN KEY(job_id, task_number) REFEREN"
                "CES tasks(job_id, number) ON DELETE CASCADE);\n"
                "                CREATE INDEX IF NOT EXISTS jobs_accepted_at "
                "ON jobs(accepted_at DESC, id);\n"
                "                CREATE TABLE IF NOT EXISTS settings (\n"
                "                    key TEXT PRIMARY KEY, value TEXT NOT NULL);\n"
                "                PRAGMA user_version = 2;\n"
                "            "
            )
            self.records = {}
            for identifier, content in db.execute("SELECT id, record FROM jobs"):
                record = json.loads(content)
                record["tasks"] = []
                for number, task_json in db.execute(
                    "SELECT number, record FROM tasks WHERE job_id=? ORDER BY number", (identifier,)
                ):
                    task = json.loads(task_json)
                    task["artifacts"] = [
                        json.loads(a)
                        for (a,) in db.execute(
                            (
                                "SELECT record FROM artifacts WHERE job_id=? AND task_number="
                                "? ORDER BY number"
                            ),
                            (identifier, number),
                        )
                    ]
                    record["tasks"].append(task)
                self.records[identifier] = record

    @contextmanager
    def connection(self):
        with closing(sqlite3.connect(self.path, timeout=30)) as db:
            db.execute("PRAGMA journal_mode = WAL")
            db.execute("PRAGMA foreign_keys = ON")
            with db:
                yield db

    @staticmethod
    def _read_settings(db):
        values = dict(db.execute("SELECT key, value FROM settings"))
        return {"language": values.get("language"), "store_dir": values.get("store_dir")}

    def read_settings(self):
        with self.connection() as db:
            return self._read_settings(db)

    def save_settings(self, values):
        """Commit just the supplied settings together without changing any job records."""
        with self.connection() as db:
            for key, value in values.items():
                if value is None:
                    db.execute("DELETE FROM settings WHERE key=?", (key,))
                else:
                    db.execute(
                        "INSERT INTO settings(key, value) VALUES(?, ?) "
                        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                        (key, value),
                    )
            return self._read_settings(db)

    def write(self, record, secrets=()):
        with self.connection() as db:
            self.write_record(db, redact_value(record, secrets))

    @staticmethod
    def write_record(db, record):
        job = {k: v for k, v in record.items() if k != "tasks"}
        db.execute(
            "INSERT INTO jobs VALUES(?, ?, ?) ON CONFLICT(id) DO UPDATE SET record=excluded.record",
            (record["id"], record["accepted_at"], json.dumps(job, ensure_ascii=False)),
        )
        for task in record["tasks"]:
            value = {k: v for k, v in task.items() if k != "artifacts"}
            db.execute(
                (
                    "INSERT INTO tasks VALUES(?, ?, ?) ON CONFLICT(job_id, number"
                    ") DO UPDATE SET record=excluded.record"
                ),
                (record["id"], task["number"], json.dumps(value, ensure_ascii=False)),
            )
            db.execute(
                "DELETE FROM artifacts WHERE job_id=? AND task_number=?",
                (record["id"], task["number"]),
            )
            for artifact in task["artifacts"]:
                db.execute(
                    "INSERT INTO artifacts VALUES(?, ?, ?, ?)",
                    (record["id"], task["number"], artifact["number"], json.dumps(artifact)),
                )

    def change(
        self,
        identifier,
        number=None,
        operation=None,
        value=None,
        *,
        attempt=None,
        secrets=(),
        sent_at=None,
    ):
        """Decide, commit and publish without an await or a stale caller snapshot."""
        if operation == "create":
            candidate = copy.deepcopy(value)
            for task in candidate["tasks"]:
                task.pop("completed_at", None)
            allowed = True
            current = None
        else:
            current = self.records[identifier]
            candidate = copy.deepcopy(current)
            allowed = apply_task_change(
                candidate, number, operation, value, attempt=attempt, sent_at=sent_at
            )
        try:
            candidate = json.loads(json.dumps(redact_value(candidate, secrets), ensure_ascii=False))
        except Exception as error:
            raise RecordWriteError(type(error).__name__) from error
        if current is None or candidate != current:
            try:
                self.write(candidate, secrets)
            except Exception as error:
                raise RecordWriteError(type(error).__name__) from error
            if current is None:
                self.records[identifier] = candidate
                current = candidate
            else:
                for existing, updated in zip(current["tasks"], candidate["tasks"], strict=True):
                    existing.clear()
                    existing.update(updated)
                current.update({key: val for key, val in candidate.items() if key != "tasks"})
        if operation == "begin" and not allowed:
            return None
        return task_snapshot(current["tasks"][number - 1]) if number is not None else current

    def complete_task(self, record, task, artifacts, secrets=(), *, attempt=None, warnings=()):
        """Commit outputs through the same latest-task rules used by provider responses."""
        return self.change(
            record["id"],
            task["number"],
            "stored",
            {"artifacts": artifacts, "warnings": list(warnings)},
            attempt=attempt,
            secrets=secrets,
        )

    def identifiers(self):
        with self.connection() as db:
            return [
                row[0] for row in db.execute("SELECT id FROM jobs ORDER BY accepted_at DESC, id")
            ]

    def delete(self, identifier):
        with self.connection() as db:
            db.execute("DELETE FROM jobs WHERE id=?", (identifier,))
        del self.records[identifier]
