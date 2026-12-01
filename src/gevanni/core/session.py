"""Public async session for a single provider generation at a time."""

import asyncio
from collections.abc import Iterable
from pathlib import Path
from typing import Any, Self

import httpx
from digestore import Store

from gevanni.core.errors import public_error, validation_error
from gevanni.core.events import GenerationObserver
from gevanni.core.http import RestClient
from gevanni.core.jobs import Job, parameter_secrets
from gevanni.core.models import Model
from gevanni.core.providers.base import Provider
from gevanni.core.redaction import redact
from gevanni.core.registry import default_registry
from gevanni.core.results import InteractionReference, Result, ValidationResult, redact_value
from gevanni.core.runner import Runner


class Session:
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
        self._secrets: set[str] = set()
        self.register_secrets(provider.known_secrets())
        self.register_secrets(provider.config_secrets(config))

    def register_secrets(self, values: Iterable[str]) -> None:
        """Register known credentials for every provider result, notice and exception."""
        self._secrets.update(values)

    @property
    def secrets(self) -> set[str]:
        """Known credentials for redacting a UI's output, including refreshed tokens."""
        return set(self._secrets)

    async def __aenter__(self) -> Self:
        if self._active:
            raise RuntimeError("The session is already open")
        self._active = True
        return self

    async def __aexit__(self, *args: Any) -> None:
        self._active = False
        if self._client is not None:
            await self._client.__aexit__(*args)
        self._client = None
        self._runner = None

    async def _get_runner(self) -> Runner:
        if not self._active:
            raise RuntimeError("Open the session with async with before sending requests")
        async with self._setup_lock:
            if self._runner is not None:
                return self._runner
            provider_type = self._provider_type
            config = provider_type.resolve_config(self._config)
            self.register_secrets(provider_type.config_secrets(config))
            if config is not None:
                base_url = config.base_url
            else:
                base_url, headers = provider_type.connection()
                self.register_secrets(headers.values())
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
            self.register_secrets(provider.secrets)
            # Provider authentication adds refreshed credentials to this session-owned set.
            provider.secrets = self._secrets
            await client.__aenter__()
            self._client, self._provider = client, provider
            self._runner = Runner(
                provider,
                poll_interval=self._poll_interval,
                poll_timeout=self._poll_timeout,
                store=self._store,
            )
            return self._runner

    async def cancel(self, request_id: InteractionReference | str) -> Result:
        """Cancel using a retained reference or a provider-supported bare ID."""
        try:
            reference = self._provider_type.operation_reference(request_id, "cancel")
            runner = await self._get_runner()
            return await runner.cancel(reference)
        except Exception as error:
            raise public_error(error, self.secrets) from None

    @property
    def provider_type(self) -> type[Provider]:
        """Provider declaration used for credential-free model validation."""
        return self._provider_type

    def validate(self, job: Job) -> ValidationResult:
        try:
            self._provider_type.validate(job, store=self._store)
            return ValidationResult(app_id=job.app_id)
        except ValueError as error:
            raise validation_error(error, self.secrets) from None

    async def upload_file(self, path: Path) -> str:
        """Upload a local file using the same configuration and secrets as generation."""
        try:
            runner = await self._get_runner()
            return redact(await runner.provider.upload_file(path), self.secrets)
        except Exception as error:
            raise public_error(error, self.secrets) from None

    async def estimate(self, job: Job, *, parameters: Model | None = None) -> Any:
        """Validate an estimate before authentication and return the provider's JSON value."""
        try:
            try:
                if parameters is None:
                    parameters = self._provider_type.validate(job, store=self._store)
                elif not isinstance(parameters, self._provider_type.model_for(job.app_id)):
                    raise ValueError("Parameters do not match the job's provider model")
                self.register_secrets(parameter_secrets(parameters))
                prepared = await asyncio.to_thread(self._provider_type.prepare_estimate, parameters)
            except ValueError as error:
                raise validation_error(error, self.secrets) from None
            runner = await self._get_runner()
            return redact_value(await runner.provider.estimate(prepared), self.secrets)
        except Exception as error:
            raise public_error(error, self.secrets) from None

    async def credits(self) -> Any:
        """Return account credits with the session's authentication and safe failure types."""
        try:
            runner = await self._get_runner()
            return redact_value(await runner.provider.credits(), self.secrets)
        except Exception as error:
            raise public_error(error, self.secrets) from None

    async def run(
        self,
        job: Job,
        *,
        parameters: Model | None = None,
        on_event: GenerationObserver | None = None,
    ) -> Result:
        try:
            try:
                if parameters is None:
                    parameters = self._provider_type.validate(job, store=self._store)
                elif not isinstance(parameters, self._provider_type.model_for(job.app_id)):
                    raise ValueError("Parameters do not match the job's provider model")
            except ValueError as error:
                raise validation_error(error, self.secrets) from None
            self.register_secrets(parameter_secrets(parameters))
            runner = await self._get_runner()
            return await runner.run(job, parameters, on_event=on_event)
        except Exception as error:
            raise public_error(error, self.secrets) from None

    async def fetch(
        self,
        request_id: InteractionReference | str,
        *,
        wait: bool = False,
        stop: asyncio.Event | None = None,
    ) -> Result:
        """Retrieve once, or wait using the provider model's polling settings."""
        try:
            reference = self._provider_type.operation_reference(request_id, "fetch")
            runner = await self._get_runner()
            return await runner.fetch(reference, wait=wait, stop=stop)
        except Exception as error:
            raise public_error(error, self.secrets) from None
