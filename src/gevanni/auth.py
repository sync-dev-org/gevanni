"""Environment-only Gemini authentication and endpoint configuration."""

import os


def gemini_connection() -> tuple[str, dict[str, str]]:
    key = os.environ.get("GEMINI_API_KEY", "")
    if not key.strip():
        raise ValueError("GEMINI_API_KEY is required")
    base_url = os.environ.get("GOOGLE_GEMINI_BASE_URL", "https://generativelanguage.googleapis.com")
    return base_url.rstrip("/") + "/", {"x-goog-api-key": key}


def redact(message: str) -> str:
    key = os.environ.get("GEMINI_API_KEY", "")
    return message.replace(key, "[REDACTED]") if key else message
