"""Recover provider results from typed references or existing jobs."""

import hashlib
import json
import sys
from pathlib import Path

import httpx

from gevanni_cli._output import job_destination, saved_filename, stdout_json, write_recovery
from gevanni_cli.client import _CLI_CONNECTION_ERRORS, Client, ServiceError, _ErrorBodyReadFailure

_DUPLICATE_GENERATION = (
    "The provider may have accepted the generation. Sending the job again may create "
    "a separate generation."
)


def _json_object(text: str, label: str) -> dict:
    try:
        value = json.loads(text)
    except ValueError:
        raise ValueError(f"{label} must be a JSON object") from None
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be a JSON object")
    return value


def _missing_reference(provider: str, reference: dict) -> list[str]:
    missing = []
    request_id = reference.get("request_id")
    if not isinstance(request_id, str) or not request_id.strip():
        missing.append("request_id")
    if provider in {"fal", "topaz"} and not reference.get("model"):
        missing.append("model")
    if provider == "litellm" and not (reference.get("deployment_id") or reference.get("model")):
        missing.append("deployment_id or model")
    return missing


def _missing_input(
    provider: str, missing: list[str], *, definitely_not_accepted: bool = False
) -> str:
    guidance = (
        f"The provider did not accept this generation. To submit the complete job, "
        f"use gev {provider} run -c JOB.json."
        if definitely_not_accepted
        else _DUPLICATE_GENERATION
    )
    return f"Missing recovery input: {', '.join(missing)}. {guidance}"


def _task_reference(task: dict) -> tuple[dict, dict]:
    reference = task.get("reference") or (task.get("provider_result") or {}).get("reference")
    attempts = task.get("attempts") or []
    if reference:
        request_id = reference.get("request_id")
        for attempt in reversed(attempts):
            if any(
                (event.get("reference") or {}).get("request_id") == request_id
                for event in attempt.get("events") or []
            ):
                return reference, attempt
        return reference, attempts[0] if len(attempts) == 1 else {}
    return next(
        (
            (event["reference"], attempt)
            for attempt in reversed(attempts)
            for event in reversed(attempt.get("events") or [])
            if event.get("reference")
        ),
        ({}, attempts[-1] if attempts else {}),
    )


def _task_origin(snapshot: dict, task: dict, attempt: dict) -> dict | None:
    attempt_id = attempt.get("id")
    if not isinstance(attempt_id, str) or not attempt_id.strip():
        return None
    origin = {
        "job_id": snapshot["id"],
        "task_number": task["number"],
        "attempt_id": attempt_id,
    }
    for record in (attempt, task, snapshot):
        for field in ("record", "client_metadata"):
            if field not in origin and isinstance(record.get(field), dict):
                origin[field] = record[field]
    submitted_job = snapshot.get("job") or {}
    if "client_metadata" not in origin and isinstance(submitted_job.get("client_metadata"), dict):
        origin["client_metadata"] = submitted_job["client_metadata"]
    return origin


def _definitely_not_accepted(task: dict, reference: dict) -> bool:
    if task.get("request_id") or reference.get("request_id"):
        return False
    if any(
        event.get("phase") in {"accepted", "submitted"} or event.get("reference")
        for attempt in task.get("attempts") or []
        for event in attempt.get("events") or []
    ):
        return False
    failure = task.get("error") or {}
    return (
        task.get("status") == "not_submitted"
        or failure.get("type") == "configuration"
        or failure.get("generation_not_accepted") is True
    )


def _already_written(destination: Path, task: dict, stored_task: dict) -> bool:
    expected = {
        artifact["number"]
        for artifact in task.get("artifacts") or []
        if not artifact.get("receipt")
    }
    saved = {
        artifact["number"]
        for artifact in stored_task.get("artifacts") or []
        if (name := saved_filename(artifact)) and (destination / name).is_file()
    }
    return bool(expected) and expected <= saved


async def _recover(
    client: Client,
    provider: str,
    reference: dict,
    destination: Path,
    *,
    snapshot: dict | None = None,
    task_number: int | None = None,
    origin: dict | None = None,
) -> int:
    label = f"Task {task_number}" if task_number is not None else "Provider result"
    try:
        outcome = await client.recover_result(provider, reference, origin=origin)
        status = outcome["result"]["status"]
        receipt = outcome["result"].get("receipt")
        if outcome["artifacts"] or receipt is not None:
            paths = await write_recovery(
                outcome, destination, client._download, snapshot=snapshot, task_number=task_number
            )
            for path in paths:
                print(path)
            if receipt is not None:
                print(stdout_json(receipt))
    except _CLI_CONNECTION_ERRORS:
        print(f"{label}: Could not retrieve the result from the backend.", file=sys.stderr)
        return 1
    except (OSError, ValueError, KeyError, TypeError, httpx.InvalidURL) as error:
        print(f"{label}: {error}", file=sys.stderr)
        return 1
    print(f"{label}: {status}", file=sys.stderr)
    return 0 if status == "completed" else 2


async def retry(
    client: Client,
    provider: str,
    *,
    job_id: str | None,
    job_record: Path | None,
    reference_text: str | None,
    task_number: int | None,
    out: Path,
) -> int:
    if reference_text is not None:
        reference = _json_object(reference_text, "--reference")
        if missing := _missing_reference(provider, reference):
            raise ValueError(_missing_input(provider, missing))
        checksum = hashlib.sha256(reference["request_id"].encode("utf-8")).hexdigest()
        return await _recover(client, provider, reference, out.expanduser() / f"request-{checksum}")

    if job_record is not None:
        job_record = job_record.expanduser()
        snapshot = _json_object(job_record.read_text(encoding="utf-8-sig"), "--job-record")
        destination = job_record.parent
    else:
        try:
            snapshot = await client.get_job(job_id)
        except ServiceError as error:
            if error.status_code != 404 or isinstance(error, _ErrorBodyReadFailure):
                raise
            raise ValueError(
                f"{error} Supply a saved job record with --job-record or a typed reference "
                f"with --reference. {_DUPLICATE_GENERATION}"
            ) from None
        if snapshot.get("id") != job_id:
            raise ValueError(
                "The backend returned a different job ID while looking up recovery input"
            )
        destination = job_destination(out, job_id)
    if not isinstance(snapshot.get("id"), str) or not snapshot["id"].strip():
        raise ValueError(_missing_input(provider, ["job_id"]))
    if snapshot.get("provider") not in (None, provider):
        raise ValueError("Select the provider named in the job record.")

    tasks = snapshot.get("tasks")
    if not isinstance(tasks, list) or not tasks:
        raise ValueError(_missing_input(provider, ["task record"]))
    if task_number is not None:
        tasks = [task for task in tasks if task.get("number") == task_number]
        if not tasks:
            raise ValueError(_missing_input(provider, [f"record for task {task_number}"]))
    else:
        local_record = destination / "job.json"
        if local_record == job_record:
            stored_tasks = tasks
        elif local_record.is_file():
            local = _json_object(local_record.read_text(encoding="utf-8-sig"), str(local_record))
            stored_tasks = local["tasks"] if local.get("id") == snapshot["id"] else []
        else:
            stored_tasks = []
        stored = {task["number"]: task for task in stored_tasks}
        tasks = [
            task
            for task in tasks
            if not _already_written(destination, task, stored.get(task["number"], {}))
        ]
        if not tasks:
            print("The job's artifacts are already saved.", file=sys.stderr)

    status = 0
    may_repeat_tasks = None
    for task in tasks:
        number = task["number"]
        if type(number) is not int or number < 1:
            raise ValueError("The job record must use positive task numbers")
        reference, attempt = _task_reference(task)
        missing = _missing_reference(provider, reference)
        if missing:
            not_accepted = _definitely_not_accepted(task, reference)
            message = _missing_input(provider, missing, definitely_not_accepted=not_accepted)
            if not_accepted and may_repeat_tasks is None:
                may_repeat_tasks = any(
                    not _definitely_not_accepted(other, _task_reference(other)[0])
                    for other in snapshot["tasks"]
                )
            if not_accepted and may_repeat_tasks:
                message += " Resubmitting reruns other tasks, including any that already completed."
            print(f"Task {number}: {message}", file=sys.stderr)
            status = 1
            continue
        result = await _recover(
            client,
            provider,
            reference,
            destination,
            snapshot=snapshot,
            task_number=number,
            origin=_task_origin(snapshot, task, attempt),
        )
        status = 1 if 1 in (status, result) else max(status, result)
    return status
