"""Per-session provider settings with field-by-field environment fallback."""

import os
from dataclasses import dataclass, field

from google.auth.credentials import Credentials


@dataclass(frozen=True)
class GeminiConfig:
    api_key: str | None = field(default=None, repr=False)
    base_url: str | None = None

    def resolved(self) -> "GeminiConfig":
        key = self.api_key if self.api_key is not None else os.environ.get("GEMINI_API_KEY", "")
        if not key.strip():
            raise ValueError("GEMINI_API_KEY is required")
        base_url = (
            self.base_url
            if self.base_url is not None
            else os.environ.get(
                "GOOGLE_GEMINI_BASE_URL", "https://generativelanguage.googleapis.com"
            )
        )
        return GeminiConfig(api_key=key, base_url=base_url.rstrip("/") + "/")


@dataclass(frozen=True)
class VertexAIConfig:
    project: str | None = None
    location: str | None = None
    base_url: str | None = None
    credentials: Credentials | None = field(default=None, repr=False)

    def resolved(self) -> "VertexAIConfig":
        project = (
            self.project if self.project is not None else os.environ.get("GOOGLE_CLOUD_PROJECT", "")
        )
        if not project.strip():
            raise ValueError("GOOGLE_CLOUD_PROJECT is required")
        location = (
            self.location
            if self.location is not None
            else os.environ.get("GOOGLE_CLOUD_LOCATION", "global")
        )
        if not location.strip():
            raise ValueError("GOOGLE_CLOUD_LOCATION must not be empty")
        base_url = (
            self.base_url
            if self.base_url is not None
            else os.environ.get("GOOGLE_VERTEX_BASE_URL", "https://aiplatform.googleapis.com")
        )
        return VertexAIConfig(
            project=project.strip(),
            location=location.strip(),
            base_url=base_url.rstrip("/") + "/",
            credentials=self.credentials,
        )
