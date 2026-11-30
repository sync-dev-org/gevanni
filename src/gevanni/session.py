"""The async library entry point, owning provider assembly and resource lifetime."""

import asyncio
from dataclasses import replace
from typing import Any, Self

import httpx
from digestore import Store

from gevanni.errors import public_error, validation_error
from gevanni.http import RestClient
from gevanni.jobs import Job, Output, OutputJob
from gevanni.providers import default_registry
from gevanni.providers.base import Provider
from gevanni.results import (
    GenerationObserver,
    InteractionReference,
    MatrixResult,
    Result,
    ValidationResult,
)
from gevanni.runner import Runner
from gevanni.units import GenerationPlan, GenerationUnit, _require_plain


class Session:
    """Use with async with; tasks on the same event loop may share the session."""

    def __init__(
        self,
        provider: str | type[Provider],
        *,
        config: Any = None,
        store: Store | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        poll_interval: float | None = None,
        poll_timeout: float | None = None,
    ) -> None:
        if isinstance(provider, str):
            providers = {item.name: item for item in default_registry().all()}
            if provider not in providers:
                raise ValueError(f"Unknown provider: {provider}")
            provider = providers[provider]
        self._provider_type = provider
        self._store = store
        self._config = config
        self._transport = transport
        self._poll_interval = poll_interval
        self._poll_timeout = poll_timeout
        self._client: RestClient | None = None
        self._provider: Provider | None = None
        self._runner: Runner | None = None
        self._setup_lock = asyncio.Lock()
        self._active = False
        self._secrets = provider.known_secrets()
        self._secrets.update(provider.config_secrets(config))

    @property
    def secrets(self) -> set[str]:
        """Known credentials for redacting a UI's output, including refreshed tokens."""
        if self._provider is not None:
            self._secrets.update(self._provider.secrets)
        return set(self._secrets)

    async def __aenter__(self) -> Self:
        if self._active:
            raise RuntimeError("The session is already open")
        self._active = True
        return self

    async def __aexit__(self, *args: Any) -> None:
        self._active = False
        self._secrets.update(self.secrets)
        if self._client is not None:
            await self._client.__aexit__(*args)
        self._client = None
        self._runner = None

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
                self._secrets.update(unit._secrets)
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

    async def _get_runner(self) -> Runner:
        if not self._active:
            raise RuntimeError("Open the session with async with before sending requests")
        async with self._setup_lock:
            if self._runner is not None:
                return self._runner
            provider_type = self._provider_type
            config = provider_type.resolve_config(self._config)
            self._secrets.update(provider_type.config_secrets(config))
            if config is not None:
                base_url = config.base_url
            else:
                base_url, headers = provider_type.connection()
                self._secrets.update(headers.values())
            client = RestClient(
                base_url,
                headers_provider=lambda method, url: provider.headers(method, url),
                error_parser=provider_type.parse_error,
                idempotency_header=provider_type.idempotency_header,
                transport=self._transport,
            )
            provider = (
                provider_type(client, config=config)
                if config is not None
                else provider_type(client)
            )
            await client.__aenter__()
            self._client, self._provider = client, provider
            self._runner = Runner(
                provider,
                poll_interval=self._poll_interval,
                poll_timeout=self._poll_timeout,
                store=self._store,
            )
            return self._runner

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
