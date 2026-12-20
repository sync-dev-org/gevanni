"""Standard provider declarations and credential configuration."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from gevanni.core.providers.base import Provider
from gevanni.core.providers.fal import FalProvider
from gevanni.core.providers.gemini import GeminiProvider
from gevanni.core.providers.higgsfield import HiggsfieldProvider
from gevanni.core.providers.litellm import LiteLLMProvider
from gevanni.core.providers.openai import OpenAIProvider
from gevanni.core.providers.runway import RunwayProvider
from gevanni.core.providers.topaz import TopazProvider
from gevanni.core.providers.vertex_ai import VertexAIProvider


@dataclass(frozen=True)
class _ProviderRegistry:
    _providers: tuple[type[Provider], ...]

    def all(self) -> tuple[type[Provider], ...]:
        return self._providers


_STANDARD_PROVIDERS = _ProviderRegistry(
    (
        GeminiProvider,
        VertexAIProvider,
        TopazProvider,
        FalProvider,
        OpenAIProvider,
        LiteLLMProvider,
        HiggsfieldProvider,
        RunwayProvider,
    )
)


def default_registry() -> _ProviderRegistry:
    """Return the catalog of standard provider declarations."""
    return _STANDARD_PROVIDERS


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


def provider_credentials(*, configs: Mapping[str, Any] | None = None) -> dict[str, bool]:
    """Report local credential availability per provider without connecting."""
    supplied = configs if configs is not None else {}
    return {
        provider.name: credentials_configured(provider, supplied.get(provider.name))
        for provider in default_registry().all()
    }
