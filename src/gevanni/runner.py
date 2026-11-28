"""Common generation, polling and storage across provider APIs."""

import asyncio
import random
from dataclasses import replace
from datetime import UTC, datetime

from gevanni.errors import (
    AcceptedInteractionError,
    GenerationBatchError,
    public_error,
    validation_error,
)
from gevanni.jobs import Job, Output, OutputJob, StoredJob
from gevanni.matrix import (
    _Cell,
    _cell_completed,
    _cell_job,
    _matrix_lock,
    _matrix_take,
    _validated_cells,
    _write_child,
)
from gevanni.media import next_take, save_outputs
from gevanni.models import Model
from gevanni.providers.base import Interaction, Provider
from gevanni.results import (
    Artifact,
    CellResult,
    InteractionReference,
    MatrixResult,
    Result,
    SkippedCell,
    _redact_matrix_result,
    _redact_result,
)


def _validated_parameters(
    provider: Provider | type[Provider],
    job: Job,
    parameters: Model | None = None,
    *,
    single: bool = False,
) -> Model:
    if job.matrix_axes is not None:
        raise validation_error(ValueError("Use run_matrix for jobs with matrix_axes"))
    if single and job.iterations != 1:
        raise validation_error(ValueError("Use run_all for jobs with multiple iterations"))
    parameters = parameters if parameters is not None else provider.validate(job)
    if job.iterations > 1 and parameters.external_destination() is not None:
        raise validation_error(
            ValueError("Multiple generations target the same external destination")
        )
    return parameters


def _generation_parameters(generations: list[tuple[Job, Model]]) -> list[Model]:
    automatic = [
        parameters.seed_field is not None and job.parameters.get(parameters.seed_field) is None
        for job, parameters in generations
    ]
    seeds = iter(random.sample(range(2**31), sum(automatic)))
    return [
        type(parameters).model_validate(
            {**job.parameters, parameters.seed_field: next(seeds)},
            context={"base_dir": job.base_dir},
        )
        if assign
        else parameters
        for (job, parameters), assign in zip(generations, automatic, strict=True)
    ]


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


class Runner:
    def __init__(
        self,
        provider: Provider,
        *,
        poll_interval: float | None = None,
        poll_timeout: float | None = None,
    ) -> None:
        self.provider = provider
        self.poll_interval = poll_interval
        self.poll_timeout = poll_timeout

    async def run(
        self, job: Job, *, output: Output | None = None, parameters: Model | None = None
    ) -> Result:
        parameters = _validated_parameters(self.provider, job, parameters, single=True)
        return await self._run_one(job, output, _generation_parameters([(job, parameters)])[0])

    async def run_all(
        self, job: Job, *, output: Output | None = None, parameters: Model | None = None
    ) -> tuple[Result, ...]:
        """Finish all generations within the limit, retaining each outcome in submission order."""
        parameters = _validated_parameters(self.provider, job, parameters)
        generations = _generation_parameters([(job, parameters)] * job.iterations)
        return await self._run_batch(
            [(job, item, None) for item in generations], output, job.max_concurrency
        )

    async def run_matrix(
        self, job: Job, *, output: Output | None = None, cells: tuple[_Cell, ...] | None = None
    ) -> MatrixResult:
        """Validate every cell, resume local output, and retain ordered cell outcomes."""
        cells = cells if cells is not None else _validated_cells(self.provider, job)
        if output is None and isinstance(job, StoredJob):
            output = job
        if output is None:
            return await self._run_matrix(job, output, cells)
        async with _matrix_lock(output):
            return await self._run_matrix(job, output, cells)

    async def _run_matrix(
        self, job: Job, output: Output | None, cells: tuple[_Cell, ...]
    ) -> MatrixResult:
        take = _matrix_take(output, cells) if output is not None else None
        skipped = tuple(
            SkippedCell(cell.cell, take)
            for cell in cells
            if output is not None and _cell_completed(output, cell.cell, take)
        )
        skipped_numbers = {item.cell for item in skipped}
        pending = tuple(cell for cell in cells if cell.cell not in skipped_numbers)
        parameters = _generation_parameters([(cell.job, cell.parameters) for cell in pending])
        jobs = tuple(
            _cell_job(cell, model, output, take)
            for cell, model in zip(pending, parameters, strict=True)
        )
        if output is not None:
            for cell, child in zip(pending, jobs, strict=True):
                _write_child(cell, output, take, child)

        def matrix_result(results: tuple[Result | None, ...]) -> MatrixResult:
            return _redact_matrix_result(
                MatrixResult(
                    tuple(
                        CellResult(cell.cell, cell.coords, result, child)
                        for cell, result, child in zip(pending, results, jobs, strict=True)
                    ),
                    skipped,
                ),
                self.provider.secrets,
            )

        try:
            results = await self._run_batch(
                [
                    (cell.job, model, cell.cell)
                    for cell, model in zip(pending, parameters, strict=True)
                ],
                output,
                job.max_concurrency,
                take=take,
            )
        except GenerationBatchError as error:
            error.matrix_result = matrix_result(error.results)
            raise
        return matrix_result(results)

    async def _run_batch(
        self,
        generations: list[tuple[Job, Model, int | None]],
        output: Output | None,
        max_concurrency: int,
        *,
        take: int | None = None,
    ) -> tuple[Result, ...]:
        slots = asyncio.Semaphore(max_concurrency)

        async def generate(job: Job, parameters: Model, cell: int | None) -> Result:
            async with slots:
                return await self._run_one(job, output, parameters, cell=cell, take=take)

        outcomes = await asyncio.gather(
            *(generate(*item) for item in generations), return_exceptions=True
        )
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

    async def _run_one(
        self,
        job: Job,
        output: Output | None,
        parameters: Model,
        *,
        cell: int | None = None,
        take: int | None = None,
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
        try:
            submitted_at = datetime.now(UTC).isoformat()
            interaction = _continue_interaction(
                await self.provider.create(job, parameters), model=job.app_id
            )
            interaction = replace(interaction, metadata={**interaction.metadata, **metadata})
            try:
                async with asyncio.timeout(poll_timeout):
                    if (
                        self.provider.idempotency_header is not None
                        and interaction.status != "in_progress"
                        and interaction.reference.request_id is not None
                        and interaction.reference.can_fetch
                    ):
                        # Idempotent APIs can return an older state for the same key.
                        # Waiting generations are already confirmed by the poll loop.
                        reference = self.provider.operation_reference(
                            interaction.reference, "fetch"
                        )
                        interaction = _continue_interaction(
                            await self.provider.fetch(reference), previous=interaction
                        )
                    while interaction.status == "in_progress":
                        reference = self.provider.operation_reference(
                            interaction.reference, "fetch"
                        )
                        await asyncio.sleep(poll_interval)
                        interaction = _continue_interaction(
                            await self.provider.fetch(reference), previous=interaction
                        )
            except TimeoutError:
                raise TimeoutError(
                    "Timed out waiting for the interaction; use fetch to resume"
                ) from None
            result = await self._result(output, interaction, cell=cell, take=take)
            if result.status == "completed":
                result = replace(result, metadata={**result.metadata, "submitted_at": submitted_at})
            return result
        except AcceptedInteractionError as error:
            if metadata:
                error.result = replace(error.result, metadata={**error.result.metadata, **metadata})
            raise
        except Exception as error:
            if interaction is None:
                raise
            raise _accepted_error(interaction, error) from None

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
        if not interaction.media and interaction.receipt is None:
            raise ValueError(
                f"Interaction {interaction.request_id} completed without model media output"
            )
        media = () if result.receipt is not None else interaction.media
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
        take = next_take(output.output_dir) if take is None else take
        paths, receipt = await save_outputs(
            output,
            media,
            take=take,
            download=self.provider.client.download,
            receipt=result.receipt,
            request_id=result.request_id,
            cell=cell,
        )
        artifacts = tuple(
            Artifact(mime_type=item.mime_type, file_path=path)
            for item, path in zip(media, paths, strict=True)
        )
        return replace(result, artifacts=artifacts, take=take, receipt=receipt)
