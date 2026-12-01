"""Base class for provider-specific model parameter schemas."""

from typing import ClassVar

from pydantic import BaseModel, ConfigDict


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    app_id: ClassVar[str]
    seed_field: ClassVar[str | None] = None
    poll_interval: ClassVar[float | None] = None
    poll_timeout: ClassVar[float | None] = None

    def external_destination(self) -> str | None:
        """Return the external output location without requiring generation inputs.

        Recovery may call this on a model constructed from the retained parameters
        without running generation validators. Validate any destination fields used.
        """
        return None
