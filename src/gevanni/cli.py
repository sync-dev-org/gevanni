"""Provider subcommands sharing the same job, execution and JSON output path."""

import asyncio
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Annotated, Any

import httpx
import typer
from digestore import Store
from pydantic import ValidationError
from typer.main import get_command_name, solve_typer_info_defaults

from gevanni import (
    AcceptedInteractionError,
    APIError,
    GenerationBatchError,
    JobValidationError,
    MatrixResult,
    Result,
    Session,
    TransportError,
    write_result_helpers,
)
from gevanni.auth import redact
from gevanni.jobs import ModelJobFields, Output, OutputJob, load_job, load_output_job
from gevanni.providers import ProviderRegistry, default_registry
from gevanni.providers.base import Provider
from gevanni.results import _redact_value

ConfigPath = Annotated[
    Path, typer.Option("--config", "-c", exists=True, dir_okay=False, readable=True)
]
RequestId = Annotated[str, typer.Option("--request-id", help="Interaction ID returned by the API")]
CancellationConfig = Annotated[
    Path | None,
    typer.Option("--config", "-c", help="Optional job path supplying the interaction's model"),
]
InputStoreDir = Annotated[
    Path | None,
    typer.Option("--store-dir", help="Input store directory (default: <job directory>/store)"),
]


def _emit(payload: dict[str, Any], secrets: set[str]) -> None:
    typer.echo(
        json.dumps(_redact_value(payload, secrets), ensure_ascii=False, allow_nan=False, indent=2)
    )


def _write_helpers(
    job: OutputJob,
    results: tuple[Result, ...],
    secrets: set[str],
    *,
    provider: str,
    identity_output: Output | None = None,
    store: Store | None = None,
) -> None:
    """Add previews, result JSON and embedded PNG/JPEG metadata after saving."""
    for result in results:
        if result.status != "completed":
            continue
        paths = [item.file_path for item in result.artifacts if item.file_path is not None]
        if result.receipt is not None and result.receipt.file_path is not None:
            paths.append(result.receipt.file_path)
        if not paths:
            continue
        report = write_result_helpers(
            job,
            result,
            provider=provider,
            output=job,
            folder=paths[0].parent,
            secrets=secrets,
            identity_output=identity_output,
            store=store,
        )
        for warning in report.warnings:
            typer.echo(redact(f"{warning.file_path}: {warning.message}", secrets), err=True)


def _write_matrix_helpers(
    matrix: MatrixResult, output: Output, secrets: set[str], *, provider: str, store=None
) -> None:
    for cell in matrix.cells:
        if isinstance(cell.job, OutputJob) and cell.result is not None:
            _write_helpers(
                cell.job,
                (cell.result,),
                secrets,
                provider=provider,
                identity_output=output,
                store=store,
            )


async def _execute(
    provider_type: type[Provider],
    operation: str,
    config: Path | None,
    request_id: str | None,
    transport: httpx.AsyncBaseTransport | None,
    secrets: set[str],
    iterations: int | None = None,
    max_concurrency: int | None = None,
    store_dir: Path | None = None,
) -> Result | tuple[Result, ...] | MatrixResult | None:
    store = (
        Store(store_dir if store_dir is not None else config.resolve().parent / "store")
        if config is not None
        else None
    )
    if operation == "validate":
        assert config is not None
        job = load_job(config)
        Session(provider_type, store=store).validate(job)
        typer.echo(redact(f"valid: {job.app_id}", secrets))
        return None
    if request_id == "":
        raise ValueError("The interaction ID must not be empty")
    settings = None
    job = None
    if operation == "run":
        assert config is not None
        loading_error = None
        try:
            job = load_job(config)
        except JobValidationError as error:
            loading_error = error
        if job is not None:
            overrides = {
                name: value
                for name, value in (
                    ("iterations", iterations),
                    ("max_concurrency", max_concurrency),
                )
                if value is not None
            }
            job = job.model_copy(update=overrides)
        # Matrix runs use Session's validation before loading credentials. Other
        # runs retain their existing configuration diagnostics, including bad JSON.
        if job is None or job.matrix_axes is None:
            settings = provider_type.resolve_config()
            if settings is None:
                provider_type.connection()
        if loading_error is not None:
            raise loading_error
    async with Session(provider_type, config=settings, transport=transport, store=store) as session:
        try:
            if operation != "run":
                await session._get_runner()
            if operation == "cancel":
                assert request_id is not None
                if config is not None and not provider_type.accepts_request_id:
                    model = ModelJobFields.from_json(config).app_id
                    provider_type.model_for(model)
                    return await session.cancel(
                        provider_type.resolve_reference(request_id, model=model)
                    )
                return await session.cancel(request_id)
            assert config is not None
            if operation == "fetch":
                assert request_id is not None
                output_job = load_output_job(config)
                result = await session.fetch(request_id, output=output_job)
                _write_helpers(
                    output_job, (result,), session.secrets, provider=provider_type.name, store=store
                )
                return result
            assert job is not None
            if job.matrix_axes is not None:
                try:
                    matrix = await session.run_matrix(job, output=job)
                except GenerationBatchError as error:
                    if error.matrix_result is not None:
                        _write_matrix_helpers(
                            error.matrix_result,
                            job,
                            session.secrets,
                            provider=provider_type.name,
                            store=store,
                        )
                    raise
                _write_matrix_helpers(
                    matrix, job, session.secrets, provider=provider_type.name, store=store
                )
                return matrix
            try:
                results = await session.run_all(job, output=job)
            except GenerationBatchError as error:
                _write_helpers(
                    job,
                    tuple(item for item in error.results if item is not None),
                    session.secrets,
                    provider=provider_type.name,
                    store=store,
                )
                if len(error.errors) == 1:
                    raise error.errors[0] from None
                raise
            _write_helpers(job, results, session.secrets, provider=provider_type.name, store=store)
            return results[0] if len(results) == 1 else results
        finally:
            secrets.update(session.secrets)


def _error_message(error: Exception) -> str:
    if isinstance(error, JobValidationError):
        return "\n".join(
            f"{'.'.join(map(str, issue.location))}: {issue.message}"
            if issue.location is not None
            else issue.message
            for issue in error.issues
        )
    if isinstance(error, ValidationError):
        return "\n".join(
            f"{'.'.join(map(str, item['loc']))}: {item['msg']}"
            for item in error.errors(include_input=False, include_url=False)
        )
    if isinstance(error, APIError):
        status = f"HTTP {error.status_code}"
        if error.code is not None:
            status += f" {error.code}"
        message = f"API request failed ({status})"
        if error.message:
            message += f": {error.message}"
        return message
    if isinstance(error, TransportError):
        return f"API request failed ({error.kind})"
    return str(error)


def _result_payload(result: Result, *, cancel: bool = False) -> dict[str, Any]:
    if cancel:
        payload = {"request_id": result.request_id, "status": result.status}
    else:
        takes = []
        if result.take is not None:
            takes.append(
                {
                    "take": result.take,
                    "request_id": result.request_id,
                    "batches": [
                        {"batch": batch, "file_path": str(item.file_path)}
                        for batch, item in enumerate(result.artifacts, start=1)
                    ],
                }
            )
        payload = {"request_id": result.request_id, "takes": takes, "status": result.status}
    if result.receipt is not None:
        payload["receipt"] = {
            "destination": result.receipt.destination,
            "metadata": result.receipt.metadata,
            "file_path": str(result.receipt.file_path) if result.receipt.file_path else None,
        }
    return payload


def _matrix_payload(
    matrix: MatrixResult, error: GenerationBatchError | None = None
) -> dict[str, Any]:
    cells = []
    for index, cell in enumerate(matrix.cells):
        result = cell.result
        if result is None and error is not None:
            failure = error.errors[index]
            if isinstance(failure, AcceptedInteractionError):
                result = failure.result
        payload = (
            _result_payload(result)
            if result is not None
            else {"request_id": None, "status": "failed", "takes": []}
        )
        cells.append({"cell": cell.cell, "coords": cell.coords, **payload})
    statuses = {cell["status"] for cell in cells}
    status = (
        "failed"
        if error is not None or statuses - {"completed", "in_progress"}
        else "in_progress"
        if "in_progress" in statuses
        else "completed"
    )
    return {
        "matrix": True,
        "status": status,
        "cells": cells,
        "skipped_cells": [{"cell": item.cell, "take": item.take} for item in matrix.skipped_cells],
    }


def _command(
    provider_type: type[Provider],
    operation: str,
    config: Path | None,
    transport: httpx.AsyncBaseTransport | None,
    request_id: str | None = None,
    *,
    iterations: int | None = None,
    max_concurrency: int | None = None,
    store_dir: Path | None = None,
) -> None:
    secrets = provider_type.known_secrets()
    try:
        payload = asyncio.run(
            _execute(
                provider_type,
                operation,
                config,
                request_id,
                transport,
                secrets,
                iterations,
                max_concurrency,
                store_dir,
            )
        )
    except GenerationBatchError as error:
        outcomes = [
            result
            if result is not None
            else failure.result
            if isinstance(failure, AcceptedInteractionError)
            else None
            for result, failure in zip(error.results, error.errors, strict=True)
        ]
        _emit(
            _matrix_payload(error.matrix_result, error)
            if error.matrix_result is not None
            else {
                "results": [
                    _result_payload(item) if item is not None else None for item in outcomes
                ]
            },
            secrets,
        )
        for number, failure in enumerate(error.errors, start=1):
            if failure is not None:
                cause = failure.cause if isinstance(failure, AcceptedInteractionError) else failure
                label = (
                    f"Cell {error.matrix_result.cells[number - 1].cell}"
                    if error.matrix_result is not None
                    else f"Generation {number}"
                )
                typer.echo(redact(f"{label}: {_error_message(cause)}", secrets), err=True)
        raise typer.Exit(1) from None
    except Exception as error:
        if isinstance(error, AcceptedInteractionError):
            if operation == "run":
                _emit(_result_payload(error.result), secrets)
            error = error.cause
        typer.echo(redact(_error_message(error), secrets), err=True)
        raise typer.Exit(1) from None
    if payload is not None:
        if isinstance(payload, MatrixResult):
            matrix = _matrix_payload(payload)
            _emit(matrix, secrets)
            if matrix["status"] == "failed":
                raise typer.Exit(2)
            return
        results = payload if isinstance(payload, tuple) else (payload,)
        _emit(
            {"results": [_result_payload(item) for item in results]}
            if isinstance(payload, tuple)
            else _result_payload(payload, cancel=operation == "cancel"),
            secrets,
        )
        successful = {"cancelled"} if operation == "cancel" else {"completed", "in_progress"}
        if any(item.status not in successful for item in results):
            raise typer.Exit(2)


def _command_names(commands: typer.Typer) -> Iterator[str]:
    for command in commands.registered_commands:
        yield command.name or get_command_name(command.callback.__name__)
    for group in commands.registered_groups:
        name = solve_typer_info_defaults(group).name
        if name:
            yield name
        else:
            yield from _command_names(group.typer_instance)


def _provider_app(
    provider_type: type[Provider], transport: httpx.AsyncBaseTransport | None
) -> typer.Typer:
    commands = typer.Typer(no_args_is_help=True)

    @commands.command()
    def run(
        config: ConfigPath,
        iterations: Annotated[int | None, typer.Option("--iterations", "-n", min=1)] = None,
        max_concurrency: Annotated[int | None, typer.Option("--max-concurrency", min=1)] = None,
        store_dir: InputStoreDir = None,
    ) -> None:
        """Generate and save media. Synchronous results may have no interaction ID."""
        _command(
            provider_type,
            "run",
            config,
            transport,
            iterations=iterations,
            max_concurrency=max_concurrency,
            store_dir=store_dir,
        )

    @commands.command()
    def fetch(config: ConfigPath, request_id: RequestId, store_dir: InputStoreDir = None) -> None:
        """Retrieve a stored interaction using its accepted ID."""
        _command(provider_type, "fetch", config, transport, request_id, store_dir=store_dir)

    @commands.command()
    def cancel(request_id: RequestId, config: CancellationConfig = None) -> None:
        """Cancel a background interaction using its accepted ID."""
        _command(provider_type, "cancel", config, transport, request_id)

    @commands.command()
    def validate(config: ConfigPath, store_dir: InputStoreDir = None) -> None:
        """Validate the job and model parameters without calling the API."""
        _command(provider_type, "validate", config, transport, store_dir=store_dir)

    provider_type.configure_cli(commands, transport=transport)
    names: set[str] = set()
    for name in _command_names(commands):
        if name in names:
            raise ValueError(f"Duplicate command for {provider_type.name}: {name}")
        names.add(name)
    return commands


def create_app(
    *,
    registry: ProviderRegistry | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> typer.Typer:
    app = typer.Typer(
        help="Generate and save media from JSON jobs.",
        no_args_is_help=True,
        pretty_exceptions_enable=False,
    )

    @app.command()
    def serve(
        root: Annotated[Path, typer.Option("--root", help="Service working directory")] = Path("."),
        host: Annotated[str, typer.Option("--host", help="Listening address")] = "127.0.0.1",
        port: Annotated[int, typer.Option("--port", min=1, max=65535)] = 8000,
        max_concurrency: Annotated[
            int, typer.Option("--max-concurrency", min=1, help="Service generation limit")
        ] = 8,
        store_dir: Annotated[
            Path | None,
            typer.Option("--store-dir", help="Input store directory (default: <root>/store)"),
        ] = None,
    ) -> None:
        """Start the Playground and REST API with the optional server extra."""
        try:
            from gevanni.server import serve as run_server

            run_server(
                root, host=host, port=port, max_concurrency=max_concurrency, store_dir=store_dir
            )
        except ModuleNotFoundError as error:
            if (error.name or "").split(".")[0] not in {
                "fastapi",
                "starlette",
                "uvicorn",
                "python_multipart",
                "multipart",
            }:
                raise
            typer.echo("gev serve requires the server extra: install gevanni[server]", err=True)
            raise typer.Exit(1) from None

    for provider in (registry or default_registry()).all():
        app.add_typer(_provider_app(provider, transport), name=provider.name)
    return app


app = create_app()
