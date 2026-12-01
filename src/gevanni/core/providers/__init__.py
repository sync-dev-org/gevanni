"""Provider registration without changes to existing provider implementations."""

from gevanni.core.providers.base import Provider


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
    from gevanni.core.providers.fal import FalProvider
    from gevanni.core.providers.gemini import GeminiProvider
    from gevanni.core.providers.openai import OpenAIProvider
    from gevanni.core.providers.topaz import TopazProvider
    from gevanni.core.providers.vertex_ai import VertexAIProvider

    registry = ProviderRegistry()
    registry.register(GeminiProvider)
    registry.register(VertexAIProvider)
    registry.register(TopazProvider)
    registry.register(FalProvider)
    registry.register(OpenAIProvider)
    return registry
