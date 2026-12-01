"""Gemini environment configuration and provider-independent secret redaction."""

from collections.abc import Iterable


def gemini_connection() -> tuple[str, dict[str, str]]:
    from gevanni.core.config import GeminiConfig

    config = GeminiConfig().resolved()
    return config.base_url, {"x-goog-api-key": config.api_key}


def redact(message: str, secrets: Iterable[str]) -> str:
    for secret in sorted(set(secrets) - {""}, key=len, reverse=True):
        message = message.replace(secret, "[REDACTED]")
    return message
