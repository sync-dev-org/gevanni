"""Provider registration without changes to existing provider implementations."""

from collections.abc import Mapping
from typing import Any

from gevanni.core.providers.base import Provider
from gevanni.core.providers.fal import FalProvider
from gevanni.core.providers.gemini import GeminiProvider
from gevanni.core.providers.litellm import LiteLLMProvider
from gevanni.core.providers.openai import OpenAIProvider
from gevanni.core.providers.topaz import TopazProvider
from gevanni.core.providers.vertex_ai import VertexAIProvider


class ProviderRegistry:
    def __init__(self) -> None:
        self._providers: dict[str, type[Provider]] = {}

    def register(self, provider: type[Provider]) -> None:
        if provider.name in self._providers:
            raise ValueError(f"Provider already registered: {provider.name}")
        self._providers[provider.name] = provider

    def all(self) -> tuple[type[Provider], ...]:
        return tuple(self._providers.values())


def default_registry() -> ProviderRegistry:
    registry = ProviderRegistry()
    registry.register(GeminiProvider)
    registry.register(VertexAIProvider)
    registry.register(TopazProvider)
    registry.register(FalProvider)
    registry.register(OpenAIProvider)
    registry.register(LiteLLMProvider)
    return registry


def provider_type(provider: str | type[Provider]) -> type[Provider]:
    if isinstance(provider, str):
        for registered in default_registry().all():
            if registered.name == provider:
                return registered
        raise ValueError(f"Unknown provider: {provider}")
    return provider


def resolve_provider_config(provider: str | type[Provider], config: Any = None) -> Any:
    """Resolve the provider's settings for execution, preferring supplied fields."""
    return provider_type(provider).resolve_config(config)


def credentials_configured(provider: str | type[Provider], config: Any = None) -> bool:
    """Determine whether the provider has local credentials for the supplied settings."""
    selected = provider_type(provider)
    if config is None:
        return selected.credentials_configured()
    return selected.credentials_configured(config)


def provider_credentials(
    registry: ProviderRegistry | None = None, *, configs: Mapping[str, Any] | None = None
) -> dict[str, bool]:
    """Report local credential availability per provider without connecting."""
    supplied = configs if configs is not None else {}
    return {
        provider.name: credentials_configured(provider, supplied.get(provider.name))
        for provider in (registry if registry is not None else default_registry()).all()
    }
