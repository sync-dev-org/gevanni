"""Perform provider/file I/O and hand each outcome to the committed task change entry."""

import copy
from dataclasses import asdict, replace
from datetime import UTC, datetime

from gevanni.core import (
    AcceptedInteractionError,
    InteractionReference,
    redact_value,
    validation_error,
)
from gevanni.server.artifacts import file_work, store_artifacts
from gevanni.server.failures import RecordWriteError, error_payload
from gevanni.server.records import CONFIRMED_FAILURE, task_operation
from gevanni.server.schema import Job
from gevanni.server.units import GenerationUnit, prepare_unit


def now():
    return datetime.now(UTC).isoformat()


def result_payload(result):
    return {
        name: asdict(result)[name]
        for name in (
            "request_id",
            "status",
            "reference",
            "provider_status",
            "metadata",
            "submission",
        )
    }


class TaskExecutor:
    def __init__(self, root, sessions, records, storage, capacity):
        self.root, self.sessions, self.records = root, sessions, records
        self.storage, self.capacity = storage, capacity

    @property
    def secrets(self):
        return set().union(*(session.secrets for session in self.sessions.values()))

    def change(self, record, task, operation, value=None, *, attempt=None, sent_at=None):
        return self.records.change(
            record["id"],
            task["number"],
            operation,
            value,
            attempt=attempt,
            secrets=self.secrets,
            sent_at=sent_at,
        )

    def unit(self, record, task):
        payload = {
            "number": task["number"],
            "label": task["label"],
            "job": {"app_id": record["job"]["app_id"], "parameters": task["parameters"]},
        }
        return GenerationUnit(
            task["number"], Job.from_mapping(payload["job"], base_dir=self.root), task["label"]
        )

    async def cancel_task(self, record, task):
        if task["status"] in {"completed", "cancelled"} or (
            task["provider_result"] and task["provider_result"]["status"] in CONFIRMED_FAILURE
        ):
            return
        trial = len(task["attempts"])
        reference = task["attempts"][-1]["reference"] if trial else None
        if not reference or reference["request_id"] is None:
            self.change(record, task, "unsent", attempt=trial)
            return
        try:
            result = await self.sessions[record["provider"]].cancel(
                InteractionReference(**reference)
            )
            reply = {"result": result_payload(result), "error": None}
        except Exception as error:
            reply = {"result": None, "error": error_payload(error)}
        self.change(record, task, "cancellation", reply, attempt=trial)

    async def send(self, record, task, unit, stop):
        begun = self.change(
            record,
            task,
            "begin",
            {"started_at": now(), "submitted_at": None, "reference": None, "cancellation": None},
            attempt=len(task["attempts"]),
        )
        if begun is None:
            return None
        trial = len(begun["attempts"])

        async def observe(event):
            if event.kind not in {"accepted", "submitted"}:
                return
            self.change(
                record,
                task,
                "notice",
                {
                    "kind": event.kind,
                    "result": result_payload(event.result),
                    "submitted_at": now() if event.kind == "submitted" else None,
                },
                attempt=trial,
            )
            if event.kind == "accepted" and record["cancel_requested"]:
                await self.cancel_task(record, task)

        session = self.sessions[record["provider"]]
        return await session.run_unit(unit, on_event=observe)

    def for_sending(self, record, task, unit):
        session = self.sessions[record["provider"]]
        session.register_secrets(unit.secrets)
        try:
            return prepare_unit(
                unit, session.provider_type, store=self.storage, original_job=record["job"]
            )
        except ValueError as error:
            raise validation_error(error, self.secrets) from None

    def record_failure(self, record, task, trial, error, result, sent_at=None):
        self.change(
            record,
            task,
            "failure",
            {
                "status": "record_failed",
                "result": result_payload(result) if result is not None else None,
                "error": {
                    "type": "record_error",
                    "message": f"Could not persist task record ({error})",
                },
            },
            attempt=trial,
            sent_at=sent_at,
        )

    async def run(self, record, task, stop, *, unit=None, retrieve_only=False, retry_failed=False):
        if task["status"] == "completed":
            return
        session = self.sessions[record["provider"]]
        result = None
        sent_at = None
        trial = len(task["attempts"])
        try:
            async with self.capacity.acquire(
                record["id"], record["job"].get("max_concurrency", 8), stop
            ) as acquired:
                if not acquired:
                    await self.cancel_task(record, task)
                    return
                current = task["attempts"][-1] if task["attempts"] else None
                ref = current["reference"] if current else None
                reference = (
                    InteractionReference(**ref)
                    if task_operation(task, retry_failed=retry_failed) == "fetch"
                    else None
                )
                unit = unit or self.unit(record, task)
                if reference:
                    submitted = bool(current["submitted_at"])
                    result = await session.fetch(
                        reference, wait=not retrieve_only and submitted, stop=stop
                    )
                    if not submitted and not retrieve_only:
                        if (
                            result.status == "requires_continuation"
                            or result.status == "in_progress"
                            and result.submission in {"incomplete", "canceling"}
                        ):
                            if result.submission != "canceling":
                                try:
                                    cancelled = await session.cancel(reference)
                                    reply = {"result": result_payload(cancelled), "error": None}
                                except Exception as error:
                                    reply = {"result": None, "error": error_payload(error)}
                                self.change(
                                    record, task, "replacement_cancellation", reply, attempt=trial
                                )
                            unit = self.for_sending(record, task, unit)
                            result = await self.send(record, task, unit, stop)
                            sent_at = now() if result is not None else None
                            trial = len(task["attempts"])
                        elif result.status == "in_progress" and result.submission == "complete":
                            result = await session.fetch(reference, wait=True, stop=stop)
                        elif result.status == "in_progress":
                            unit = self.for_sending(record, task, unit)
                            result = await self.send(record, task, unit, stop)
                            sent_at = now() if result is not None else None
                            trial = len(task["attempts"])
                elif retrieve_only:
                    return
                else:
                    unit = self.for_sending(record, task, unit)
                    result = await self.send(record, task, unit, stop)
                    sent_at = now() if result is not None else None
                    trial = len(task["attempts"])
                if result is None:
                    return
                adopted = self.change(
                    record, task, "result", result_payload(result), attempt=trial, sent_at=sent_at
                )
                if result.status != "completed" or adopted["status"] == "completed":
                    return
                frozen_result = replace(
                    result, metadata=copy.deepcopy(adopted["provider_result"]["metadata"])
                )
                frozen_record = {"provider": record["provider"]}
                try:
                    artifacts, warnings = await file_work(
                        store_artifacts,
                        self.storage,
                        frozen_record,
                        adopted,
                        unit.job,
                        frozen_result,
                        secrets=self.secrets,
                    )
                except Exception as error:
                    self.change(
                        record,
                        task,
                        "failure",
                        {
                            "status": "storage_failed",
                            "error": {
                                "type": "storage_error",
                                "message": f"Could not store task artifacts "
                                f"({type(error).__name__})",
                            },
                        },
                        attempt=trial,
                    )
                    return
                try:
                    self.records.complete_task(
                        record, task, artifacts, self.secrets, attempt=trial, warnings=warnings
                    )
                except Exception as error:
                    raise RecordWriteError(type(error).__name__) from error
        except RecordWriteError as error:
            trial = len(task["attempts"])
            self.record_failure(record, task, trial, error, result, sent_at)
        except Exception as error:
            trial = len(task["attempts"])
            if isinstance(error, AcceptedInteractionError):
                result = error.result
            try:
                self.change(
                    record,
                    task,
                    "failure",
                    {
                        "status": "failed",
                        "result": result_payload(result) if result is not None else None,
                        "error": redact_value(error_payload(error), self.secrets),
                    },
                    attempt=trial,
                    sent_at=sent_at,
                )
            except RecordWriteError as write_error:
                self.record_failure(record, task, trial, write_error, result, sent_at)
