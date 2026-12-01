"""REST submissions, observed generation outcomes and explicit restart recovery."""

import asyncio
import hashlib
import json
from contextlib import suppress
from dataclasses import asdict, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi import HTTPException

from gevanni.core import InteractionReference
from gevanni.core.errors import (
    AcceptedInteractionError,
    APIError,
    JobValidationError,
    OperationNotSupportedError,
    TransportError,
    validation_error,
)
from gevanni.core.providers.base import Provider
from gevanni.helper import write_result_helpers
from gevanni.server import GenerationPlan, GenerationUnit, Session
from gevanni.server.capacity import UnitCapacity
from gevanni.server.results import GenerationEvent, Result
from gevanni.server.schema import Job, Output, OutputJob, StoredJob
from gevanni.server.store import JobStore
from gevanni.server.validation import resolve_path

_PROVIDER_TERMINAL = {"completed", "failed", "rejected", "cancelled", "incomplete"}


async def _to_thread(function, *args, **kwargs):
    """Drain file work on cancellation before its unit relinquishes capacity and storage."""
    task = asyncio.create_task(asyncio.to_thread(function, *args, **kwargs))
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        with suppress(Exception):
            await task
        raise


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
    def __init__(
        self,
        root: Path,
        sessions: dict[str, Session],
        *,
        max_concurrency: int = 8,
        input_store=None,
    ) -> None:
        self.root = root
        self.input_store = input_store
        self.sessions = sessions
        self.store = JobStore(root, secrets=self.secrets)
        self.tasks: dict[str, asyncio.Task] = {}
        self.stops: dict[str, asyncio.Event] = {}
        self.operations: dict[str, asyncio.Lock] = {}
        self.capacity = UnitCapacity(max_concurrency)
        self.fetching: set[str] = set()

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
        plan = self.sessions[provider.name].expand(job)
        generations = [
            self._generation(unit.iteration, unit.cell, unit.job, coords=unit.coords)
            for unit in plan.units
        ]
        for generation, unit in zip(generations, plan.units, strict=True):
            generation["unit"] = json.loads(unit.to_json(secrets=self.secrets))
        identifier = uuid4().hex
        record = {
            "id": identifier,
            "accepted_at": datetime.now(UTC).isoformat(),
            "provider": provider.name,
            "job": self._job_payload(job),
            "error": None,
            "cancel_requested": False,
            "generations": generations,
        }
        self._write(record)
        self.store.records[identifier] = record
        self.stops[identifier] = asyncio.Event()
        self.tasks[identifier] = asyncio.create_task(self._run(record, plan))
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
            "attempts": [],
        }

    def _record(self, identifier: str) -> dict[str, Any]:
        if identifier not in self.store.records:
            raise HTTPException(404, "Job not found")
        return self.store.records[identifier]

    def _running(self, identifier: str) -> bool:
        task = self.tasks.get(identifier)
        return identifier in self.fetching or (task is not None and not task.done())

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

    def start(self) -> None:
        """Register recovery before serving reads, cancellation or deletion."""
        for record in self.store.records.values():
            if record["id"] in self.tasks:
                continue
            if any(not g["finished"] and not g["skipped"] for g in record["generations"]):
                stop = self.stops.setdefault(record["id"], asyncio.Event())
                if record["cancel_requested"]:
                    stop.set()
                self.tasks[record["id"]] = asyncio.create_task(self._recover(record))

    def _stored_unit(self, generation, *, for_sending):
        payload = generation["unit"]
        if for_sending:
            try:
                return GenerationUnit.from_json(json.dumps(payload), base_dir=self.root)
            except JobValidationError:
                if "[REDACTED]" in json.dumps(payload):
                    raise validation_error(
                        ValueError(
                            "Cannot recover generation: job credentials are unavailable "
                            "after service restart"
                        )
                    ) from None
                raise
        # Retrieval and cancellation must not require the original inputs or credentials.
        return GenerationUnit(
            job=OutputJob.from_mapping(payload["job"], base_dir=self.root),
            output=Output.from_mapping(payload["output"], base_dir=self.root),
            iteration=payload["iteration"],
            cell=payload["cell"],
            coords=payload["coords"],
            take=payload["take"],
            skipped=payload["skipped"],
        )

    async def _recover(self, record):
        units = []
        try:
            for generation in record["generations"]:
                if generation["finished"] or generation["skipped"]:
                    continue
                attempt = generation["attempts"][-1] if generation["attempts"] else None
                try:
                    unit = self._stored_unit(
                        generation,
                        for_sending=(
                            not record["cancel_requested"]
                            and not (attempt and attempt["reference"])
                        ),
                    )
                    if record["cancel_requested"]:
                        await self._stop_generation(record, generation, unit)
                    else:
                        units.append(unit)
                except Exception as error:
                    await self._finish_generation(record, generation, None, None, error)
            if units:
                session = self.sessions[record["provider"]]
                plan = GenerationPlan._from_units(
                    session._provider_type, units, store=self.input_store
                )
                await self._run(
                    record,
                    plan,
                    recovering=True,
                )
        except Exception as error:
            record["error"] = error_payload(error)
            self._write(record)

    async def _run(self, record, plan, *, recovering=False) -> None:
        session = self.sessions[record["provider"]]
        stop = self.stops[record["id"]]

        async def execute(unit):
            generation = next(
                g
                for g in record["generations"]
                if (g["iteration"], g["cell"]) == (unit.iteration, unit.cell)
            )
            if generation["finished"] or generation["skipped"]:
                return
            if unit.skipped:
                generation.update(skipped=True, finished=True, take=unit.take)
                self._write(record)
                return

            async def observe(event: GenerationEvent):
                if event.kind not in {"accepted", "submitted"}:
                    return
                attempt = generation["attempts"][-1]
                if event.result.reference.request_id is not None:
                    attempt["reference"] = asdict(event.result.reference)
                if event.kind == "submitted":
                    attempt["submitted_at"] = datetime.now(UTC).isoformat()
                _apply_result(
                    generation, self._result_payload(event.result), from_notification=True
                )
                self._write(record)
                if stop.is_set() and event.kind == "accepted":
                    async with self._lock(record):
                        await self._cancel_generation(record, generation)

            async with self.capacity.acquire(
                record["id"], record["job"].get("max_concurrency", 8), stop
            ):
                try:
                    attempt = generation["attempts"][-1] if generation["attempts"] else None
                    if stop.is_set():
                        await self._stop_generation(record, generation, unit)
                        return
                    if recovering and attempt and attempt["reference"]:
                        reference = InteractionReference(**attempt["reference"])
                        if attempt["submitted_at"]:
                            result = await session.fetch_unit(unit, reference, stop=stop)
                        else:
                            result = await session.fetch_unit(
                                unit, reference, wait=False, stop=stop
                            )
                            if stop.is_set():
                                await self._stop_generation(record, generation, unit)
                                return
                            if result.status == "requires_continuation" or (
                                result.status == "in_progress"
                                and result.submission in {"incomplete", "canceling"}
                            ):
                                if result.submission == "canceling":
                                    attempt["cancellation"] = {
                                        "result": self._result_payload(result),
                                        "error": None,
                                    }
                                    self._write(record)
                                else:
                                    await self._cancel_attempt(record, attempt, reference)
                                if stop.is_set():
                                    await self._stop_generation(record, generation, unit)
                                    return
                                unit = self._stored_unit(generation, for_sending=True)
                                result = await self._send(record, generation, unit, observe, stop)
                            elif result.status == "in_progress":
                                result = await session.fetch_unit(unit, reference, stop=stop)
                    else:
                        result = await self._send(record, generation, unit, observe, stop)
                    previous = generation["result"]
                    if previous is not None:
                        result = replace(
                            result, metadata={**previous["metadata"], **result.metadata}
                        )
                    await self._finish_generation(record, generation, unit.job, result)
                except Exception as error:
                    await self._finish_generation(
                        record,
                        generation,
                        unit.job,
                        error.result if isinstance(error, AcceptedInteractionError) else None,
                        error,
                    )

        try:
            async with plan as units:
                if units and units[0].cell is None:
                    units = plan._reserve_plain()
                # Layout, fixed seeds and skipped siblings commit before any send starts.
                for unit in units:
                    generation = next(
                        g
                        for g in record["generations"]
                        if (g["iteration"], g["cell"]) == (unit.iteration, unit.cell)
                    )
                    if not recovering or generation["unit"]["take"] is None:
                        generation["unit"] = json.loads(unit.to_json(secrets=self.secrets))
                    generation["job"] = self._job_payload(unit.job)
                self._write(record)
                outcomes = await asyncio.gather(
                    *(execute(unit) for unit in units), return_exceptions=True
                )
                for outcome in outcomes:
                    if isinstance(outcome, BaseException):
                        raise outcome
        except Exception as error:
            record["error"] = error_payload(error)
        finally:
            self._write(record)

    async def _send(self, record, generation, unit, observe, stop):
        generation.update(result=None, error=None, cancellation=None)
        generation["attempts"].append(
            {
                "started_at": datetime.now(UTC).isoformat(),
                "submitted_at": None,
                "reference": None,
                "cancellation": None,
            }
        )
        self._write(record)
        return await self.sessions[record["provider"]].run_unit(unit, on_event=observe, stop=stop)

    async def _cancel_attempt(self, record, attempt, reference):
        try:
            result = await self.sessions[record["provider"]].cancel(reference)
            attempt["cancellation"] = {"result": self._result_payload(result), "error": None}
        except Exception as error:
            attempt["cancellation"] = {"result": None, "error": error_payload(error)}
        self._write(record)

    async def _stop_generation(self, record, generation, unit):
        if generation["result"] and generation["result"]["request_id"] is not None:
            if generation["cancellation"] is None:
                async with self._lock(record):
                    await self._cancel_generation(record, generation)
        else:
            await self._finish_generation(
                record,
                generation,
                unit.job,
                Result(None, "not_submitted", iteration=unit.iteration, cell=unit.cell),
            )

    async def _finish_generation(self, record, generation, job, result, error=None):
        if result is not None:
            # Keep unconfirmed file paths out of the observable/persisted record
            # until helpers and integrity calculation have both completed.
            await self._helpers(record, generation, job, result)
            payload = self._result_payload(result)
            artifacts, failures = await _to_thread(self._integrity, payload["artifacts"])
            payload["artifacts"] = artifacts
            generation["artifact_errors"] = failures
            _apply_result(generation, payload, from_notification=True)
        generation["error"] = error_payload(error) if error is not None else None
        generation["finished"] = (
            error is not None or result is None or result.status != "in_progress"
        )
        self._write(record)

    def _integrity(self, artifacts):
        confirmed, failures = [], []
        for artifact in artifacts:
            try:
                path = resolve_path(self.root, artifact["path"])
                digest = hashlib.sha256()
                size = 0
                with path.open("rb") as file:
                    while chunk := file.read(1024 * 1024):
                        digest.update(chunk)
                        size += len(chunk)
                confirmed.append({**artifact, "sha256": digest.hexdigest(), "size_bytes": size})
            except Exception as error:
                failures.append(
                    {
                        "path": artifact["path"],
                        "message": f"Could not confirm artifact integrity ({type(error).__name__})",
                    }
                )
        return confirmed, failures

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
            report = await _to_thread(
                write_result_helpers,
                job,
                result,
                provider=record["provider"],
                output=job,
                folder=paths[0].parent,
                secrets=self.secrets,
                store=self.input_store,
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

    def _lock(self, record) -> asyncio.Lock:
        return self.operations.setdefault(record["id"], asyncio.Lock())

    async def cancel(self, identifier: str) -> dict[str, Any]:
        record = self._record(identifier)
        previous_intent = record["cancel_requested"]
        record["cancel_requested"] = True
        try:
            self._write(record)
        except Exception:
            record["cancel_requested"] = previous_intent
            raise
        if identifier in self.stops:
            self.stops[identifier].set()
            await self.capacity.wake()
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

    async def fetch(self, identifier: str) -> dict[str, Any]:
        record = self._record(identifier)
        if self._running(identifier):
            raise HTTPException(
                409, "Job is running; retrieve its status while generation continues"
            )
        self.fetching.add(identifier)
        # Reuse the submission's stop event for this explicit retrieval. A new
        # fetch may follow an earlier cancellation, including after a restart.
        stop = self.stops.setdefault(identifier, asyncio.Event())
        stop.clear()
        try:
            async with self._lock(record):
                record = self._record(identifier)
                for generation in record["generations"]:
                    previous = generation["result"]
                    if previous is None or _generation_complete(generation):
                        continue
                    async with self.capacity.acquire(
                        identifier, record["job"].get("max_concurrency", 8), stop
                    ) as acquired:
                        if not acquired:
                            break
                        job = None
                        try:
                            job = OutputJob.from_mapping(generation["job"], base_dir=self.root)
                            resolve_path(self.root, job.output_dir)
                            reference = InteractionReference(**previous["reference"])
                            unit = self._stored_unit(generation, for_sending=False)
                            result = await self.sessions[record["provider"]].fetch_unit(
                                unit, reference, wait=False, stop=stop
                            )
                            result = replace(
                                result, metadata={**previous["metadata"], **result.metadata}
                            )
                            await self._finish_generation(record, generation, job, result)
                        except Exception as error:
                            await self._finish_generation(
                                record,
                                generation,
                                job,
                                error.result
                                if isinstance(error, AcceptedInteractionError)
                                else None,
                                error,
                            )
        finally:
            self.fetching.discard(identifier)
        return self.snapshot(identifier)

    async def close(self) -> None:
        for task in self.tasks.values():
            if not task.done():
                task.cancel()
        await asyncio.gather(*self.tasks.values(), return_exceptions=True)
