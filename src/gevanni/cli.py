"""Provider subcommands sharing the same job, execution and YAML output path."""

import asyncio
from io import StringIO
from pathlib import Path
from typing import Annotated, Any

import httpx
import typer
from pydantic import ValidationError
from ruamel.yaml import YAML

from gevanni.auth import redact
from gevanni.http import RestClient
from gevanni.jobs import load_job, load_output_job
from gevanni.providers import ProviderRegistry, default_registry
from gevanni.providers.base import Provider
from gevanni.runner import AcceptedInteractionError, Runner

ConfigPath = Annotated[
    Path, typer.Option("--config", "-c", exists=True, dir_okay=False, readable=True)
]
RequestId = Annotated[str, typer.Option("--request-id", help="Interaction ID returned by the API")]
CancellationConfig = Annotated[
    Path | None,
    typer.Option(
        "--config", "-c", help="Optional job path; cancellation uses only the interaction ID"
    ),
]


def _emit(payload: dict[str, Any], secrets: set[str]) -> None:
    yaml = YAML(typ="safe")
    yaml.default_flow_style = False
    yaml.sort_base_mapping_type_on_output = False
    stream = StringIO()
    yaml.dump(payload, stream)
    typer.echo(redact(stream.getvalue(), secrets), nl=False)


async def _execute(
    provider_type: type[Provider],
    operation: str,
    config: Path | None,
    request_id: str | None,
    transport: httpx.AsyncBaseTransport | None,
    secrets: set[str],
) -> dict[str, Any] | None:
    if operation == "validate":
        assert config is not None
        job = load_job(config)
        provider_type.validate(job)
        typer.echo(redact(f"valid: {job.app_id}", secrets))
        return None
    if request_id == "":
        raise ValueError("The interaction ID must not be empty")
    base_url, headers = provider_type.connection()
    secrets.update(headers.values())
    client = RestClient(
        base_url,
        headers_provider=lambda method, url: provider.headers(method, url),
        transport=transport,
    )
    provider = provider_type(client)
    try:
        async with client:
            runner = Runner(provider)
            if operation == "cancel":
                assert request_id is not None
                return await runner.cancel(request_id)
            assert config is not None
            if operation == "fetch":
                assert request_id is not None
                return await runner.fetch(load_output_job(config), request_id)
            return await runner.run(load_job(config))
    finally:
        secrets.update(provider.secrets)


def _error_message(error: Exception) -> str:
    if isinstance(error, ValidationError):
        return "\n".join(
            f"{'.'.join(map(str, item['loc']))}: {item['msg']}"
            for item in error.errors(include_input=False, include_url=False)
        )
    if isinstance(error, httpx.HTTPStatusError):
        status = f"HTTP {error.response.status_code}"
        try:
            payload = error.response.json()
        except ValueError:
            payload = None
        details = payload.get("error") if isinstance(payload, dict) else None
        if not isinstance(details, dict):
            return f"API request failed ({status})"
        code = details.get("code")
        if type(code) in (str, int) and code != "":
            status += f" {code}"
        message = f"API request failed ({status})"
        detail_message = details.get("message")
        if isinstance(detail_message, str) and detail_message:
            message += f": {detail_message}"
        return message
    if isinstance(error, httpx.RequestError):
        return f"API request failed ({type(error).__name__})"
    return str(error)


def _command(
    provider_type: type[Provider],
    operation: str,
    config: Path | None,
    transport: httpx.AsyncBaseTransport | None,
    request_id: str | None = None,
) -> None:
    secrets = provider_type.known_secrets()
    try:
        payload = asyncio.run(
            _execute(provider_type, operation, config, request_id, transport, secrets)
        )
    except Exception as error:
        if isinstance(error, AcceptedInteractionError):
            _emit(error.result, secrets)
            error = error.cause
        typer.echo(redact(_error_message(error), secrets), err=True)
        raise typer.Exit(1) from None
    if payload is not None:
        _emit(payload, secrets)
        successful = {"cancelled"} if operation == "cancel" else {"completed", "in_progress"}
        if payload["status"] not in successful:
            raise typer.Exit(2)


def _provider_app(
    provider_type: type[Provider], transport: httpx.AsyncBaseTransport | None
) -> typer.Typer:
    commands = typer.Typer(no_args_is_help=True)

    @commands.command()
    def run(config: ConfigPath) -> None:
        """Generate and save media.

        vertex-ai images from generateContent have request_id: null and no ID
        for fetch or cancel.
        """
        _command(provider_type, "run", config, transport)

    @commands.command()
    def fetch(config: ConfigPath, request_id: RequestId) -> None:
        """Retrieve a stored interaction. vertex-ai images have no ID to fetch."""
        _command(provider_type, "fetch", config, transport, request_id)

    @commands.command()
    def cancel(request_id: RequestId, config: CancellationConfig = None) -> None:
        """Cancel a background interaction. vertex-ai images have no ID to cancel."""
        _command(provider_type, "cancel", config, transport, request_id)

    @commands.command()
    def validate(config: ConfigPath) -> None:
        """Validate the job and model parameters without calling the API."""
        _command(provider_type, "validate", config, transport)

    return commands


def create_app(
    *,
    registry: ProviderRegistry | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> typer.Typer:
    app = typer.Typer(
        help="Generate and save media from YAML jobs.",
        no_args_is_help=True,
        pretty_exceptions_enable=False,
    )
    for provider in (registry or default_registry()).all():
        app.add_typer(_provider_app(provider, transport), name=provider.name)
    return app


app = create_app()
