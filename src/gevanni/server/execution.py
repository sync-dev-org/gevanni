"""Whole-job execution, fixed units and saved provider outcomes."""

import asyncio
from dataclasses import replace

from gevanni.core import AcceptedInteractionError, InteractionReference
from gevanni.core import Job as CoreJob
from gevanni.core import Result as CoreResult
from gevanni.core.errors import validation_error
from gevanni.server.errors import GenerationBatchError, public_error
from gevanni.server.media import Media, next_take, save_outputs
from gevanni.server.notifications import notify as _notify
from gevanni.server.results import (
    Artifact,
    CellResult,
    ExternalReceipt,
    GenerationEvent,
    GenerationObserver,
    MatrixResult,
    Result,
    SkippedCell,
    _redact_matrix_result,
)
from gevanni.server.schema import Job, Output, OutputJob
from gevanni.server.units import GenerationPlan, GenerationUnit, _replay_parameters, _require_plain


class Runner:
    def __init__(self, session):
        self.session = session
        self.provider = session.provider_type
        self.store = session.store

    async def run(
        self,
        job: Job,
        *,
        output: Output | None = None,
        plan: GenerationPlan | None = None,
        on_event: GenerationObserver | None = None,
    ) -> Result:
        _require_plain(job, single=True)
        async with plan or GenerationPlan(
            self.provider, job, output=output, secrets=self.session.secrets, store=self.store
        ) as units:
            return await self.run_unit(units[0], on_event=on_event)

    async def run_all(
        self,
        job: Job,
        *,
        output: Output | None = None,
        plan: GenerationPlan | None = None,
        on_event: GenerationObserver | None = None,
        stop: asyncio.Event | None = None,
    ) -> tuple[Result, ...]:
        _require_plain(job)
        async with plan or GenerationPlan(
            self.provider, job, output=output, secrets=self.session.secrets, store=self.store
        ) as units:
            return await self._run_batch(units, job.max_concurrency, on_event=on_event, stop=stop)

    async def run_matrix(
        self,
        job: Job,
        *,
        output: Output | None = None,
        on_event: GenerationObserver | None = None,
        stop: asyncio.Event | None = None,
        plan: GenerationPlan | None = None,
    ) -> MatrixResult:
        if job.matrix_axes is None:
            raise validation_error(ValueError("Use run_all for jobs without matrix_axes"))
        async with plan or GenerationPlan(
            self.provider, job, output=output, secrets=self.session.secrets, store=self.store
        ) as units:
            pending = tuple(unit for unit in units if not unit.skipped)

            def matrix_result(results):
                return _redact_matrix_result(
                    MatrixResult(
                        tuple(
                            CellResult(u.cell, u.coords, r, u.job)
                            for u, r in zip(pending, results, strict=True)
                        ),
                        tuple(SkippedCell(u.cell, u.take) for u in units if u.skipped),
                    ),
                    self.session.secrets,
                )

            try:
                results = await self._run_batch(
                    pending, job.max_concurrency, on_event=on_event, stop=stop
                )
            except GenerationBatchError as error:
                error.matrix_result = matrix_result(error.results)
                raise
            return matrix_result(results)

    async def _run_batch(self, units, max_concurrency, *, on_event=None, stop=None):
        slots = asyncio.Semaphore(max_concurrency)

        async def generate(unit):
            async with slots:
                return await self.run_unit(unit, on_event=on_event, stop=stop)

        outcomes = await asyncio.gather(*(generate(u) for u in units), return_exceptions=True)
        for item in outcomes:
            if isinstance(item, asyncio.CancelledError):
                raise item
        if any(isinstance(item, Exception) for item in outcomes):
            raise GenerationBatchError(
                tuple(item if isinstance(item, Result) else None for item in outcomes),
                tuple(
                    public_error(item, self.session.secrets)
                    if isinstance(item, Exception)
                    else None
                    for item in outcomes
                ),
            )
        return tuple(outcomes)

    async def run_unit(self, unit: GenerationUnit, *, on_event=None, stop=None) -> Result:
        self.session.core.register_secrets(unit._secrets)
        parameters = (
            unit.parameters
            if unit.parameters is not None
            else self.provider.validate(unit.job, store=self.store)
        )
        if unit._parameter_values is not None:
            paths = {str(path) for path in self.provider.local_inputs(parameters)}
            parameters = _replay_parameters(parameters, unit._parameter_values, paths)
        if unit.cell is not None and unit.output is not None and unit.take is None:
            raise validation_error(
                ValueError("Enter the generation plan before executing saved matrix units")
            )
        if unit.skipped:
            raise validation_error(ValueError("A completed matrix cell is skipped, not executed"))
        if stop is not None and stop.is_set():
            result = Result(
                None,
                "not_submitted",
                reference=InteractionReference(None, model=unit.job.app_id),
                iteration=unit.iteration,
                cell=unit.cell,
            )
            await _notify(
                on_event,
                GenerationEvent(
                    "finished", unit.job, result=result, iteration=unit.iteration, cell=unit.cell
                ),
                self.session.secrets,
            )
            return result
        return await self._run_one(
            unit.job,
            unit.output,
            parameters,
            cell=unit.cell,
            take=unit.take,
            on_event=on_event,
            iteration=unit.iteration,
        )

    async def _run_one(
        self,
        job,
        output,
        parameters,
        *,
        cell=None,
        take=None,
        on_event=None,
        iteration=1,
    ):
        core_job = CoreJob.from_mapping(
            {"app_id": job.app_id, "parameters": job.parameters}, base_dir=job.base_dir
        )

        async def observe(event):
            if event.kind == "finished":
                return
            result = self._located(event.result, iteration, cell)
            await _notify(
                on_event,
                GenerationEvent(event.kind, job, result=result, iteration=iteration, cell=cell),
                self.session.secrets,
            )

        result = None
        try:
            result = await self.session.core.run(core_job, parameters=parameters, on_event=observe)
            result = await self._save(result, output, cell=cell, take=take)
            result = self._located(result, iteration, cell)
        except Exception as error:
            if result is not None and not isinstance(error, AcceptedInteractionError):
                error = AcceptedInteractionError(
                    result.request_id,
                    result.status,
                    error,
                    reference=result.reference,
                    provider_status=result.provider_status,
                    metadata=result.metadata,
                    receipt=result.receipt,
                )
            error.iteration, error.cell = iteration, cell
            error = public_error(error, self.session.secrets)
            await _notify(
                on_event,
                GenerationEvent(
                    "finished",
                    job,
                    result=error.result if isinstance(error, AcceptedInteractionError) else None,
                    error=error,
                    iteration=iteration,
                    cell=cell,
                ),
                self.session.secrets,
            )
            raise error from None
        await _notify(
            on_event,
            GenerationEvent("finished", job, result=result, iteration=iteration, cell=cell),
            self.session.secrets,
        )
        return result

    @staticmethod
    def _located(result, iteration=None, cell=None):
        if result is None:
            return None
        if not isinstance(result, Result):
            receipt = result.receipt
            result = Result(
                **{
                    **vars(result),
                    "receipt": ExternalReceipt(**vars(receipt)) if receipt else None,
                    "artifacts": tuple(Artifact(**vars(a)) for a in result.artifacts),
                }
            )
        return replace(result, iteration=iteration, cell=cell)

    async def _save(self, result, output, *, cell=None, take=None):
        result = self._located(result)
        if output is None or result.status != "completed":
            return result
        reuse = take is not None
        take = next_take(output.output_dir) if take is None else take
        media = tuple(
            Media(a.mime_type, data=a.data, extension_hint=a.extension_hint)
            for a in result.artifacts
        )

        async def no_download(url):
            raise AssertionError("Core already returned the output bytes")

        paths, receipt = await save_outputs(
            output,
            media,
            take=take,
            download=no_download,
            receipt=result.receipt,
            request_id=result.request_id,
            cell=cell,
            reuse=reuse,
        )
        return replace(
            result,
            take=take,
            receipt=receipt,
            artifacts=tuple(
                Artifact(mime_type=a.mime_type, extension_hint=a.extension_hint, file_path=p)
                for a, p in zip(result.artifacts, paths, strict=True)
            ),
        )

    async def fetch_unit(self, unit, reference, *, wait=True, on_event=None, stop=None):
        self.session.core.register_secrets(unit._secrets)
        reference = self.provider.operation_reference(reference, "fetch", model=unit.job.app_id)
        result = None
        result = CoreResult(reference.request_id, "in_progress", reference=reference)
        try:
            result = await self.session.core.fetch(reference, wait=wait, stop=stop)
            result = await self._save(result, unit.output, cell=unit.cell, take=unit.take)
            result = self._located(result, unit.iteration, unit.cell)
        except Exception as error:
            if result is not None and not isinstance(error, AcceptedInteractionError):
                error = AcceptedInteractionError(
                    result.request_id,
                    result.status,
                    error,
                    reference=result.reference,
                    provider_status=result.provider_status,
                    metadata=result.metadata,
                    receipt=result.receipt,
                )
            error.iteration, error.cell = unit.iteration, unit.cell
            error = public_error(error, self.session.secrets)
            await _notify(
                on_event,
                GenerationEvent(
                    "finished",
                    unit.job,
                    error=error,
                    result=error.result if isinstance(error, AcceptedInteractionError) else None,
                    iteration=unit.iteration,
                    cell=unit.cell,
                ),
                self.session.secrets,
            )
            raise error from None
        await _notify(
            on_event,
            GenerationEvent(
                "finished", unit.job, result=result, iteration=unit.iteration, cell=unit.cell
            ),
            self.session.secrets,
        )
        return result

    async def fetch(self, job, request_id, *, output=None):
        output = job if job is not None else output
        model = output.app_id if isinstance(output, OutputJob) else None
        reference = self.provider.operation_reference(request_id, "fetch", model=model)
        result = await self.session.core.fetch(reference)
        try:
            return await self._save(result, output)
        except Exception as error:
            raise AcceptedInteractionError(
                result.request_id,
                result.status,
                error,
                reference=result.reference,
                provider_status=result.provider_status,
                metadata=result.metadata,
                receipt=result.receipt,
            ) from None

    async def cancel(self, reference):
        return self._located(await self.session.core.cancel(reference))
