"""REST submissions, observed generation outcomes and explicit restart recovery."""

import asyncio
from dataclasses import asdict, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi import HTTPException

from gevanni import Session, write_result_helpers
from gevanni.errors import (
    AcceptedInteractionError,
    APIError,
    GenerationBatchError,
    JobValidationError,
    OperationNotSupportedError,
    TransportError,
)
from gevanni.jobs import Job, OutputJob, StoredJob
from gevanni.matrix import _validated_cells
from gevanni.providers.base import Provider
from gevanni.results import GenerationEvent, InteractionReference, MatrixResult, Result
from gevanni.server.store import JobStore
from gevanni.server.validation import resolve_path

_PROVIDER_TERMINAL = {"completed", "failed", "rejected", "cancelled", "incomplete"}


def error_payload(error: Exception) -> dict[str, Any]:
    """Retain library failure distinctions without serializing requests or raw exceptions."""
    if isinstance(error, AcceptedInteractionError):
        return {
            "type": "accepted_interaction",
            "message": str(error),
            "status": error.status,
            "request_id": error.request_id,
            "cause": error_payload(error.cause),
        }
    if isinstance(error, APIError):
        return {
            "type": "api_error",
            "status_code": error.status_code,
            "code": error.code,
            "message": error.message,
            "request_id": error.request_id,
            "retryable": error.retryable,
            "retry_after": error.retry_after,
        }
    if isinstance(error, JobValidationError):
        return {"type": "job_validation", "issues": [asdict(issue) for issue in error.issues]}
    if isinstance(error, OperationNotSupportedError):
        return {
            "type": "operation_not_supported",
            "operation": error.operation,
            "message": str(error),
        }
    if isinstance(error, TransportError):
        return {"type": "transport_error", "kind": error.kind, "message": str(error)}
    return {"type": "generation_error", "message": str(error)}


def _generation_complete(generation: dict[str, Any]) -> bool:
    """Provider completion also requires stored media or a stored external receipt."""
    if generation["skipped"]:
        return True
    result = generation["result"]
    if result is None:
        return False
    if result["status"] == "completed":
        return bool(result["artifacts"]) or bool(result["receipt"] and result["receipt"]["path"])
    return result["status"] in _PROVIDER_TERMINAL or result["status"] == "not_submitted"


def _apply_result(generation, payload, *, from_notification: bool) -> None:
    """Notifications can replace terminal outcomes; cancellation can only establish them."""
    previous = generation["result"]
    settled = previous is not None and (
        previous["status"] in _PROVIDER_TERMINAL or previous["status"] == "not_submitted"
    )
    incoming_terminal = payload["status"] in _PROVIDER_TERMINAL
    if from_notification:
        if settled and not incoming_terminal:
            generation["result"] = {
                **previous,
                "metadata": {**payload["metadata"], **previous["metadata"]},
            }
            return
    elif previous is None or settled or not incoming_terminal:
        return
    generation["result"] = {
        **payload,
        "metadata": {**(previous["metadata"] if previous else {}), **payload["metadata"]},
    }
    if not from_notification:
        generation["finished"] = generation["finished"] or _generation_complete(generation)


class JobService:
    def __init__(self, root: Path, sessions: dict[str, Session]) -> None:
        self.root = root
        self.sessions = sessions
        self.store = JobStore(root, secrets=self.secrets)
        self.tasks: dict[str, asyncio.Task] = {}
        self.stops: dict[str, asyncio.Event] = {}
        self.operations: dict[str, asyncio.Lock] = {}

    @property
    def secrets(self) -> set[str]:
        return set().union(*(session.secrets for session in self.sessions.values()))

    def _write(self, record: dict[str, Any]) -> None:
        self.store.write(record, self.secrets)

    def _job_payload(self, job: Job) -> dict[str, Any]:
        payload = job.model_dump(mode="json")
        if isinstance(job, OutputJob):
            payload["output_dir"] = job._output_dir_value
        return payload

    def _path(self, path: Path) -> str:
        return resolve_path(self.root, path).relative_to(self.root).as_posix()

    def _result_payload(self, result: Result) -> dict[str, Any]:
        return {
            "request_id": result.request_id,
            "status": result.status,
            "reference": asdict(result.reference),
            "provider_status": result.provider_status,
            "metadata": result.metadata,
            "take": result.take,
            "artifacts": [
                {"path": self._path(artifact.file_path), "mime_type": artifact.mime_type}
                for artifact in result.artifacts
                if artifact.file_path is not None
            ],
            "receipt": {
                "destination": result.receipt.destination,
                "metadata": result.receipt.metadata,
                "path": self._path(result.receipt.file_path) if result.receipt.file_path else None,
            }
            if result.receipt is not None
            else None,
        }

    def submit(self, provider: type[Provider], job: StoredJob) -> dict[str, Any]:
        generations = (
            [
                self._generation(None, cell.cell, cell.job, coords=cell.coords)
                for cell in _validated_cells(provider, job)
            ]
            if job.matrix_axes is not None
            else [
                self._generation(iteration, None, job) for iteration in range(1, job.iterations + 1)
            ]
        )
        identifier = uuid4().hex
        record = {
            "id": identifier,
            "accepted_at": datetime.now(UTC).isoformat(),
            "provider": provider.name,
            "job": self._job_payload(job),
            "error": None,
            "generations": generations,
        }
        self._write(record)
        self.store.records[identifier] = record
        self.stops[identifier] = asyncio.Event()
        self.tasks[identifier] = asyncio.create_task(self._run(record, job))
        return {"id": identifier, "status_url": f"/api/jobs/{identifier}"}

    def _generation(self, iteration, cell, job, *, coords=None) -> dict[str, Any]:
        return {
            "iteration": iteration,
            "cell": cell,
            "coords": coords,
            "job": self._job_payload(job),
            "finished": False,
            "skipped": False,
            "result": None,
            "error": None,
            "helper_warnings": [],
            "cancellation": None,
        }

    def _record(self, identifier: str) -> dict[str, Any]:
        if identifier not in self.store.records:
            raise HTTPException(404, "Job not found")
        return self.store.records[identifier]

    def _running(self, identifier: str) -> bool:
        task = self.tasks.get(identifier)
        return task is not None and not task.done()

    def snapshot(self, identifier: str) -> dict[str, Any]:
        record = self._record(identifier)
        generations = record["generations"]
        successes = sum(
            g["skipped"] or bool(_generation_complete(g) and g["result"]["status"] == "completed")
            for g in generations
        )
        failures = sum(
            bool(g["error"])
            or bool(g["result"] and g["result"]["status"] in {"failed", "rejected", "incomplete"})
            for g in generations
        )
        if self._running(identifier):
            status = "running"
        elif record["error"] or failures:
            status = "partial_failure" if successes else "failed"
        elif successes == len(generations):
            status = "completed"
        elif not all(_generation_complete(g) for g in generations):
            status = "interrupted"
        else:
            statuses = {g["result"]["status"] for g in generations if g["result"]}
            status = (
                next(iter(statuses - {"not_submitted"}), "not_submitted")
                if len(statuses - {"not_submitted"}) <= 1
                else "finished"
            )
        return {**record, "status": status, "status_url": f"/api/jobs/{identifier}"}

    def history(self) -> list[dict[str, Any]]:
        summaries = []
        for identifier in self.store.identifiers():
            snapshot = self.snapshot(identifier)
            summaries.append(
                {
                    "id": identifier,
                    "provider": snapshot["provider"],
                    "model": snapshot["job"]["app_id"],
                    "accepted_at": snapshot["accepted_at"],
                    "status": snapshot["status"],
                    "generations": [
                        {
                            "iteration": generation["iteration"],
                            "cell": generation["cell"],
                            "status": generation["result"]["status"]
                            if generation["result"] is not None
                            else None,
                            "finished": generation["finished"],
                            "skipped": generation["skipped"],
                            "error": generation["error"],
                        }
                        for generation in snapshot["generations"]
                    ],
                }
            )
        return summaries

    async def delete(self, identifier: str) -> None:
        record = self._record(identifier)
        if self._running(identifier):
            raise HTTPException(409, "Job is running; its record cannot be deleted")
        async with self._lock(record):
            self._record(identifier)
            self.store.delete(identifier)
            self.tasks.pop(identifier, None)
            self.stops.pop(identifier, None)

    async def _run(self, record: dict[str, Any], job: StoredJob) -> None:
        session = self.sessions[record["provider"]]

        async def observe(event: GenerationEvent) -> None:
            generation = next(
                g
                for g in record["generations"]
                if (g["iteration"], g["cell"]) == (event.iteration, event.cell)
            )
            generation["job"] = self._job_payload(event.job)
            if event.result is not None:
                _apply_result(
                    generation, self._result_payload(event.result), from_notification=True
                )
            generation["error"] = error_payload(event.error) if event.error is not None else None
            generation["finished"] = event.kind == "finished"
            self._write(record)
            if event.kind == "finished" and event.result is not None:
                await self._helpers(record, generation, event.job, event.result)
            elif event.kind == "accepted" and self.stops[record["id"]].is_set():
                # A submission already in flight may reveal its reference after cancel.
                async with self._lock(record):
                    await self._cancel_generation(record, generation)

        try:
            operation = session.run_matrix if job.matrix_axes is not None else session.run_all
            result = await operation(job, on_event=observe, stop=self.stops[record["id"]])
            if isinstance(result, MatrixResult):
                self._skipped(record, result)
        except GenerationBatchError as error:
            if error.matrix_result is not None:
                self._skipped(record, error.matrix_result)
        except Exception as error:
            record["error"] = error_payload(error)
        finally:
            self._write(record)

    def _skipped(self, record: dict[str, Any], result: MatrixResult) -> None:
        for skipped in result.skipped_cells:
            generation = next(g for g in record["generations"] if g["cell"] == skipped.cell)
            generation.update(skipped=True, finished=True, take=skipped.take)

    async def _helpers(self, record, generation, job, result) -> None:
        """Add saved-result files and embedded metadata, reporting warnings separately."""
        if result.status != "completed":
            return
        paths = [a.file_path for a in result.artifacts if a.file_path is not None]
        if result.receipt is not None and result.receipt.file_path is not None:
            paths.append(result.receipt.file_path)
        if not paths:
            return
        try:
            original = OutputJob.from_mapping(record["job"], base_dir=self.root)
            report = await asyncio.to_thread(
                write_result_helpers,
                job,
                result,
                provider=record["provider"],
                output=job,
                folder=paths[0].parent,
                secrets=self.secrets,
                identity_output=original if generation["cell"] else None,
            )
            generation["helper_warnings"] = [
                {"path": self._path(w.file_path), "message": w.message} for w in report.warnings
            ]
        except Exception as error:
            generation["helper_warnings"] = [
                {
                    "path": self._path(paths[0].parent),
                    "message": f"Could not write result helpers ({type(error).__name__})",
                }
            ]
        self._write(record)

    def _lock(self, record) -> asyncio.Lock:
        return self.operations.setdefault(record["id"], asyncio.Lock())

    async def cancel(self, identifier: str) -> dict[str, Any]:
        record = self._record(identifier)
        if identifier in self.stops:
            self.stops[identifier].set()
        async with self._lock(record):
            record = self._record(identifier)
            for generation in record["generations"]:
                await self._cancel_generation(record, generation)
        return self.snapshot(identifier)

    async def _cancel_generation(self, record, generation) -> None:
        previous = generation["result"]
        if previous is None:
            return
        reference = InteractionReference(**previous["reference"])
        if _generation_complete(generation) and reference.request_id is not None:
            return
        try:
            result = await self.sessions[record["provider"]].cancel(reference)
            payload = self._result_payload(result)
            generation["cancellation"] = {"result": payload, "error": None}
            _apply_result(generation, payload, from_notification=False)
        except Exception as error:
            generation["cancellation"] = {"result": None, "error": error_payload(error)}
        self._write(record)

    def _recovered(self, record, generation, result) -> Result:
        previous = generation["result"]
        result = replace(result, metadata={**previous["metadata"], **result.metadata})
        generation.update(result=self._result_payload(result), error=None)
        generation["finished"] = _generation_complete(generation)
        self._write(record)
        return result

    async def fetch(self, identifier: str) -> dict[str, Any]:
        record = self._record(identifier)
        if self._running(identifier):
            raise HTTPException(
                409, "Job is running; retrieve its status while generation continues"
            )
        async with self._lock(record):
            record = self._record(identifier)
            for generation in record["generations"]:
                previous = generation["result"]
                if previous is None or _generation_complete(generation):
                    continue
                try:
                    job = OutputJob.from_mapping(generation["job"], base_dir=self.root)
                    resolve_path(self.root, job.output_dir)
                    reference = InteractionReference(**previous["reference"])
                    result = await self.sessions[record["provider"]].fetch(reference, output=job)
                    result = self._recovered(record, generation, result)
                    await self._helpers(record, generation, job, result)
                except Exception as error:
                    if isinstance(error, AcceptedInteractionError):
                        self._recovered(record, generation, error.result)
                    generation["error"] = error_payload(error)
                    self._write(record)
        return self.snapshot(identifier)

    async def close(self) -> None:
        for task in self.tasks.values():
            if not task.done():
                task.cancel()
        await asyncio.gather(*self.tasks.values(), return_exceptions=True)
