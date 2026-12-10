"""CLI operations over the service's HTTP API."""

import asyncio
import json
import os
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
import typer

DEFAULT_SERVER = "http://127.0.0.1:8716"
POLL_INTERVAL = 0.1


class _ServiceError(ValueError):
    def __init__(self, message: str, status_code: int):
        super().__init__(message)
        self.status_code = status_code


def _field_name(location: list[str | int]) -> str:
    """Write an issue's location as the job JSON names the field: `elements[0].video_url`."""
    name = ""
    for part in location:
        name += f"[{part}]" if isinstance(part, int) else f".{part}" if name else part
    return name


def _error_message(error: dict[str, Any]) -> str:
    if error.get("type") == "accepted_interaction" and error.get("cause"):
        return _error_message(error["cause"])
    if "issues" in error:
        return "\n".join(
            f"{_field_name(issue['location'])}: {issue['message']}"
            if issue.get("location") is not None
            else issue["message"]
            for issue in error["issues"]
        )
    if error.get("type") == "api_error":
        status = f"HTTP {error['status_code']}"
        if error.get("code") is not None:
            status += f" {error['code']}"
        message = f"API request failed ({status})"
        return f"{message}: {error['message']}" if error.get("message") else message
    return error.get("message") or "Service operation failed"


async def _request(client: httpx.AsyncClient, method: str, path: str, **kwargs) -> dict[str, Any]:
    response = await client.request(method, path, **kwargs)
    if response.is_error:
        message = f"Service request failed (HTTP {response.status_code})"
        try:
            error = response.json().get("error")
            if isinstance(error, dict):
                message += f": {_error_message(error)}"
        except (ValueError, AttributeError):
            pass
        raise _ServiceError(message, response.status_code)
    if response.status_code == 204:
        return {}
    return response.json()


def _read_job(config: Path) -> dict[str, Any]:
    if config.suffix.lower() in {".yaml", ".yml"}:
        raise ValueError("Use a JSON job file (.json); YAML jobs are not supported")
    with config.open(encoding="utf-8") as source:
        payload = json.load(source)
    if not isinstance(payload, dict):
        raise ValueError("The job must be a JSON object")
    return payload


async def _upload(client: httpx.AsyncClient, path: str, files: list[Path]) -> None:
    failed = False
    for file in files:
        try:
            with file.expanduser().open("rb") as source:
                payload = await _request(
                    client,
                    "POST",
                    path,
                    files={"file": (file.name, source, "application/octet-stream")},
                )
            typer.echo(f"{file}\t{payload['url']}")
        except (ValueError, OSError) as error:
            failed = True
            typer.echo(f"{file}: {error}", err=True)
    if failed:
        raise typer.Exit(1)


def _output(snapshot: dict[str, Any], *, cancel: bool) -> dict[str, Any]:
    return {name: snapshot[name] for name in ("id", "status", "tasks")}


def _report(snapshot: dict[str, Any], *, cancel: bool) -> None:
    typer.echo(
        json.dumps(_output(snapshot, cancel=cancel), ensure_ascii=False, allow_nan=False, indent=2)
    )
    failed = False
    for task in snapshot["tasks"]:
        error = task.get("error")
        if cancel and task.get("cancellation"):
            error = task["cancellation"].get("error") or error
        if error:
            typer.echo(f"Task {task['number']}: {_error_message(error)}", err=True)
            failed = True
        for warning in task["helper_warnings"]:
            typer.echo(f"Task {task['number']}: {warning['message']}", err=True)
    if failed:
        raise typer.Exit(1)
    successful = (
        {"cancelled", "completed", "not_submitted"} if cancel else {"completed", "in_progress"}
    )
    if any(task["status"] not in successful for task in snapshot["tasks"]):
        raise typer.Exit(2)


async def _download(client, path, destination):
    created = False
    try:
        async with client.stream("GET", path) as response:
            if response.is_error:
                raise ValueError(f"Artifact download failed (HTTP {response.status_code})")
            with destination.open("xb") as target:
                created = True
                async for chunk in response.aiter_bytes():
                    target.write(chunk)
    except BaseException:
        if created:
            destination.unlink(missing_ok=True)
        raise
    typer.echo(str(destination))


def command(provider: str, operation: str, **options: Any) -> None:
    try:
        # Runner turns the first Ctrl-C into task cancellation so HTTP cleanup
        # cannot be interrupted halfway through acquiring or releasing a lock.
        asyncio.run(_command(provider, operation, **options))
    except KeyboardInterrupt:
        raise typer.Exit(130) from None


async def _command(
    provider: str,
    operation: str,
    *,
    server: str | None,
    config: Path | None = None,
    job_id: str | None = None,
    iterations: int | None = None,
    max_concurrency: int | None = None,
    files: list[Path] | None = None,
    destination: Path | None = None,
    task_number: int | None = None,
    artifact_number: int | None = None,
    directory: str | None = None,
) -> None:
    address = server if server is not None else os.environ.get("GEVANNI_SERVER_URL", DEFAULT_SERVER)
    identifier = job_id
    try:
        if (
            operation in {"fetch", "cancel", "retry", "delete", "download", "export"}
            and not identifier
        ):
            raise ValueError("The job ID must not be empty")
        # Fetch and cancellation can wait for service capacity and provider work.
        async with httpx.AsyncClient(
            base_url=address.rstrip("/") + "/", timeout=httpx.Timeout(None, connect=5)
        ) as client:
            provider_path = f"api/providers/{quote(provider, safe='')}"
            if operation == "delete":
                await _request(client, "DELETE", f"api/jobs/{quote(identifier, safe='')}")
                typer.echo(f"Job deleted: {identifier}")
                return
            if operation == "export":
                assert directory is not None
                payload = await _request(
                    client,
                    "POST",
                    f"api/jobs/{quote(identifier, safe='')}/export",
                    json={"directory": directory},
                )
                typer.echo(json.dumps(payload, ensure_ascii=False, allow_nan=False, indent=2))
                return
            if operation == "download":
                assert destination is not None
                path = (
                    f"api/jobs/{quote(identifier, safe='')}"
                    f"/tasks/{task_number}/artifacts/{artifact_number}"
                )
                await _download(client, path, destination)
                return
            if operation == "upload":
                assert files is not None
                await _upload(client, f"{provider_path}/uploads", files)
                return
            if operation in {"validate", "estimate", "credits"}:
                if operation == "credits":
                    payload = await _request(client, "GET", f"{provider_path}/credits")
                else:
                    assert config is not None
                    payload = await _request(
                        client,
                        "POST",
                        f"{provider_path}/jobs/{operation}",
                        json=_read_job(config),
                    )
                typer.echo(
                    f"valid: {payload['app_id']}"
                    if operation == "validate"
                    else json.dumps(payload, ensure_ascii=False, allow_nan=False, indent=2)
                )
                return
            if operation == "run":
                assert config is not None
                payload = _read_job(config)
                payload.update(
                    {
                        name: value
                        for name, value in (
                            ("iterations", iterations),
                            ("max_concurrency", max_concurrency),
                        )
                        if value is not None
                    }
                )
                accepted = await _request(client, "POST", f"{provider_path}/jobs", json=payload)
                identifier = accepted["id"]
                typer.echo(f"Job accepted: {identifier}", err=True)
                path = f"api/jobs/{quote(identifier, safe='')}"
                snapshot = await _request(client, "GET", path)
                while snapshot["status"] == "running":
                    await asyncio.sleep(POLL_INTERVAL)
                    snapshot = await _request(client, "GET", path)
            else:
                snapshot = await _request(
                    client, "POST", f"api/jobs/{quote(identifier, safe='')}/{operation}"
                )
                if operation == "retry":
                    path = f"api/jobs/{quote(identifier, safe='')}"
                    snapshot = await _request(client, "GET", path)
                    while snapshot["status"] == "running":
                        await asyncio.sleep(POLL_INTERVAL)
                        snapshot = await _request(client, "GET", path)
    except asyncio.CancelledError:
        if identifier:
            typer.echo(f"Stopped waiting. Job ID: {identifier}", err=True)
        raise
    except httpx.RequestError:
        typer.echo(f"Cannot connect to service at {address}. Start it with `gev serve`.", err=True)
        if identifier:
            typer.echo(f"Job ID: {identifier}", err=True)
        raise typer.Exit(1) from None
    except (ValueError, OSError, httpx.InvalidURL) as error:
        typer.echo(str(error), err=True)
        if operation == "delete" and isinstance(error, _ServiceError) and error.status_code == 409:
            typer.echo(
                f"Cancel the job with `gev {provider} cancel --job-id {identifier} "
                f"--server {address}`, "
                "then delete it, or wait for processing to finish before deleting it.",
                err=True,
            )
        raise typer.Exit(1) from None
    _report(snapshot, cancel=operation == "cancel")
