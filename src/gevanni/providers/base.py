"""Provider contract for API operations, model validation and interpreted results."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import ClassVar

from gevanni.http import RestClient
from gevanni.jobs import Job
from gevanni.media import Media
from gevanni.models import Model


@dataclass(frozen=True)
class Interaction:
    request_id: str | None
    status: str
    media: tuple[Media, ...] = ()


class Provider(ABC):
    name: ClassVar[str]
    models: ClassVar[dict[str, type[Model]]]

    def __init__(self, client: RestClient) -> None:
        self.client = client
        self.secrets = self.known_secrets()

    @classmethod
    def known_secrets(cls) -> set[str]:
        """Return optional secrets already available without loading credentials or connecting."""
        return set()

    @classmethod
    def model_for(cls, app_id: str) -> type[Model]:
        try:
            return cls.models[app_id]
        except KeyError:
            raise ValueError(f"Unknown model for {cls.name}: {app_id}") from None

    @classmethod
    def validate(cls, job: Job) -> Model:
        model = cls.model_for(job.app_id)
        return model.model_validate(job.parameters, context={"base_dir": job.base_dir})

    @classmethod
    @abstractmethod
    def connection(cls) -> tuple[str, dict[str, str]]:
        """Read this provider's endpoint and authentication headers."""

    async def headers(self, method: str, url: str) -> dict[str, str]:
        """Provide authentication for one request, retaining secrets for output redaction."""
        _, headers = self.connection()
        self.secrets.update(headers.values())
        return headers

    @abstractmethod
    async def create(self, job: Job, parameters: Model) -> Interaction:
        """Submit a generation request and interpret the API response."""

    @abstractmethod
    async def fetch(self, request_id: str) -> Interaction:
        """Retrieve and interpret the current state of a request."""

    @abstractmethod
    async def cancel(self, request_id: str) -> Interaction:
        """Cancel a request and interpret the resulting state."""
