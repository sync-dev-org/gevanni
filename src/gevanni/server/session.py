"""Application execution session for expanded and saved jobs, without HTTP extras."""

import asyncio
from dataclasses import replace

from gevanni.core import InteractionReference, ValidationResult
from gevanni.core import Session as CoreSession
from gevanni.core.errors import validation_error
from gevanni.server.errors import public_error
from gevanni.server.execution import Runner
from gevanni.server.results import GenerationObserver, MatrixResult, Result
from gevanni.server.schema import Job, Output, OutputJob
from gevanni.server.units import GenerationPlan, GenerationUnit, _require_plain


class Session:
    def __init__(self, provider, *, store=None, **options):
        self.core = CoreSession(provider, store=store, **options)
        self._provider_type = self.core.provider_type
        self._store = self.store = store
        self._runner = None

    @property
    def provider_type(self):
        return self._provider_type

    @property
    def secrets(self):
        return self.core.secrets

    async def __aenter__(self):
        await self.core.__aenter__()
        return self

    async def __aexit__(self, *args):
        await self.core.__aexit__(*args)
        self._runner = None

    async def _get_runner(self):
        if self._runner is None:
            self._runner = Runner(self)
        return self._runner

    def validate(self, job: Job) -> ValidationResult:
        """Validate without constructing a client or loading credentials."""
        self.expand(job)
        return ValidationResult(app_id=job.app_id)

    def expand(self, job: Job, *, output: Output | None = None) -> GenerationPlan:
        """Validate all units now; enter the plan to allocate shared storage."""
        try:
            plan = GenerationPlan(
                self._provider_type, job, output=output, secrets=self.secrets, store=self._store
            )
            for unit in plan.units:
                self.core.register_secrets(unit._secrets)
            return plan
        except ValueError as error:
            raise validation_error(error, self.secrets) from None

    async def run_unit(
        self,
        unit: GenerationUnit,
        *,
        on_event: GenerationObserver | None = None,
        stop: asyncio.Event | None = None,
    ) -> Result:
        """Execute a fixed unit, retaining its original iteration or matrix cell."""
        try:
            runner = await self._get_runner()
            return await runner.run_unit(unit, on_event=on_event, stop=stop)
        except Exception as error:
            error = public_error(error, self.secrets)
            error.iteration, error.cell = unit.iteration, unit.cell
            raise error from None

    async def fetch_unit(
        self,
        unit: GenerationUnit,
        reference: InteractionReference,
        *,
        wait: bool = True,
        on_event: GenerationObserver | None = None,
        stop: asyncio.Event | None = None,
    ) -> Result:
        """Retrieve an accepted unit using its original position, layout and poll settings."""
        try:
            runner = await self._get_runner()
            return await runner.fetch_unit(unit, reference, wait=wait, on_event=on_event, stop=stop)
        except Exception as error:
            error = public_error(error, self.secrets)
            error.iteration, error.cell = unit.iteration, unit.cell
            raise error from None

    async def run(
        self,
        job: Job,
        *,
        output: Output | None = None,
        on_event: GenerationObserver | None = None,
    ) -> Result:
        """Generate through completion; omit output to receive bytes without saving."""
        _require_plain(job, single=True)
        plan = self.expand(job, output=output)
        try:
            runner = await self._get_runner()
            return await runner.run(job, output=output, plan=plan, on_event=on_event)
        except Exception as error:
            raise public_error(error, self.secrets) from None

    async def run_all(
        self,
        job: Job,
        *,
        output: Output | None = None,
        on_event: GenerationObserver | None = None,
        stop: asyncio.Event | None = None,
    ) -> tuple[Result, ...]:
        """Generate every iteration and retain submission order, including partial failures."""
        _require_plain(job)
        plan = self.expand(job, output=output)
        try:
            runner = await self._get_runner()
            return await runner.run_all(job, output=output, plan=plan, on_event=on_event, stop=stop)
        except Exception as error:
            raise public_error(error, self.secrets) from None

    async def run_matrix(
        self,
        job: Job,
        *,
        output: Output | None = None,
        on_event: GenerationObserver | None = None,
        stop: asyncio.Event | None = None,
    ) -> MatrixResult:
        """Generate validated Cartesian cells and resume cells already saved locally."""
        if job.matrix_axes is None:
            raise validation_error(ValueError("Use run_all for jobs without matrix_axes"))
        plan = self.expand(job, output=output)
        try:
            runner = await self._get_runner()
            return await runner.run_matrix(
                job, output=output, on_event=on_event, stop=stop, plan=plan
            )
        except Exception as error:
            raise public_error(error, self.secrets) from None

    async def fetch(
        self, request_id: InteractionReference | str, *, output: Output | None = None
    ) -> Result:
        """Retrieve once, without requiring generation parameters or input files."""
        try:
            if isinstance(output, OutputJob):
                self._provider_type.model_for(output.app_id)
            reference = self._provider_type.operation_reference(
                request_id, "fetch", model=output.app_id if isinstance(output, OutputJob) else None
            )
            if isinstance(output, OutputJob) and reference.external_destination is None:
                model = self._provider_type.model_for(output.app_id)
                parameters = model.model_construct(**output.parameters)
                reference = replace(
                    reference, external_destination=parameters.external_destination()
                )
            runner = await self._get_runner()
            return await runner.fetch(None, reference, output=output)
        except Exception as error:
            raise public_error(error, self.secrets) from None

    async def cancel(self, request_id: InteractionReference | str) -> Result:
        """Cancel using a retained reference or a provider-supported bare ID."""
        try:
            reference = self._provider_type.operation_reference(request_id, "cancel")
            runner = await self._get_runner()
            return await runner.cancel(reference)
        except Exception as error:
            raise public_error(error, self.secrets) from None
