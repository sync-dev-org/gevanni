"""Common generation, polling and storage across provider APIs."""

import asyncio
import inspect
import json
from collections.abc import Iterable
from dataclasses import replace
from datetime import UTC, datetime

from gevanni.errors import (
    AcceptedInteractionError,
    GenerationBatchError,
    public_error,
    validation_error,
)
from gevanni.jobs import Job, Output, OutputJob, StoredJob
from gevanni.media import Media, next_take, save_outputs
from gevanni.models import Model
from gevanni.providers.base import _NO_VALUE, Interaction, Provider
from gevanni.results import (
    Artifact,
    CellResult,
    GenerationEvent,
    GenerationObserver,
    InteractionReference,
    MatrixResult,
    Result,
    SkippedCell,
    _redact_matrix_result,
    _redact_result,
    _redact_value,
)
from gevanni.units import (
    GenerationPlan,
    GenerationUnit,
    _parameter_secrets,
    _replay_parameters,
    _require_plain,
)


def _continue_interaction(
    interaction: Interaction,
    *,
    reference: InteractionReference | None = None,
    previous: Interaction | None = None,
    model: str | None = None,
) -> Interaction:
    if previous is not None:
        reference = previous.reference
    current = interaction.reference or reference or InteractionReference(interaction.request_id)
    current = replace(
        current,
        request_id=reference.request_id if reference is not None else current.request_id,
        model=current.model or (reference.model if reference is not None else None) or model,
        status_url=current.status_url or (reference.status_url if reference is not None else None),
        cancel_url=current.cancel_url or (reference.cancel_url if reference is not None else None),
        external_destination=current.external_destination
        or (reference.external_destination if reference is not None else None),
    )
    return replace(
        interaction,
        reference=current,
        metadata={**(previous.metadata if previous is not None else {}), **interaction.metadata},
    )


def _accepted_error(interaction: Interaction, cause: Exception) -> AcceptedInteractionError:
    return AcceptedInteractionError(
        interaction.reference.request_id,
        interaction.status,
        cause,
        reference=interaction.reference,
        provider_status=interaction.provider_status,
        metadata=interaction.metadata,
        receipt=interaction.receipt,
    )


async def _notify(
    observer: GenerationObserver | None, event: GenerationEvent, secrets: Iterable[str]
) -> None:
    if observer is None:
        return
    # Give observers secret-safe copies, so their mutations cannot affect the run.
    event = replace(
        event,
        job=event.job.model_copy(update=_redact_value(event.job.model_dump(), secrets)),
        result=_redact_result(event.result, secrets) if event.result is not None else None,
        error=public_error(event.error, secrets) if event.error is not None else None,
    )
    try:
        pending = observer(event)
        if inspect.isawaitable(pending):
            await pending
    except asyncio.CancelledError:
        if asyncio.current_task().cancelling():
            raise
    except Exception:
        # Persistence/display failures belong to the caller, not to the generation.
        pass


def _event_job(job: Job, parameters: Model) -> Job:
    values = dict(job.parameters)
    if parameters.seed_field is not None:
        values[parameters.seed_field] = getattr(parameters, parameters.seed_field)
    return job.model_copy(update={"parameters": values, "iterations": 1})


class Runner:
    def __init__(
        self,
        provider: Provider,
        *,
        poll_interval: float | None = None,
        poll_timeout: float | None = None,
        store=None,
    ) -> None:
        self.provider = provider
        self.store = store
        self.poll_interval = poll_interval
        self.poll_timeout = poll_timeout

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
            self.provider, job, output=output, secrets=self.provider.secrets, store=self.store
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
            self.provider, job, output=output, secrets=self.provider.secrets, store=self.store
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
            self.provider, job, output=output, secrets=self.provider.secrets, store=self.store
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
                    self.provider.secrets,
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
                    public_error(item, self.provider.secrets)
                    if isinstance(item, Exception)
                    else None
                    for item in outcomes
                ),
            )
        return tuple(outcomes)

    async def run_unit(self, unit: GenerationUnit, *, on_event=None, stop=None) -> Result:
        self.provider.secrets.update(unit._secrets)
        parameters = (
            unit.parameters
            if unit.parameters is not None
            else self.provider.validate(unit.job, store=self.store)
        )
        if unit._parameter_values is not None:
            paths = {str(path) for path in self.provider._local_inputs(parameters)}
            parameters = _replay_parameters(parameters, unit._parameter_values, paths)
        self.provider.secrets.update(_parameter_secrets(parameters))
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
                GenerationEvent("finished", unit.job, unit.iteration, unit.cell, result),
                self.provider.secrets,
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
            event_job=unit.job,
        )

    async def _run_one(
        self,
        job: Job,
        output: Output | None,
        parameters: Model,
        *,
        cell: int | None = None,
        take: int | None = None,
        on_event: GenerationObserver | None = None,
        iteration: int | None = 1,
        event_job: Job | None = None,
    ) -> Result:
        poll_interval = self.poll_interval
        if poll_interval is None:
            poll_interval = (
                parameters.poll_interval if parameters.poll_interval is not None else 2.0
            )
        poll_timeout = self.poll_timeout
        if poll_timeout is None:
            poll_timeout = (
                parameters.poll_timeout if parameters.poll_timeout is not None else 1800.0
            )
        if output is None and isinstance(job, StoredJob):
            output = job
        metadata = (
            {"seed": getattr(parameters, parameters.seed_field)}
            if parameters.seed_field is not None
            else {}
        )
        interaction = None
        event_job = event_job if event_job is not None else _event_job(job, parameters)
        submitted_at = datetime.now(UTC).isoformat()

        async def accepted(current: Interaction) -> None:
            nonlocal interaction
            interaction = _continue_interaction(current, model=job.app_id)
            interaction = replace(interaction, metadata={**interaction.metadata, **metadata})
            result = self._public_result(interaction)
            result = replace(
                result,
                metadata={**result.metadata, "submitted_at": submitted_at},
                iteration=iteration,
                cell=cell,
            )
            await _notify(
                on_event,
                GenerationEvent("accepted", event_job, iteration, cell, result),
                self.provider.secrets,
            )

        try:
            created = (
                await self.provider.create(job, parameters)
                if on_event is None
                else await self.provider.create_with_notifications(
                    job, parameters, on_accepted=accepted
                )
            )
            interaction = _continue_interaction(
                created,
                previous=interaction,
                model=job.app_id,
            )
            interaction = replace(interaction, metadata={**interaction.metadata, **metadata})
            await _notify(
                on_event,
                GenerationEvent(
                    "submitted",
                    event_job,
                    iteration,
                    cell,
                    replace(
                        self._public_result(interaction),
                        metadata={**interaction.metadata, "submitted_at": submitted_at},
                        iteration=iteration,
                        cell=cell,
                    ),
                ),
                self.provider.secrets,
            )
            refresh = (
                self.provider.idempotency_header is not None
                and interaction.status != "in_progress"
                and interaction.reference.request_id is not None
                and interaction.reference.can_fetch
            )
            interaction = await self._wait(
                interaction, poll_interval, poll_timeout, refresh=refresh
            )
            result = await self._result(output, interaction, cell=cell, take=take)
            result = replace(result, iteration=iteration, cell=cell)
            if result.status == "completed":
                result = replace(result, metadata={**result.metadata, "submitted_at": submitted_at})
            await _notify(
                on_event,
                GenerationEvent("finished", event_job, iteration, cell, result),
                self.provider.secrets,
            )
            return result
        except Exception as error:
            if isinstance(error, AcceptedInteractionError):
                if metadata:
                    error.result = replace(
                        error.result, metadata={**error.result.metadata, **metadata}
                    )
                if interaction is None:
                    await accepted(
                        Interaction(
                            error.request_id,
                            error.status,
                            reference=error.reference,
                            provider_status=error.result.provider_status,
                            metadata=error.result.metadata,
                            receipt=error.result.receipt,
                        )
                    )
            elif interaction is not None:
                error = _accepted_error(interaction, error)
            error.iteration, error.cell = iteration, cell
            if isinstance(error, AcceptedInteractionError):
                error.result = replace(error.result, iteration=iteration, cell=cell)
            await _notify(
                on_event,
                GenerationEvent(
                    "finished",
                    event_job,
                    iteration,
                    cell,
                    error.result if isinstance(error, AcceptedInteractionError) else None,
                    error,
                ),
                self.provider.secrets,
            )
            raise error from None

    async def _wait(self, interaction, interval, timeout, stop=None, *, refresh=False, poll=True):
        try:
            async with asyncio.timeout(timeout):
                if refresh:
                    reference = self.provider.operation_reference(interaction.reference, "fetch")
                    interaction = _continue_interaction(
                        await self.provider.fetch(reference), previous=interaction
                    )
                while poll and interaction.status == "in_progress":
                    if stop is not None and stop.is_set():
                        break
                    reference = self.provider.operation_reference(interaction.reference, "fetch")
                    await asyncio.sleep(interval)
                    interaction = _continue_interaction(
                        await self.provider.fetch(reference), previous=interaction
                    )
        except TimeoutError:
            raise _accepted_error(
                interaction,
                TimeoutError("Timed out waiting for the interaction; use fetch to resume"),
            ) from None
        except AcceptedInteractionError:
            raise
        except Exception as error:
            raise _accepted_error(interaction, error) from None
        return interaction

    async def fetch_unit(self, unit, reference, *, wait=True, on_event=None, stop=None):
        reference = self.provider.operation_reference(reference, "fetch", model=unit.job.app_id)
        interaction = Interaction(reference.request_id, "in_progress", reference=reference)
        try:
            model = self.provider.model_for(unit.job.app_id)
            interval = self.poll_interval if self.poll_interval is not None else model.poll_interval
            timeout = self.poll_timeout if self.poll_timeout is not None else model.poll_timeout
            interval = 2.0 if interval is None else interval
            timeout = 1800.0 if timeout is None else timeout
            interaction = await self._wait(
                interaction, interval, timeout, stop, refresh=True, poll=wait
            )
            result = await self._result(unit.output, interaction, cell=unit.cell, take=unit.take)
            result = replace(result, iteration=unit.iteration, cell=unit.cell)
        except Exception as error:
            if interaction is not None and not isinstance(error, AcceptedInteractionError):
                error = _accepted_error(interaction, error)
            error.iteration, error.cell = unit.iteration, unit.cell
            if isinstance(error, AcceptedInteractionError):
                error.result = replace(error.result, iteration=unit.iteration, cell=unit.cell)
            await _notify(
                on_event,
                GenerationEvent(
                    "finished",
                    unit.job,
                    unit.iteration,
                    unit.cell,
                    error.result if isinstance(error, AcceptedInteractionError) else None,
                    error,
                ),
                self.provider.secrets,
            )
            raise error from None
        await _notify(
            on_event,
            GenerationEvent(
                "finished",
                unit.job,
                unit.iteration,
                unit.cell,
                result,
            ),
            self.provider.secrets,
        )
        return result

    async def fetch(
        self,
        job: OutputJob | None,
        request_id: InteractionReference | str,
        *,
        output: Output | None = None,
    ) -> Result:
        if job is not None:
            self.provider.model_for(job.app_id)
            output = job
        model = output.app_id if isinstance(output, OutputJob) else None
        reference = self.provider.operation_reference(request_id, "fetch", model=model)
        interaction = _continue_interaction(
            await self.provider.fetch(reference), reference=reference
        )
        try:
            return await self._result(output, interaction)
        except AcceptedInteractionError:
            raise
        except Exception as error:
            raise _accepted_error(interaction, error) from None

    async def cancel(self, request_id: InteractionReference | str) -> Result:
        reference = self.provider.operation_reference(request_id, "cancel")
        interaction = await self.provider.cancel(reference)
        if interaction is None:
            reference = self.provider.operation_reference(reference, "fetch")
            interaction = await self.provider.fetch(reference)
        interaction = _continue_interaction(interaction, reference=reference)
        return self._public_result(interaction)

    def _public_result(self, interaction: Interaction) -> Result:
        return _redact_result(
            Result(
                interaction.reference.request_id,
                interaction.status,
                reference=interaction.reference,
                provider_status=interaction.provider_status,
                metadata=interaction.metadata,
                receipt=interaction.receipt,
                submission=interaction.submission,
            ),
            self.provider.secrets,
        )

    async def _result(
        self,
        output: Output | None,
        interaction: Interaction,
        *,
        cell: int | None = None,
        take: int | None = None,
    ) -> Result:
        result = self._public_result(interaction)
        if interaction.status != "completed":
            return result
        result = replace(
            result, metadata={**result.metadata, "completed_at": datetime.now(UTC).isoformat()}
        )
        media = () if result.receipt is not None else interaction.media
        if not media and result.receipt is None:
            if interaction.value is _NO_VALUE:
                raise ValueError(
                    f"Interaction {interaction.request_id} completed without model media output"
                )
            value = _redact_value(interaction.value, self.provider.secrets)
            media = (
                Media(
                    "application/json",
                    data=(
                        json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
                    ).encode("utf-8"),
                ),
            )
        if output is None:
            artifacts = tuple(
                [
                    Artifact(
                        mime_type=item.mime_type,
                        data=item.data
                        if item.data is not None
                        else await self.provider.client.download(item.url),
                    )
                    for item in media
                ]
            )
            return replace(result, artifacts=artifacts)
        # Scanning and save_outputs' exclusive mkdir have no await between them,
        # so tasks on this loop observe the reserved take before choosing their own.
        reuse = take is not None
        take = next_take(output.output_dir) if take is None else take
        paths, receipt = await save_outputs(
            output,
            media,
            take=take,
            download=self.provider.client.download,
            receipt=result.receipt,
            request_id=result.request_id,
            cell=cell,
            reuse=reuse,
        )
        artifacts = tuple(
            Artifact(mime_type=item.mime_type, file_path=path)
            for item, path in zip(media, paths, strict=True)
        )
        return replace(result, artifacts=artifacts, take=take, receipt=receipt)
