"""Gemini environment configuration and provider-independent secret redaction."""

import os
from collections.abc import Iterable


def gemini_connection() -> tuple[str, dict[str, str]]:
    key = os.environ.get("GEMINI_API_KEY", "")
    if not key.strip():
        raise ValueError("GEMINI_API_KEY is required")
    base_url = os.environ.get("GOOGLE_GEMINI_BASE_URL", "https://generativelanguage.googleapis.com")
    return base_url.rstrip("/") + "/", {"x-goog-api-key": key}


def redact(message: str, secrets: Iterable[str]) -> str:
    for secret in sorted(set(secrets) - {""}, key=len, reverse=True):
        message = message.replace(secret, "[REDACTED]")
    return message
