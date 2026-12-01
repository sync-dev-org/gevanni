"""CLI operations over the service's HTTP API."""

import json
import mimetypes
import os
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
import typer

DEFAULT_SERVER = "http://127.0.0.1:8000"
POLL_INTERVAL = 0.1


def _error_message(error: dict[str, Any]) -> str:
    if error.get("type") == "accepted_interaction" and error.get("cause"):
        return _error_message(error["cause"])
    if "issues" in error:
        return "\n".join(
            f"{'.'.join(map(str, issue['location']))}: {issue['message']}"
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


def _request(client: httpx.Client, method: str, path: str, **kwargs) -> dict[str, Any]:
    response = client.request(method, path, **kwargs)
    if response.is_error:
        message = f"Service request failed (HTTP {response.status_code})"
        try:
            error = response.json().get("error")
            if isinstance(error, dict):
                message += f": {_error_message(error)}"
        except (ValueError, AttributeError):
            pass
        raise ValueError(message)
    return response.json()


def _read_job(config: Path) -> dict[str, Any]:
    if config.suffix.lower() in {".yaml", ".yml"}:
        raise ValueError("Use a JSON job file (.json); YAML jobs are not supported")
    with config.open(encoding="utf-8") as source:
        payload = json.load(source)
    if not isinstance(payload, dict):
        raise ValueError("The job must be a JSON object")
    return payload


def _upload(client: httpx.Client, path: str, files: list[Path]) -> None:
    failed = False
    for file in files:
        try:
            with file.expanduser().open("rb") as source:
                payload = _request(
                    client,
                    "POST",
                    path,
                    files={"file": (file.name, source, mimetypes.guess_type(file.name)[0])},
                )
            typer.echo(f"{file}\t{payload['url']}")
        except (ValueError, OSError) as error:
            failed = True
            typer.echo(f"{file}: {error}", err=True)
    if failed:
        raise typer.Exit(1)


def _result_payload(
    result: dict[str, Any] | None, *, cancel: bool = False, pending: bool = False
) -> dict[str, Any]:
    if result is None:
        return {
            "request_id": None,
            "status": "in_progress" if pending else "failed",
            **({} if cancel else {"takes": []}),
        }
    payload = {"request_id": result["request_id"], "status": result["status"]}
    if not cancel:
        payload["takes"] = (
            [
                {
                    "take": result["take"],
                    "request_id": result["request_id"],
                    "batches": [
                        {"batch": number, "file_path": artifact["path"]}
                        for number, artifact in enumerate(result["artifacts"], start=1)
                    ],
                }
            ]
            if result.get("take") is not None
            else []
        )
    if result.get("receipt") is not None:
        payload["receipt"] = {
            "destination": result["receipt"]["destination"],
            "metadata": result["receipt"]["metadata"],
            "file_path": result["receipt"]["path"],
        }
    return payload


def _output(snapshot: dict[str, Any], *, cancel: bool) -> dict[str, Any]:
    generations = snapshot["generations"]
    pending = snapshot["status"] == "running" and not snapshot.get("error")
    if snapshot["job"].get("matrix_axes") is not None:
        return {
            "id": snapshot["id"],
            "matrix": True,
            "status": "completed"
            if snapshot["status"] == "completed"
            else "in_progress"
            if snapshot["status"] == "running"
            else "failed",
            "cells": [
                {
                    "cell": generation["cell"],
                    "coords": generation["coords"],
                    **_result_payload(
                        generation["result"],
                        cancel=cancel,
                        pending=pending and not generation.get("error"),
                    ),
                }
                for generation in generations
                if not generation["skipped"]
            ],
            "skipped_cells": [
                {"cell": generation["cell"], "take": generation["take"]}
                for generation in generations
                if generation["skipped"]
            ],
        }
    results = [
        _result_payload(generation["result"], cancel=cancel)
        if generation["result"] is not None
        else None
        for generation in generations
    ]
    return {
        "id": snapshot["id"],
        **(
            results[0]
            or _result_payload(
                None, cancel=cancel, pending=pending and not generations[0].get("error")
            )
            if len(results) == 1
            else {"results": results}
        ),
    }


def _report(snapshot: dict[str, Any], *, cancel: bool) -> None:
    typer.echo(
        json.dumps(_output(snapshot, cancel=cancel), ensure_ascii=False, allow_nan=False, indent=2)
    )
    failed = False
    if snapshot.get("error"):
        typer.echo(_error_message(snapshot["error"]), err=True)
        failed = True
    for generation in snapshot["generations"]:
        number = generation["cell"] or generation["iteration"]
        label = f"Cell {number}" if generation["cell"] else f"Generation {number}"
        error = generation.get("error")
        if cancel and generation.get("cancellation"):
            error = generation["cancellation"].get("error") or error
        if error:
            typer.echo(f"{label}: {_error_message(error)}", err=True)
            failed = True
        for warning in generation["helper_warnings"]:
            typer.echo(f"{warning['path']}: {warning['message']}", err=True)
    if failed:
        raise typer.Exit(1)
    successful = (
        {"cancelled", "completed", "not_submitted"} if cancel else {"completed", "in_progress"}
    )
    if any(
        not generation["skipped"]
        and (generation["result"] is None or generation["result"]["status"] not in successful)
        for generation in snapshot["generations"]
    ):
        raise typer.Exit(2)


def command(
    provider: str,
    operation: str,
    *,
    server: str | None,
    config: Path | None = None,
    job_id: str | None = None,
    iterations: int | None = None,
    max_concurrency: int | None = None,
    files: list[Path] | None = None,
) -> None:
    address = server if server is not None else os.environ.get("GEVANNI_SERVER_URL", DEFAULT_SERVER)
    identifier = job_id
    try:
        if operation in {"fetch", "cancel"} and not identifier:
            raise ValueError("The job ID must not be empty")
        # Fetch and cancellation can wait for service capacity and provider work.
        with httpx.Client(
            base_url=address.rstrip("/") + "/", timeout=httpx.Timeout(None, connect=5)
        ) as client:
            provider_path = f"api/providers/{quote(provider, safe='')}"
            if operation == "upload":
                assert files is not None
                _upload(client, f"{provider_path}/uploads", files)
                return
            if operation in {"validate", "estimate", "credits"}:
                if operation == "credits":
                    payload = _request(client, "GET", f"{provider_path}/credits")
                else:
                    assert config is not None
                    payload = _request(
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
                accepted = _request(client, "POST", f"{provider_path}/jobs", json=payload)
                identifier = accepted["id"]
                typer.echo(f"Job accepted: {identifier}", err=True)
                path = f"api/jobs/{quote(identifier, safe='')}"
                snapshot = _request(client, "GET", path)
                while snapshot["status"] == "running":
                    time.sleep(POLL_INTERVAL)
                    snapshot = _request(client, "GET", path)
            else:
                snapshot = _request(
                    client, "POST", f"api/jobs/{quote(identifier, safe='')}/{operation}"
                )
    except KeyboardInterrupt:
        if identifier:
            typer.echo(f"Stopped waiting. Job ID: {identifier}", err=True)
        raise typer.Exit(130) from None
    except httpx.RequestError:
        typer.echo(f"Cannot connect to service at {address}. Start it with `gev serve`.", err=True)
        if identifier:
            typer.echo(f"Job ID: {identifier}", err=True)
        raise typer.Exit(1) from None
    except (ValueError, OSError, httpx.InvalidURL) as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from None
    _report(snapshot, cancel=operation == "cancel")
