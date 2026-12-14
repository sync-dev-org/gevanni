"""Shared configuration and public model for the example provider."""

import os
from dataclasses import dataclass, field

from pydantic import field_validator

from gevanni.core import Model


@dataclass(frozen=True)
class ExampleConfig:
    api_key: str | None = field(default=None, repr=False)
    base_url: str | None = None

    def resolved(self):
        key = self.api_key if self.api_key is not None else os.environ.get("EXAMPLE_API_KEY", "")
        if not key:
            raise ValueError("EXAMPLE_API_KEY is required")
        url = (
            self.base_url
            if self.base_url is not None
            else os.environ.get("EXAMPLE_BASE_URL", "https://example.test/")
        )
        return ExampleConfig(key, url.rstrip("/") + "/")


class ExampleModel(Model):
    app_id = "example-image"
    prompt: str

    @field_validator("prompt")
    @classmethod
    def supported_prompt(cls, value):
        if value.startswith("invalid:"):
            raise ValueError(value)
        return value
