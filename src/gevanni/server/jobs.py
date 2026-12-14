"""Accept, execute, inspect and cancel jobs and recover provider results."""

import asyncio
from collections.abc import Callable, Mapping
from copy import deepcopy
from dataclasses import dataclass, field
from inspect import isawaitable
from pathlib import Path
from typing import Any
from uuid import uuid4

from gevanni.core import (
    AcceptedInteractionError,
    GenerationEvent,
    InputFile,
    InputResolver,
    InteractionReference,
    OperationNotSupportedError,
    Provider,
    ProviderRegistry,
    Session,
    default_registry,
    redact_value,
    validation_error,
)
from gevanni.server.capacity import UnitCapacity
from gevanni.server.contracts import (
    AttemptEvent,
    AttemptIdentity,
    AttemptObserver,
    CancellationResult,
    JobFailure,
    JobSnapshot,
    ProviderConfigRequest,
    ProviderConfigSource,
    ProviderResult,
    RecoveryOrigin,
    RecoveryResult,
    ResultAcknowledgement,
    ResultSink,
    TaskSnapshot,
    TaskSpec,
)
from gevanni.server.execution import (
    deliver,
    file_work,
    generation_record,
    now,
    recovery_record,
    result_info,
)
from gevanni.server.failures import ProviderConfigurationError, ResultDeliveryError, error_payload
from gevanni.server.schema import Job
from gevanni.server.session import ProviderSettings
from gevanni.server.units import GenerationUnit, public_inputs, public_job
from gevanni.server.validation import prepare


@dataclass
class _Task:
    spec: TaskSpec
    identity: AttemptIdentity
    status: str = "queued"
    events: list[AttemptEvent] = field(default_factory=list)
    result: ProviderResult | None = None
    failure: JobFailure | None = None
    acknowledgement: ResultAcknowledgement | None = None
    cancellation: CancellationResult | None = None
    changed: asyncio.Event = field(default_factory=asyncio.Event)
    worker: asyncio.Task | None = None
    session: Session | None = None
    provider_finished: bool = False
    input_files: tuple[dict[str, Any], ...] = ()

    @property
    def finished(self) -> bool:
        return bool(self.events) and self.events[-1].phase == "finished"

    def snapshot(self) -> TaskSnapshot:
        spec = self.spec
        return deepcopy(
            TaskSnapshot(
                spec.number,
                spec.parameters,
                spec.seed,
                spec.label,
                self.status,
                tuple(self.events),
                self.result,
                self.failure,
                self.acknowledgement,
                self.cancellation,
                self.input_files,
            )
        )


@dataclass
class _Job:
    job_id: str
    provider: type[Provider]
    app_id: str
    limit: int
    principal: str | None
    client_metadata: dict[str, Any] | None
    tasks: tuple[_Task, ...]
    public_job: dict[str, Any]
    accepted_at: str
    stop: asyncio.Event = field(default_factory=asyncio.Event)
    cancellation: asyncio.Task | None = None

    def snapshot(self) -> JobSnapshot:
        statuses = {task.status for task in self.tasks}
        if statuses == {"queued"}:
            status = "queued"
        elif any(not task.finished for task in self.tasks):
            status = "in_progress"
        elif statuses & {"failed", "rejected", "incomplete"}:
            status = "partial_failure" if "completed" in statuses else "failed"
        elif len(statuses) == 1:
            status = statuses.pop()
        elif statuses <= {"cancelled", "not_submitted"}:
            status = "cancelled"
        else:
            status = "interrupted"
        return JobSnapshot(
            self.job_id,
            self.provider.name,
            self.app_id,
            status,
            tuple(task.snapshot() for task in self.tasks),
            deepcopy(self.public_job),
            accepted_at=self.accepted_at,
        )


def _failure(error: Exception) -> JobFailure:
    if isinstance(error, ProviderConfigurationError):
        return JobFailure("configuration", {"reason": error.reason, "message": str(error)})
    if isinstance(error, ResultDeliveryError):
        details = {"message": str(error)}
        if error.reason is not None:
            details["reason"] = error.reason
        return JobFailure("storage", details)
    return JobFailure("provider", error_payload(error))


def _check_reference(reference: InteractionReference) -> None:
    if (
        not isinstance(reference, InteractionReference)
        or not isinstance(reference.request_id, str)
        or not reference.request_id
    ):
        raise ValueError("A typed interaction reference with a request ID is required")


class JobService:
    """One process-local job executor and capacity limit, shared by all its callers.

    Caller-supplied inputs and inputs returned by a resolver are borrowed
    while a job is queued or running. Keep their contents readable and stable
    until the job finishes. Observers receive
    transitions after they have been recorded in the job snapshot.
    """

    def __init__(
        self,
        *,
        result_sink: ResultSink,
        provider_config: ProviderConfigSource | None = None,
        on_attempt: AttemptObserver | None = None,
        max_concurrency: int = 8,
        registry: ProviderRegistry | None = None,
    ):
        self._sink = result_sink
        self._settings = ProviderSettings(provider_config)
        self._observer = on_attempt
        self._capacity = UnitCapacity(max_concurrency)
        self._jobs: dict[str, _Job] = {}
        self._registry = registry if registry is not None else default_registry()

    @property
    def registry(self) -> ProviderRegistry:
        """List the same provider declarations used for job operations."""
        return self._registry

    def _provider(self, name: str) -> type[Provider]:
        for provider in self._registry.all():
            if provider.name == name:
                return provider
        raise validation_error(ValueError(f"Unknown provider: {name}"))

    def validate_job(
        self,
        provider: str,
        job: Job | Mapping[str, Any],
        *,
        base_dir: Path | None = None,
        input_resolver: InputResolver | None = None,
    ) -> tuple[TaskSpec, ...]:
        """Validate all tasks and return their display values without accepting a job."""
        _, units = prepare(
            self._provider(provider),
            job,
            base_dir=base_dir,
            input_resolver=input_resolver,
        )
        units, _ = public_inputs(units)
        return tuple(unit.spec for unit in units)

    async def submit(
        self,
        provider: str,
        job: Job | Mapping[str, Any],
        *,
        base_dir: Path | None = None,
        input_resolver: InputResolver | None = None,
        principal: str | None = None,
        on_inputs_accepted: Callable[[str, Mapping[int, tuple[InputFile, ...]]], None]
        | None = None,
    ) -> JobSnapshot:
        """Accept a validated job and let its caller retain borrowed inputs before execution."""
        provider_type = self._provider(provider)
        job, units = prepare(
            provider_type,
            job,
            base_dir=base_dir,
            input_resolver=input_resolver,
        )
        inputs = {}
        if any(unit.needs_input_hashes for unit in units):
            units, inputs = await file_work(public_inputs, units)
        job_id = uuid4().hex
        tasks = tuple(
            _Task(unit.spec, AttemptIdentity(job_id, unit.spec.number, uuid4().hex))
            for unit in units
        )
        secrets = set().union(*(unit.secrets for unit in units))
        written = redact_value(public_job(job, inputs), secrets)
        if on_inputs_accepted is not None:
            on_inputs_accepted(
                job_id,
                {
                    unit.spec.number: tuple(
                        item.file
                        for item in unit.job.resolved_inputs or ()
                        if isinstance(item.file, InputFile)
                    )
                    for unit in units
                },
            )
        accepted = _Job(
            job_id,
            provider_type,
            job.app_id,
            job.max_concurrency,
            principal,
            job.client_metadata,
            tasks,
            written,
            accepted_at=now(),
        )
        self._jobs[job_id] = accepted
        for task, unit in zip(tasks, units, strict=True):
            task.worker = asyncio.create_task(self._run_task(accepted, task, unit))
        return accepted.snapshot()

    def get_job(self, job_id: str) -> JobSnapshot:
        """Read the current ordered task state and the facts of each attempt."""
        return self._jobs[job_id].snapshot()

    async def credentials_configured(
        self,
        provider: str,
        *,
        principal: str | None = None,
        job_id: str | None = None,
        task_number: int | None = None,
    ) -> bool:
        """Check the credentials from the same configuration source used by execution."""
        return await self._settings.configured(
            self._provider(provider),
            ProviderConfigRequest(provider, principal, job_id, task_number),
        )

    async def provider_session(self, provider: str, *, principal: str | None = None) -> Session:
        """Open the configured provider for a request that does not create a job."""
        return await self._settings.open_session(
            self._provider(provider), ProviderConfigRequest(provider, principal)
        )

    async def recover_result(
        self,
        provider: str,
        reference: InteractionReference,
        *,
        principal: str | None = None,
        origin: RecoveryOrigin | None = None,
        input_resolver: InputResolver | None = None,
    ) -> RecoveryResult:
        """Retrieve a provider result without starting another generation."""
        _check_reference(reference)
        provider_type = self._provider(provider)
        session = await self._settings.open_session(
            provider_type, ProviderConfigRequest(provider, principal)
        )
        async with self._capacity.acquire(), session:
            result = await session.fetch(reference)
            acknowledgement = None
            if result.status == "completed":
                record = recovery_record(
                    origin.record if origin else None,
                    result,
                    provider=provider_type,
                    reference=reference,
                    input_resolver=input_resolver,
                    secrets=session.secrets,
                )
                acknowledgement = await deliver(
                    self._sink,
                    result,
                    identity=origin.identity if origin else None,
                    record=record,
                    client_metadata=origin.client_metadata if origin else None,
                    secrets=session.secrets,
                )
            return RecoveryResult(result_info(result), acknowledgement)

    async def cancel_request(
        self,
        provider: str,
        reference: InteractionReference,
        *,
        principal: str | None = None,
    ) -> ProviderResult:
        """Cancel a provider operation with configuration resolved for this request."""
        _check_reference(reference)
        async with await self._settings.open_session(
            self._provider(provider), ProviderConfigRequest(provider, principal)
        ) as session:
            return result_info(await session.cancel(reference))

    async def cancel_job(self, job_id: str) -> JobSnapshot:
        """Prevent queued tasks from sending and cancel provider operations when possible."""
        job = self._jobs[job_id]
        if job.cancellation is None or job.cancellation.done():
            job.stop.set()
            job.cancellation = asyncio.create_task(self._cancel_tasks(job))
        await asyncio.shield(job.cancellation)
        return job.snapshot()

    async def _cancel_tasks(self, job: _Job) -> None:
        await self._capacity.wake()
        await asyncio.gather(*(self._cancel_task(task) for task in job.tasks))

    async def _cancel_task(self, task: _Task) -> None:
        while not task.finished:
            if (
                task.provider_finished
                and task.result.status == "completed"
                and not task.acknowledgement
            ):
                # Generation already ended. Stop receiving results before confirmation.
                task.cancellation = CancellationResult(status=task.result.status)
                await self._stop_task(task)
                return

            reference = task.result.reference if task.result else None
            session = task.session
            if task.status == "in_progress" and session is None:
                task.cancellation = CancellationResult(status="not_submitted")
                await self._stop_task(task)
                return
            if not task.provider_finished and session and reference and reference.request_id:
                try:
                    outcome = await session.cancel(reference)
                except Exception as error:
                    task.cancellation = CancellationResult(failure=_failure(error))
                else:
                    task.cancellation = CancellationResult(status=outcome.status)
                    if (
                        outcome.status == "cancelled"
                        and not task.finished
                        and task.acknowledgement is None
                    ):
                        task.result = result_info(outcome)
                        await self._stop_task(task)
                return

            task.changed.clear()
            await task.changed.wait()

    @staticmethod
    async def _stop_task(task: _Task) -> None:
        worker = task.worker
        if worker is not None and not worker.done():
            worker.cancel()
            await worker

    @staticmethod
    def _transition(task: _Task, phase, status, *, at: str | None = None) -> AttemptEvent:
        reference = task.result.reference if task.result else None
        event = AttemptEvent(task.identity, phase, at or now(), status, reference)
        task.events.append(event)
        task.changed.set()
        return event

    async def _notify(self, event: AttemptEvent) -> None:
        if self._observer is not None:
            try:
                pending = self._observer(event)
                if isawaitable(pending):
                    await pending
            except Exception:
                # Observers can recover every recorded transition from get_job.
                pass

    async def _core_event(self, task: _Task, event: GenerationEvent) -> None:
        if event.kind == "finished" or event.result is None:
            return
        task.result = result_info(event.result)
        await self._notify(self._transition(task, event.kind, event.result.status))

    async def _run_task(self, job: _Job, task: _Task, unit: GenerationUnit) -> None:
        async with self._capacity.acquire(job.job_id, job.limit, job.stop) as acquired:
            if acquired:
                task.status = "in_progress"
                status = await self._execute(job, task, unit)
            else:
                status = "not_submitted"
                task.cancellation = CancellationResult(status=status)
            task.status = status
            task.session = None
            task.worker = None
            finished = self._transition(task, "finished", status)
        await self._notify(finished)

    async def _execute(self, job: _Job, task: _Task, unit: GenerationUnit) -> str:
        try:
            request = ProviderConfigRequest(
                job.provider.name, job.principal, job.job_id, unit.spec.number
            )
            started_at = now()
            try:
                session = await self._settings.open_session(job.provider, request)
            except ProviderConfigurationError:
                await self._notify(self._transition(task, "started", task.status, at=started_at))
                raise
            await self._notify(self._transition(task, "started", task.status, at=started_at))
            if job.stop.is_set():
                task.cancellation = CancellationResult(status="not_submitted")
                return "not_submitted"

            async with session:
                task.session = session
                return await self._generate(job, task, unit, session)
        except asyncio.CancelledError:
            if task.cancellation and task.cancellation.status == "not_submitted":
                return "not_submitted"
            return "cancelled"
        except AcceptedInteractionError as error:
            task.result = result_info(error.result)
            task.failure = _failure(error)
            return "failed"
        except Exception as error:
            task.failure = _failure(error)
            return "failed"

    async def _generate(
        self, job: _Job, task: _Task, unit: GenerationUnit, session: Session
    ) -> str:
        result = await session.run(
            unit.job,
            parameters=unit.parameters,
            on_event=lambda event: self._core_event(task, event),
            stop=job.stop,
        )
        task.result = result_info(result)
        task.provider_finished = True
        task.changed.set()
        if result.status == "completed":
            record = await generation_record(
                unit.record_job or unit.job,
                result,
                provider=job.provider.name,
                secrets=session.secrets | unit.secrets,
                input_files=unit.record_inputs,
            )
            task.input_files = tuple(record.get("input_files", ()))
            task.acknowledgement = await deliver(
                self._sink,
                result,
                identity=task.identity,
                record=record,
                client_metadata=job.client_metadata,
                secrets=session.secrets,
            )
        if result.status == "not_submitted":
            task.cancellation = CancellationResult(status="not_submitted")
        elif (
            job.stop.is_set()
            and task.cancellation is None
            and not result.request_id
            and result.status != "cancelled"
        ):
            task.cancellation = CancellationResult(
                failure=_failure(
                    OperationNotSupportedError(
                        "cancel", result.reference or InteractionReference(None)
                    )
                )
            )
        return result.status
