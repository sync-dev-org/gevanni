"""Translate public job data into the JSON and SSE representations."""

from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import asdict
from urllib.parse import quote

from starlette.exceptions import HTTPException
from starlette.responses import FileResponse, Response

from gevanni.server.contracts import JobFailure, JobSnapshot, ResultAcknowledgement, TaskSnapshot
from gevanni.server.rest import ArtifactFile, artifact_filename

ACTIVE_JOBS = {"queued", "pending", "accepted", "waiting", "running", "in_progress"}


def status_url(job_id: str) -> str:
    return f"/api/jobs/{quote(job_id, safe='')}"


def artifact_payload(acknowledgement: ResultAcknowledgement | None) -> list[dict]:
    if acknowledgement is None:
        return []
    return [
        {
            **asdict(artifact),
            "url": acknowledgement.artifact_refs[index] if acknowledgement.artifact_refs else None,
        }
        for index, artifact in enumerate(acknowledgement.artifacts)
    ]


def _failure(failure: JobFailure | None) -> dict | None:
    if failure is None:
        return None
    return {"type": failure.kind, **failure.details, "kind": failure.kind}


def _task(task: TaskSnapshot, job_id: str) -> dict:
    events = [asdict(event) for event in task.events]
    events_by_attempt: dict[str, list[dict]] = {}
    for event in events:
        events_by_attempt.setdefault(event["identity"]["attempt_id"], []).append(event)

    result = asdict(task.result) if task.result is not None else None
    reference = result["reference"] if result is not None else None
    if reference is None:
        reference = next(
            (event["reference"] for event in reversed(events) if event["reference"]), None
        )
    if reference is None and task.reference is not None:
        reference = asdict(task.reference)
    cancellation = task.cancellation
    artifacts = artifact_payload(task.acknowledgement)
    for artifact in artifacts:
        artifact["filename"] = artifact_filename(
            f"{job_id}-{task.number}-{artifact['number']}",
            artifact["mime_type"],
            artifact["extension_hint"],
        )
    if result is not None and result["receipt"] is not None:
        artifacts.append({"number": len(artifacts) + 1, "receipt": result["receipt"]})
    return {
        "number": task.number,
        "label": task.label,
        "parameters": task.parameters,
        "input_files": list(task.input_files),
        "seed": task.seed,
        "status": task.status,
        "attempts": [
            {"id": attempt_id, "events": attempt_events}
            for attempt_id, attempt_events in events_by_attempt.items()
        ],
        "request_id": reference["request_id"] if reference else None,
        "reference": reference,
        "provider_result": result,
        "artifacts": artifacts,
        "helper_warnings": [
            {"message": warning.message}
            for warning in (task.acknowledgement.warnings if task.acknowledgement else ())
        ],
        "error": _failure(task.failure),
        "cancellation": {"status": cancellation.status, "error": _failure(cancellation.failure)}
        if cancellation is not None
        else None,
    }


def job_payload(snapshot: JobSnapshot) -> dict:
    return {
        "id": snapshot.job_id,
        "provider": snapshot.provider,
        "status": snapshot.status,
        "accepted_at": snapshot.accepted_at,
        "status_url": status_url(snapshot.job_id),
        "job": snapshot.job or {"app_id": snapshot.app_id},
        "tasks": [_task(task, snapshot.job_id) for task in snapshot.tasks],
    }


class ArtifactResponse(Response):
    """Retain the file lease through range handling, disconnect and send errors."""

    def __init__(
        self,
        lease: Callable[[], AbstractContextManager[ArtifactFile]],
        *,
        filename: str | None = None,
    ):
        super().__init__()
        self.lease = lease
        self.filename = filename

    async def __call__(self, scope, receive, send):
        try:
            with self.lease() as artifact:
                response = FileResponse(
                    artifact.path,
                    media_type=artifact.mime_type or "application/octet-stream",
                    filename=self.filename or artifact.filename,
                    content_disposition_type="inline",
                )
                if "http.response.pathsend" in scope.get("extensions", {}):
                    # Keep the lease until the bytes have been read by FileResponse.
                    extensions = dict(scope["extensions"])
                    del extensions["http.response.pathsend"]
                    scope = {**scope, "extensions": extensions}
                await response(scope, receive, send)
        except FileNotFoundError:
            raise HTTPException(404, "Artifact bytes not found") from None
