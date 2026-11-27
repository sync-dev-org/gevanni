"""Base class for provider-specific model parameter schemas."""

from typing import ClassVar

from pydantic import BaseModel, ConfigDict


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    app_id: ClassVar[str]
