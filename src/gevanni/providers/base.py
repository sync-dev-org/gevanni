"""Provider contract for API operations, model validation and interpreted results."""

from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, Literal

from pydantic import BaseModel

from gevanni.errors import (
    HTTPErrorDetails,
    InteractionReferenceRequiredError,
    OperationNotSupportedError,
    default_error_parser,
)
from gevanni.http import RestClient
from gevanni.inputs import InputFile, resolved_inputs
from gevanni.jobs import Job
from gevanni.media import Media
from gevanni.models import Model
from gevanni.results import ExternalReceipt, InteractionReference

if TYPE_CHECKING:
    import httpx
    import typer


_NO_VALUE = object()


@dataclass(frozen=True)
class Interaction:
    """Interpreted response, with an optional complete JSON-compatible output value.

    Providers set value from their completion response. The sentinel distinguishes
    absent output from JSON null, false and empty containers.
    """

    request_id: str | None
    status: str
    media: tuple[Media, ...] = ()
    reference: InteractionReference | None = None
    provider_status: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    receipt: ExternalReceipt | None = None
    value: Any = _NO_VALUE
    submission: Literal["complete", "incomplete", "canceling"] | None = None


AcceptanceObserver = Callable[[Interaction], Awaitable[None]]


class Provider(ABC):
    name: ClassVar[str]
    models: ClassVar[dict[str, type[Model]]]
    accepts_request_id: ClassVar[bool] = False
    config_type: ClassVar[type | None] = None
    status_map: ClassVar[dict[str, str]] = {}
    idempotency_header: ClassVar[str | None] = None

    @staticmethod
    def parse_error(status_code: int, body: Any, headers: Mapping[str, str]) -> HTTPErrorDetails:
        """Interpret a failure once for public exception fields and retry eligibility."""
        return default_error_parser(status_code, body, headers)

    def __init__(self, client: RestClient, *, config: Any = None) -> None:
        self.client = client
        self._config = config
        self.secrets = self.known_secrets()
        self.secrets.update(self.config_secrets(config))

    @classmethod
    def resolve_config(cls, config: Any = None) -> Any:
        """Validate the declared settings type and fill absent fields from the environment.

        A settings type supplies resolved() and the resulting base_url. Providers
        using connection() alone can retain that contract without declaring a type.
        """
        if cls.config_type is None:
            if config is not None:
                raise ValueError("Provider-specific configuration is unavailable for this provider")
            return None
        if config is not None and not isinstance(config, cls.config_type):
            raise ValueError(f"{cls.name} requires {cls.config_type.__name__}")
        return (config if config is not None else cls.config_type()).resolved()

    @classmethod
    def config_secrets(cls, config: Any) -> set[str]:
        """Return supplied secrets without resolving settings or loading credentials."""
        return set()

    @classmethod
    def normalize_status(cls, raw: str) -> str:
        """Map a provider's declared response states to the common result states."""
        try:
            return cls.status_map[raw]
        except KeyError:
            raise ValueError(f"{cls.name} response has an unknown interaction status") from None

    @classmethod
    def configure_cli(
        cls, commands: "typer.Typer", *, transport: "httpx.AsyncBaseTransport | None"
    ) -> None:
        """Register optional provider commands alongside the common commands."""
        return None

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
    def validate(cls, job: Job, *, store=None) -> Model:
        model = cls.model_for(job.app_id)
        parameters = model.model_validate(
            job.parameters, context={"base_dir": job.base_dir, "store": store}
        )
        job._resolved_inputs = resolved_inputs(
            parameters, job.parameters, cls._local_inputs(parameters)
        )
        return parameters

    @classmethod
    def _local_inputs(cls, parameters: Model) -> tuple[Path | InputFile, ...]:
        """Enumerate validated local inputs for UI path restrictions."""

        def paths(value: Any):
            if isinstance(value, Path | InputFile):
                yield value
            elif isinstance(value, BaseModel):
                for name in type(value).model_fields:
                    yield from paths(getattr(value, name))
            elif isinstance(value, Mapping):
                for item in value.values():
                    yield from paths(item)
            elif isinstance(value, list | tuple):
                for item in value:
                    yield from paths(item)

        return tuple(paths(parameters))

    @classmethod
    def resolve_reference(
        cls, request: InteractionReference | str, *, model: str | None = None
    ) -> InteractionReference:
        """Resolve bare IDs only when the API or an explicitly supplied model provides a route."""
        if isinstance(request, InteractionReference):
            if request.request_id == "":
                raise ValueError("The interaction ID must not be empty")
            return replace(request, model=request.model or model)
        if not request:
            raise ValueError("The interaction ID must not be empty")
        if not cls.accepts_request_id and model is None:
            raise InteractionReferenceRequiredError(request)
        return InteractionReference(request, model=model)

    @classmethod
    def operation_reference(
        cls, request: InteractionReference | str, operation: str, *, model: str | None = None
    ) -> InteractionReference:
        reference = cls.resolve_reference(request, model=model)
        if not getattr(reference, f"can_{operation}"):
            raise OperationNotSupportedError(operation, reference)
        return reference

    @classmethod
    def connection(cls) -> tuple[str, dict[str, str]]:
        """Read settings for providers that do not use per-session configuration."""
        raise NotImplementedError("Declare config_type or implement connection()")

    async def headers(self, method: str, url: str) -> dict[str, str]:
        """Provide authentication for one request, retaining secrets for output redaction."""
        _, headers = self.connection()
        self.secrets.update(headers.values())
        return headers

    @abstractmethod
    async def create(self, job: Job, parameters: Model) -> Interaction:
        """Submit and interpret a generation.

        After obtaining an accepted ID, raise AcceptedInteractionError with its
        reference and last known state if any subsequent submission step fails.
        """

    async def create_with_notifications(
        self, job: Job, parameters: Model, *, on_accepted: AcceptanceObserver
    ) -> Interaction:
        """Notify once an accepted ID is known, without changing existing create overrides.

        Providers with follow-up submission requests override this method to await
        on_accepted immediately after obtaining the ID, before those requests.
        """
        interaction = await self.create(job, parameters)
        reference = interaction.reference
        if (reference.request_id if reference is not None else interaction.request_id) is not None:
            await on_accepted(interaction)
        return interaction

    @abstractmethod
    async def fetch(self, request_id: InteractionReference | str) -> Interaction:
        """Retrieve and interpret the current state of a request."""

    @abstractmethod
    async def cancel(self, request_id: InteractionReference | str) -> Interaction | None:
        """Return a confirmed state, or None when cancellation was only acknowledged."""
