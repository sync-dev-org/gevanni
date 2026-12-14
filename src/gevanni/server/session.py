"""Resolve settings once for each provider operation."""

from inspect import isawaitable

from gevanni.core import Provider, Session, credentials_configured, resolve_provider_config
from gevanni.server.contracts import ProviderConfigRequest, ProviderConfigSource
from gevanni.server.failures import ProviderConfigurationError


class ProviderSettings:
    def __init__(self, source: ProviderConfigSource | None):
        self.source = source

    async def _supplied(self, request: ProviderConfigRequest):
        if self.source is None:
            return None
        try:
            value = self.source(request)
            return await value if isawaitable(value) else value
        except Exception:
            raise ProviderConfigurationError(
                "source_failed", "The provider configuration source failed"
            ) from None

    async def configured(self, provider: type[Provider], request: ProviderConfigRequest) -> bool:
        return credentials_configured(provider, await self._supplied(request))

    async def open_session(
        self, provider: type[Provider], request: ProviderConfigRequest
    ) -> Session:
        supplied = await self._supplied(request)
        if not credentials_configured(provider, supplied):
            raise ProviderConfigurationError("unconfigured", "Provider credentials are unavailable")
        try:
            resolved = resolve_provider_config(provider, supplied)
            return Session(provider, config=resolved)
        except ValueError:
            raise ProviderConfigurationError(
                "invalid", "The provider configuration is invalid"
            ) from None
