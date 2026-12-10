"""Job acceptance, task scheduling and serialized user operations."""

import asyncio
import copy
from uuid import uuid4

from gevanni.core import Result, redact_value
from gevanni.helper import build_result_record
from gevanni.server.artifacts import extension
from gevanni.server.capacity import UnitCapacity
from gevanni.server.execution import TaskExecutor, now
from gevanni.server.records import task_operation, task_snapshot
from gevanni.server.store import JobStore


class JobServiceError(Exception):
    """A missing record or a conflicting job operation, independent of HTTP."""

    def __init__(self, kind, message):
        super().__init__(message)
        self.kind = kind


class JobService:
    def __init__(
        self, root, sessions, *, record_store: JobStore, max_concurrency=8, input_store=None
    ):
        self.root, self.sessions, self.input_store = root, sessions, input_store
        self.store = record_store
        self.tasks, self.stops, self.operations, self.units = {}, {}, {}, {}
        self.cancellations = {}
        self.capacity = UnitCapacity(max_concurrency)
        self.executor = TaskExecutor(root, sessions, self.store, input_store, self.capacity)

    @property
    def secrets(self):
        return set().union(*(s.secrets for s in self.sessions.values()))

    def record(self, identifier):
        try:
            return self.store.records[identifier]
        except KeyError:
            raise JobServiceError("not_found", "Job not found") from None

    def running(self, identifier):
        return (identifier in self.tasks and not self.tasks[identifier].done()) or (
            identifier in self.cancellations and not self.cancellations[identifier].done()
        )

    def lock(self, identifier):
        return self.operations.setdefault(identifier, asyncio.Lock())

    def schedule(self, record, *, retrieve_only=False, retry_failed=False):
        identifier = record["id"]
        stop = self.stops.setdefault(identifier, asyncio.Event())
        if record["cancel_requested"] and not retrieve_only:
            stop.set()
        else:
            stop.clear()
        self.tasks[identifier] = asyncio.create_task(
            self.run(record, stop, retrieve_only=retrieve_only, retry_failed=retry_failed)
        )

    def submit(self, provider, job):
        plan = self.sessions[provider.name].expand(job)
        identifier = uuid4().hex
        record = {
            "id": identifier,
            "accepted_at": now(),
            "provider": provider.name,
            "job": job.model_dump(mode="json", exclude_unset=True),
            "cancel_requested": False,
            "tasks": [],
        }
        for unit in plan.units:
            record["tasks"].append(
                {
                    "number": unit.number,
                    "label": unit.label,
                    "parameters": unit.job.parameters,
                    "input_files": build_result_record(
                        unit.job,
                        Result(None, "in_progress"),
                        provider=provider.name,
                        secrets=self.secrets,
                        store=self.input_store,
                    )["input_files"],
                    "status": "waiting",
                    "attempts": [],
                    "provider_result": None,
                    "artifacts": [],
                    "error": None,
                    "cancellation": None,
                    "helper_warnings": [],
                }
            )
        record = self.store.change(
            identifier, operation="create", value=record, secrets=self.secrets
        )
        self.units[identifier] = {u.number: u for u in plan.units}
        self.schedule(record)
        return {"id": identifier, "status_url": f"/api/jobs/{identifier}"}

    async def run(self, record, stop, *, retrieve_only=False, retry_failed=False):
        units = self.units.get(record["id"], {})
        outcomes = await asyncio.gather(
            *(
                self.executor.run(
                    record,
                    task,
                    stop,
                    unit=units.get(task["number"]),
                    retrieve_only=retrieve_only,
                    retry_failed=retry_failed,
                )
                for task in record["tasks"]
                if task_operation(task, recover=not retrieve_only and not retry_failed) != "skip"
            ),
            return_exceptions=True,
        )

        for outcome in outcomes:
            if isinstance(outcome, BaseException):
                raise outcome

    def start(self):
        for record in self.store.records.values():
            if any(task_operation(t, recover=True) != "skip" for t in record["tasks"]):
                self.schedule(record)

    def snapshot(self, identifier):
        record = copy.deepcopy(self.record(identifier))
        statuses = [t["status"] for t in record["tasks"]]
        if self.running(identifier):
            status = "running"
        elif any(s in {"running", "in_progress", "waiting"} for s in statuses):
            status = "interrupted"
        elif all(s == "completed" for s in statuses):
            status = "completed"
        elif any(
            s in {"failed", "rejected", "incomplete", "storage_failed", "record_failed"}
            for s in statuses
        ):
            status = "partial_failure" if "completed" in statuses else "failed"
        elif all(s in {"not_submitted", "cancelled"} for s in statuses):
            status = "cancelled" if "cancelled" in statuses else "not_submitted"
        else:
            status = "interrupted"
        record["tasks"] = [task_snapshot(task) for task in record["tasks"]]
        for task in record["tasks"]:
            for artifact in task["artifacts"]:
                if "digest" in artifact:
                    artifact["url"] = f"/api/jobs/{identifier}/tasks/{task[('number')]}/artifacts/{
                        artifact[('number')]
                    }"
                    artifact["filename"] = (
                        f"{identifier}-{task['number']}-{artifact['number']}{extension(artifact)}"
                    )
        return redact_value(
            {**record, "status": status, "status_url": f"/api/jobs/{identifier}"}, self.secrets
        )

    def history(self, *, provider=None, model=None):
        return [
            self.snapshot(identifier)
            for identifier in self.store.identifiers()
            if (provider is None or self.record(identifier)["provider"] == provider)
            and (model is None or self.record(identifier)["job"]["app_id"] == model)
        ]

    async def retry(self, identifier):
        async with self.lock(identifier):
            record = self.record(identifier)
            if identifier in self.cancellations and not self.cancellations[identifier].done():
                raise JobServiceError("conflict", "Cancellation is still being processed")
            running = self.running(identifier)
            operations = []
            for task in record["tasks"]:
                operation = (
                    "running"
                    if running and task["status"] != "completed"
                    else task_operation(task, retry_failed=True)
                )
                operations.append(
                    {
                        "number": task["number"],
                        "next_operation": operation,
                        "attempt": len(task["attempts"]) + (operation == "send"),
                    }
                )
            if not running:
                self.store.change(
                    identifier, operation="cancel_request", value=False, secrets=self.secrets
                )
                self.schedule(record, retry_failed=True)
            return {"id": identifier, "status_url": f"/api/jobs/{identifier}", "tasks": operations}

    async def fetch(self, identifier):
        async with self.lock(identifier):
            record = self.record(identifier)
            if self.running(identifier):
                raise JobServiceError(
                    "conflict", "Job is running; retrieve its status while generation continues"
                )
            self.schedule(record, retrieve_only=True)
        await asyncio.shield(self.tasks[identifier])
        return self.snapshot(identifier)

    async def cancel(self, identifier):
        async with self.lock(identifier):
            record = self.record(identifier)
            self.store.change(
                identifier, operation="cancel_request", value=True, secrets=self.secrets
            )
            stop = self.stops.setdefault(identifier, asyncio.Event())
            stop.set()
            pending = self.cancellations.get(identifier)
            if pending is None or pending.done():
                pending = self.cancellations[identifier] = asyncio.create_task(
                    self.cancel_tasks(record)
                )
        await self.capacity.wake()
        await asyncio.shield(pending)
        return self.snapshot(identifier)

    async def cancel_tasks(self, record):
        for task in record["tasks"]:
            await self.executor.cancel_task(record, task)

    async def delete(self, identifier):
        async with self.lock(identifier):
            self.record(identifier)
            if self.running(identifier):
                raise JobServiceError("conflict", "Job is running; its record cannot be deleted")
            self.store.delete(identifier)
            self.units.pop(identifier, None)
            self.tasks.pop(identifier, None)
            self.stops.pop(identifier, None)
            self.cancellations.pop(identifier, None)

    def artifact(self, identifier, task_number, number):
        record = self.record(identifier)
        for task in record["tasks"]:
            if task["number"] == task_number:
                for artifact in task["artifacts"]:
                    if artifact["number"] == number and "digest" in artifact:
                        return artifact
        raise JobServiceError("not_found", "Artifact not found")

    async def close(self):
        for task in self.tasks.values():
            if not task.done():
                task.cancel()
        await asyncio.gather(*self.tasks.values(), return_exceptions=True)
        await asyncio.gather(
            *(asyncio.shield(task) for task in self.cancellations.values()), return_exceptions=True
        )
