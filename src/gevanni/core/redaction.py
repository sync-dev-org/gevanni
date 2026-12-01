"""Provider-independent secret redaction for values and typed outcomes."""

from collections.abc import Iterable


def redact(message: str, secrets: Iterable[str]) -> str:
    for secret in sorted(set(secrets) - {""}, key=len, reverse=True):
        message = message.replace(secret, "[REDACTED]")
    return message
