"""The async library entry point, owning provider assembly and resource lifetime."""

import asyncio
from typing import Any, Self

import httpx

from gevanni.config import GeminiConfig, VertexAIConfig
from gevanni.errors import public_error, validation_error
from gevanni.http import RestClient
from gevanni.jobs import Job, Output, OutputJob
from gevanni.models import Model
from gevanni.providers import default_registry
from gevanni.providers.base import Provider
from gevanni.providers.gemini import GeminiProvider
from gevanni.providers.vertex_ai import VertexAIProvider
from gevanni.results import Result, ValidationResult
from gevanni.runner import Runner


class Session:
    """Use with async with; tasks on the same event loop may share the session."""

    def __init__(
        self,
        provider: str | type[Provider],
        *,
        config: GeminiConfig | VertexAIConfig | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        poll_interval: float = 2.0,
        poll_timeout: float = 1800.0,
    ) -> None:
        if isinstance(provider, str):
            providers = {item.name: item for item in default_registry().all()}
            if provider not in providers:
                raise ValueError(f"Unknown provider: {provider}")
            provider = providers[provider]
        self._provider_type = provider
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
        if isinstance(config, GeminiConfig) and config.api_key:
            self._secrets.add(config.api_key)
        if (
            isinstance(config, VertexAIConfig)
            and config.credentials is not None
            and config.credentials.token
        ):
            self._secrets.add(config.credentials.token)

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

    def _parameters(self, job: Job) -> Model:
        try:
            return self._provider_type.validate(job)
        except ValueError as error:
            raise validation_error(error, self.secrets) from None

    def validate(self, job: Job) -> ValidationResult:
        """Validate without constructing a client or loading credentials."""
        self._parameters(job)
        return ValidationResult(app_id=job.app_id)

    async def _get_runner(self) -> Runner:
        if not self._active:
            raise RuntimeError("Open the session with async with before sending requests")
        async with self._setup_lock:
            if self._runner is not None:
                return self._runner
            provider_type = self._provider_type
            if provider_type is GeminiProvider:
                if self._config is not None and not isinstance(self._config, GeminiConfig):
                    raise ValueError("gemini requires GeminiConfig")
                config = (self._config or GeminiConfig()).resolved()
                base_url = config.base_url
                self._secrets.add(config.api_key)
            elif provider_type is VertexAIProvider:
                if self._config is not None and not isinstance(self._config, VertexAIConfig):
                    raise ValueError("vertex-ai requires VertexAIConfig")
                config = (self._config or VertexAIConfig()).resolved()
                base_url = config.base_url
            else:
                if self._config is not None:
                    raise ValueError(
                        "Provider-specific configuration is unavailable for this provider"
                    )
                config = None
                base_url, headers = provider_type.connection()
                self._secrets.update(headers.values())
            client = RestClient(
                base_url,
                headers_provider=lambda method, url: provider.headers(method, url),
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
                provider, poll_interval=self._poll_interval, poll_timeout=self._poll_timeout
            )
            return self._runner

    async def run(self, job: Job, *, output: Output | None = None) -> Result:
        """Generate through completion; omit output to receive bytes without saving."""
        parameters = self._parameters(job)
        try:
            runner = await self._get_runner()
            return await runner.run(job, output=output, parameters=parameters)
        except Exception as error:
            raise public_error(error, self.secrets) from None

    async def fetch(self, request_id: str, *, output: Output | None = None) -> Result:
        """Retrieve once, without requiring generation parameters or input files."""
        try:
            if not request_id:
                raise ValueError("The interaction ID must not be empty")
            if isinstance(output, OutputJob):
                self._provider_type.model_for(output.app_id)
            runner = await self._get_runner()
            return await runner.fetch(None, request_id, output=output)
        except Exception as error:
            raise public_error(error, self.secrets) from None

    async def cancel(self, request_id: str) -> Result:
        """Cancel using only the provider's interaction ID."""
        try:
            if not request_id:
                raise ValueError("The interaction ID must not be empty")
            runner = await self._get_runner()
            return await runner.cancel(request_id)
        except Exception as error:
            raise public_error(error, self.secrets) from None
