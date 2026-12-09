"""Decide task changes from the latest committed facts, without holding I/O open."""

import copy
from dataclasses import asdict

from gevanni.core import InteractionReference

CONFIRMED_FAILURE = {"failed", "rejected", "incomplete", "cancelled"}


def completion_time(task):
    result = task["provider_result"]
    return (
        result["metadata"].get("completed_at")
        if result and result["status"] == "completed"
        else None
    )


def task_snapshot(task):
    value = copy.deepcopy(task)
    value["completed_at"] = completion_time(task)
    trial = value["attempts"][-1] if value["attempts"] else None
    value["provider_result"] = result_snapshot(value["provider_result"], trial)
    if value["cancellation"]:
        value["cancellation"]["result"] = result_snapshot(value["cancellation"]["result"], trial)
    for attempt in value["attempts"]:
        if attempt.get("cancellation"):
            reply = attempt["cancellation"]
            reply["result"] = result_snapshot(reply["result"], attempt)
    return value


def result_snapshot(result, attempt):
    if result is None:
        return None
    reference = attempt["reference"] if attempt else None
    reference = copy.deepcopy(reference) if reference else asdict(InteractionReference(None))
    return {**result, "reference": reference, "request_id": reference["request_id"]}


def collect_result(attempt, result, *, submitted_at=None):
    """Collect acceptance even when this observation cannot replace the generation state."""
    if result is None:
        return None
    reference = result.get("reference")
    if attempt is not None and reference and reference["request_id"] is not None:
        attempt["reference"] = copy.deepcopy(reference)
    if attempt is not None and attempt["submitted_at"] is None and submitted_at is not None:
        # This is when submission was confirmed; an existing notice timestamp wins.
        attempt["submitted_at"] = submitted_at
    return {k: copy.deepcopy(v) for k, v in result.items() if k not in {"reference", "request_id"}}


def task_operation(task, *, retry_failed=False, recover=False):
    if task["status"] == "completed" or recover and task["status"] in CONFIRMED_FAILURE:
        return "skip"
    result = task["provider_result"]
    attempt = task["attempts"][-1] if task["attempts"] else None
    reference = attempt["reference"] if attempt else None
    completed = result and result["status"] == "completed"
    if retry_failed and (
        unrecoverable_failure(task)
        or not completed
        and ((result and result["status"] in CONFIRMED_FAILURE) or confirmed_cancel(task))
    ):
        return "send"
    return (
        "fetch"
        if reference and reference.get("request_id") and reference.get("can_fetch", True)
        else "send"
    )


def unrecoverable_failure(task):
    error = task["error"] or {}
    cause = error.get("cause") or {}
    return (
        error.get("type") == "accepted_interaction"
        and cause.get("type") == "api_error"
        and cause.get("retryable") is False
    )


def confirmed_cancel(task):
    reply = task["cancellation"]
    return bool(reply and reply["result"] and reply["result"]["status"] == "cancelled")


def apply_generation(task, payload, *, notice=False):
    """Keep completed generation facts and the first completion time of this attempt."""
    previous = task["provider_result"]
    if task["status"] == "completed":
        return False
    if previous and (
        previous["status"] == "completed"
        and payload["status"] != "completed"
        or previous["status"] in CONFIRMED_FAILURE
        and payload["status"] not in CONFIRMED_FAILURE | {"completed"}
    ):
        return False
    payload = copy.deepcopy(payload)
    metadata = {**(previous["metadata"] if previous else {}), **payload["metadata"]}
    adopted = completion_time(task)
    if payload["status"] == "completed" and adopted:
        metadata["completed_at"] = adopted
    elif notice or payload["status"] != "completed":
        metadata.pop("completed_at", None)
    payload["metadata"] = metadata
    task["provider_result"] = payload
    if not notice:
        task["error"] = None
        if payload["status"] == "completed":
            task["status"] = "running"
        elif confirmed_cancel(task):
            task["status"] = "cancelled"
        else:
            task["status"] = payload["status"]
    return True


def apply_task_change(job, number, operation, value, *, attempt=None, sent_at=None):
    """Apply the small set of job/task facts; SQLite publication belongs to JobStore.change."""
    if operation == "cancel_request":
        job["cancel_requested"] = value
        return True
    task = job["tasks"][number - 1]
    task.pop("completed_at", None)
    current = len(task["attempts"])
    if attempt is not None and attempt != current:
        if operation in {"cancellation", "replacement_cancellation"} and 0 < attempt <= current:
            trial = task["attempts"][attempt - 1]
            trial["cancellation"] = {
                **copy.deepcopy(value),
                "result": collect_result(trial, value["result"]),
            }
        return False
    trial = task["attempts"][-1] if current else None
    if operation == "begin":
        if task["status"] == "completed":
            return False
        if job["cancel_requested"]:
            if not task["attempts"]:
                task["status"] = "not_submitted"
            return False
        if current and task["cancellation"] is not None:
            task["attempts"][-1]["cancellation"] = task["cancellation"]
        task.update(
            provider_result=None,
            error=None,
            cancellation=None,
            status="running",
            helper_warnings=[],
        )
        task["attempts"].append(copy.deepcopy(value))
        return True
    if operation in {"cancellation", "replacement_cancellation"}:
        value = {**copy.deepcopy(value), "result": collect_result(trial, value["result"])}
        if operation == "replacement_cancellation":
            task["attempts"][current - 1]["cancellation"] = copy.deepcopy(value)
            return True
        task["cancellation"] = copy.deepcopy(value)
        if (
            task["status"] != "completed"
            and not (task["provider_result"] and task["provider_result"]["status"] == "completed")
            and confirmed_cancel(task)
        ):
            task["status"] = "cancelled"
        return True
    if operation == "unsent":
        if not current and job["cancel_requested"]:
            task["status"] = "not_submitted"
        return True
    if operation == "notice":
        result = collect_result(
            trial,
            value["result"],
            submitted_at=value["submitted_at"] if value["kind"] == "submitted" else None,
        )
        apply_generation(task, result, notice=True)
        return True
    if operation == "result":
        result = collect_result(trial, value, submitted_at=sent_at)
        return apply_generation(task, result)
    if operation == "failure" and value.get("result"):
        value = {**value, "result": collect_result(trial, value["result"], submitted_at=sent_at)}
    if task["status"] == "completed":
        return False
    if operation == "failure":
        if value.get("result"):
            apply_generation(task, value["result"])
        task["status"] = value["status"]
        if confirmed_cancel(task) and not (
            task["provider_result"] and task["provider_result"]["status"] == "completed"
        ):
            task["status"] = "cancelled"
        task["error"] = copy.deepcopy(value["error"])
        return True
    if operation == "stored":
        if not task["provider_result"] or task["provider_result"]["status"] != "completed":
            return False
        task.update(
            status="completed",
            artifacts=copy.deepcopy(value["artifacts"]),
            error=None,
            helper_warnings=copy.deepcopy(value.get("warnings", [])),
        )
        return True
    raise ValueError(f"Unknown task record operation: {operation}")
