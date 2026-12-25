"""Recovery reads existing provider results and preserves the job's local files."""

import asyncio
import errno
import hashlib
import io
import json
import os
import shutil
import sys

import httpx
import pytest
from test_client import invoke_backend

REFERENCE = {"request_id": "réquest-2", "model": "sample/image", "can_cancel": False}
ARTIFACT = b"recovered artifact"
RESULT = {
    "status": "completed",
    "request_id": REFERENCE["request_id"],
    "reference": {**REFERENCE, "status_url": "https://provider.example/status"},
    "provider_status": "COMPLETED",
    "metadata": {"seed": 42, "custom": ["provider metadata"]},
    "receipt": None,
}
RECOVERY = {
    "result": RESULT,
    "artifacts": [
        {
            "number": 1,
            "url": "/api/artifacts/result-1",
            "mime_type": "application/octet-stream",
            "extension_hint": "glb",
        }
    ],
}
JOB_ID = "accepted-job"
ORIGIN = {
    "job_id": JOB_ID,
    "task_number": 2,
    "attempt_id": "attempt-2",
    "record": {"app_id": "sample/image", "parameters": {"seed": 8}},
    "client_metadata": {"destination": {"album": 12}},
}


def job_record():
    return {
        "id": JOB_ID,
        "provider": "sample",
        "status": "partial_failure",
        "job": {"app_id": "sample/image", "parameters": {"prompt": "original job"}},
        "client_metadata": ORIGIN["client_metadata"],
        "tasks": [
            {
                "number": 1,
                "reference": {**REFERENCE, "request_id": "request-1"},
                "artifacts": [{"number": 1, "filename": "1-1.png", "sha256": "existing"}],
            },
            {
                "number": 2,
                "status": "failed",
                "parameters": {"seed": 8},
                "attempts": [{"id": "attempt-2", "events": [{"phase": "accepted"}]}],
                "reference": REFERENCE,
                "record": ORIGIN["record"],
                "artifacts": [],
            },
        ],
        "custom": {"preserved": ["keep this"]},
    }


class RecoveryBackend:
    def __init__(self, snapshot=None, recovery=RECOVERY):
        self.snapshot = snapshot
        self.recovery = recovery
        self.calls = []

    def __call__(self, request):
        body = json.loads(request.content) if request.content else None
        self.calls.append(
            (request.method, str(request.url), request.headers.get("authorization"), body)
        )
        match request.method, request.url.path:
            case "GET", "/api/jobs/accepted-job" if self.snapshot is not None:
                return httpx.Response(200, json=self.snapshot)
            case "POST", "/api/providers/sample/recover":
                return httpx.Response(200, json=self.recovery)
            case "POST", "/api/providers/sample/cancel":
                return httpx.Response(200, json={"result": {**RESULT, "status": "cancelled"}})
            case "GET", "/api/artifacts/result-1":
                return httpx.Response(200, content=ARTIFACT)
            case _:
                pytest.fail(f"Unexpected request: {request.method} {request.url.path}")


@pytest.mark.req("SP-GEVANNI-45")
@pytest.mark.req("SP-GEVANNI-188")
def test_retry_saves_partial_output_once_from_a_record_without_artifacts(tmp_path, monkeypatch):
    """Recovery adds the returned bytes to the old record and skips the saved file on retry."""
    record = job_record()
    record["tasks"][1]["status"] = "incomplete"
    (tmp_path / "1-1.png").write_bytes(b"already saved")
    path = tmp_path / "job.json"
    path.write_text(json.dumps(record), encoding="utf-8")
    backend = RecoveryBackend(recovery={**RECOVERY, "result": {**RESULT, "status": "incomplete"}})
    invoke = invoke_backend(monkeypatch, backend)
    args = ["sample", "retry", "--job-record", str(path), "--server", "https://backend.example"]

    assert invoke(args) == 2
    saved = tmp_path / "2-1.glb"
    assert saved.read_bytes() == ARTIFACT
    (entry,) = json.loads(path.read_bytes())["tasks"][1]["artifacts"]
    assert entry["filename"] == saved.name
    assert entry["sha256"] == hashlib.sha256(ARTIFACT).hexdigest()
    before = saved.stat()
    assert invoke(args) == 0
    assert saved.read_bytes() == ARTIFACT
    assert saved.stat().st_mtime_ns == before.st_mtime_ns
    assert [call[0] for call in backend.calls] == ["POST", "GET"]


@pytest.mark.req("SP-GEVANNI-199")
@pytest.mark.req("SP-GEVANNI-201")
@pytest.mark.parametrize("status_received", [False, True])
def test_retry_reports_a_lost_response_after_one_recovery_post(
    tmp_path, monkeypatch, capsys, status_received
):
    """A lost response to provider recovery reports the failed retrieval and exits with code 1."""
    calls = []

    class InterruptedRejection(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b'{"error":'
            raise httpx.RemoteProtocolError("recovery response lost")

    def respond(request):
        calls.append((request.method, request.url.path))
        if status_received:
            return httpx.Response(409, stream=InterruptedRejection())
        raise httpx.ReadError("recovery response lost")

    invoke = invoke_backend(monkeypatch, respond)
    assert (
        invoke(
            [
                "sample",
                "retry",
                "--reference",
                json.dumps(REFERENCE),
                "--out",
                str(tmp_path),
                "--server",
                "http://127.0.0.1",
            ]
        )
        == 1
    )
    assert calls == [("POST", "/api/providers/sample/recover")]
    error = capsys.readouterr().err
    assert "Provider result: Could not retrieve the result from the backend." in error
    assert "response lost" not in error
    assert not list(tmp_path.iterdir())


@pytest.mark.req("SP-GEVANNI-199")
@pytest.mark.req("SP-GEVANNI-201")
def test_retry_reports_a_connection_failure_if_job_lookup_is_cut_off(tmp_path, monkeypatch, capsys):
    """A cut-off job lookup identifies the job and exits before sending a recovery POST."""
    calls = []

    class InterruptedRejection(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b'{"error":'
            raise httpx.RemoteProtocolError("incomplete response body")

    def respond(request):
        calls.append((request.method, request.url.path))
        return httpx.Response(404, stream=InterruptedRejection())

    invoke = invoke_backend(monkeypatch, respond)
    assert (
        invoke(
            [
                "sample",
                "retry",
                "--job-id",
                JOB_ID,
                "--out",
                str(tmp_path),
                "--server",
                "http://127.0.0.1",
            ]
        )
        == 1
    )
    assert calls == [("GET", f"/api/jobs/{JOB_ID}")]
    error = capsys.readouterr().err
    assert f"Job ID: {JOB_ID}" in error and "Cannot connect to the backend" in error
    assert "Supply a saved job record" not in error


@pytest.mark.req("SP-GEVANNI-174")
@pytest.mark.req("SP-GEVANNI-176")
@pytest.mark.req("SP-GEVANNI-198")
def test_an_alternate_command_uses_public_client_for_recovery_and_typed_cancel():
    """The public client passes the configured URL, Bearer key and typed JSON to both routes."""
    from gevanni_cli import Client

    backend = RecoveryBackend()

    async def alternate_command():
        async with Client(
            "https://backend.example", api_key="test-key", transport=httpx.MockTransport(backend)
        ) as client:
            assert await client.recover_result("sample", REFERENCE, origin=ORIGIN) == RECOVERY
            cancelled = await client.cancel_request("sample", REFERENCE)
            assert cancelled["result"]["status"] == "cancelled"

    asyncio.run(alternate_command())
    assert backend.calls == [
        (
            "POST",
            "https://backend.example/api/providers/sample/recover",
            "Bearer test-key",
            {"reference": REFERENCE, "origin": ORIGIN},
        ),
        (
            "POST",
            "https://backend.example/api/providers/sample/cancel",
            "Bearer test-key",
            {"reference": REFERENCE},
        ),
    ]


@pytest.mark.req("SP-GEVANNI-45")
@pytest.mark.req("SP-GEVANNI-188")
@pytest.mark.req("SP-GEVANNI-192")
@pytest.mark.req("SP-GEVANNI-197")
@pytest.mark.req("SP-GEVANNI-199")
@pytest.mark.req("SP-GEVANNI-224")
@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig"])
def test_retry_uses_same_typed_recovery_and_preserves_both_outputs(
    tmp_path, monkeypatch, capsys, encoding
):
    """Saved inputs with or without a BOM recover the same generation as direct inputs."""
    backend = RecoveryBackend()
    invoke = invoke_backend(monkeypatch, backend)
    monkeypatch.setenv("GEVANNI_SERVER_URL", "https://backend.example")
    monkeypatch.chdir(tmp_path)

    saved = tmp_path / "other-directory" / JOB_ID
    saved.mkdir(parents=True)
    record_file = saved / "job.json"
    original_record = job_record()
    record_file.write_text(json.dumps(original_record), encoding=encoding)
    original = saved / "1-1.png"
    original.write_bytes(b"original bytes")

    from_record = ["sample", "retry", "--job-record", str(record_file)]
    direct = ["sample", "retry", "--reference", json.dumps(REFERENCE), "--out", "exports"]
    assert invoke(from_record) == 0
    assert "Task 2" in capsys.readouterr().err
    assert invoke(direct) == 0

    checksum = hashlib.sha256(ARTIFACT).hexdigest()
    saved_output = saved / "2-1.glb"
    assert saved_output.read_bytes() == ARTIFACT
    assert original.read_bytes() == b"original bytes"
    original_record["tasks"][1]["artifacts"] = [
        {"number": 1, "filename": "2-1.glb", "sha256": checksum}
    ]
    assert json.loads(record_file.read_text(encoding="utf-8")) == original_record

    request_hash = hashlib.sha256(REFERENCE["request_id"].encode("utf-8")).hexdigest()
    direct_directory = tmp_path / "exports" / f"request-{request_hash}"
    (direct_output,) = direct_directory.glob("*.glb")
    assert direct_output.read_bytes() == ARTIFACT
    assert json.loads((direct_directory / "result.json").read_bytes()) == RESULT

    written_times = [path.stat().st_mtime_ns for path in (original, saved_output, direct_output)]
    assert invoke([*from_record, "--task", "2"]) == 0
    assert invoke(direct) == 0
    assert written_times == [
        path.stat().st_mtime_ns for path in (original, saved_output, direct_output)
    ]
    assert json.loads(record_file.read_bytes()) == original_record

    posts = [call for call in backend.calls if call[0] == "POST"]
    assert [(url, auth, body) for _, url, auth, body in posts] == [
        ("https://backend.example/api/providers/sample/recover", None, body)
        for body in [
            {"reference": REFERENCE, "origin": ORIGIN},
            {"reference": REFERENCE},
            {"reference": REFERENCE, "origin": ORIGIN},
            {"reference": REFERENCE},
        ]
    ]


@pytest.mark.req("SP-GEVANNI-188")
@pytest.mark.req("SP-GEVANNI-199")
def test_retry_reads_live_job_and_creates_missing_local_record(tmp_path, monkeypatch):
    """A live job ID can recover a selected task and create its missing local job.json."""
    snapshot = job_record()
    snapshot.pop("client_metadata")
    snapshot["tasks"][1].pop("record")
    # Cached URLs in the server snapshot cannot establish that the CLI wrote a local file.
    snapshot["tasks"][0]["artifacts"] = [{"number": 1, "url": "/api/artifacts/previous"}]
    backend = RecoveryBackend(snapshot)
    invoke = invoke_backend(monkeypatch, backend)
    assert (
        invoke(
            [
                "sample",
                "retry",
                "--job-id",
                JOB_ID,
                "--task",
                "2",
                "--out",
                str(tmp_path),
                "--server",
                "https://backend.example",
            ]
        )
        == 0
    )
    directory = tmp_path / JOB_ID
    assert (directory / "2-1.glb").read_bytes() == ARTIFACT
    record = json.loads((directory / "job.json").read_bytes())
    assert record["job"] == snapshot["job"]
    assert record["tasks"][1]["artifacts"][0]["sha256"] == hashlib.sha256(ARTIFACT).hexdigest()
    assert backend.calls[1][3] == {
        "reference": REFERENCE,
        "origin": {"job_id": JOB_ID, "task_number": 2, "attempt_id": "attempt-2"},
    }


@pytest.mark.req("SP-GEVANNI-199")
@pytest.mark.req("SP-GEVANNI-230")
@pytest.mark.parametrize(
    ("status", "error", "events", "unsubmitted"),
    [
        ("failed", None, [{"phase": "started"}], False),
        ("failed", {"type": "configuration"}, [{"phase": "started"}], True),
        ("failed", {"type": "api_error"}, [{"phase": "started"}], False),
        (
            "failed",
            {"type": "api_error", "generation_not_accepted": True},
            [{"phase": "started"}],
            True,
        ),
        ("not_submitted", None, [], True),
        ("not_submitted", None, [{"phase": "accepted"}], False),
        ("not_submitted", None, [{"phase": "submitted"}], False),
    ],
)
def test_retry_only_suggests_resubmission_for_proven_non_acceptance(
    tmp_path, monkeypatch, capsys, status, error, events, unsubmitted
):
    """Missing references distinguish confirmed non-submission from unknown acceptance."""
    record = job_record()
    record["tasks"][1].update(
        reference=None,
        status=status,
        error=error,
        attempts=[{"id": "attempt-2", "events": events}],
    )
    path = tmp_path / "job.json"
    path.write_text(json.dumps(record), encoding="utf-8")
    backend = RecoveryBackend()
    invoke = invoke_backend(monkeypatch, backend)
    assert (
        invoke(
            [
                "sample",
                "retry",
                "--job-record",
                str(path),
                "--task",
                "2",
                "--server",
                "https://backend.example",
            ]
        )
        != 0
    )
    message = capsys.readouterr().err.lower()
    assert "request_id" in message
    assert ("run -c" in message) == unsubmitted
    warns_about_duplicate = "may have accepted" in message and "separate generation" in message
    assert warns_about_duplicate == (not unsubmitted)
    assert backend.calls == []


@pytest.mark.req("SP-GEVANNI-199")
@pytest.mark.parametrize("scenario", ["completed", "all-unaccepted", "single", "unknown"])
def test_retry_warns_when_resubmission_can_repeat_other_tasks(
    tmp_path, monkeypatch, capsys, scenario
):
    """Whole-job guidance warns about repeating completed tasks without submitting the job."""
    record = job_record()
    completed, failed = record["tasks"]
    completed["status"] = "completed"
    failed.update(reference=None, attempts=[], error={"generation_not_accepted": True})
    if scenario == "all-unaccepted":
        record["tasks"][0] = {"number": 1, "status": "not_submitted"}
    elif scenario == "single":
        record["tasks"] = [failed]
    elif scenario == "unknown":
        failed["error"] = {"type": "api_error"}
    path = tmp_path / "job.json"
    path.write_text(json.dumps(record), encoding="utf-8")
    backend = RecoveryBackend()
    invoke = invoke_backend(monkeypatch, backend)
    args = ["sample", "retry", "--job-record", str(path), "--task", "2"]
    assert invoke([*args, "--server", "https://backend.example"]) == 1
    message = capsys.readouterr().err.lower()
    assert ("use gev sample run -c job.json" in message) == (scenario != "unknown")
    assert ("may have accepted" in message) == (scenario == "unknown")
    assert ("reruns other tasks" in message) == (scenario == "completed")
    if scenario == "completed":
        assert "already completed" in message
    assert backend.calls == []


@pytest.mark.req("SP-GEVANNI-199")
def test_retry_reports_missing_provider_field_in_a_direct_reference(monkeypatch, capsys):
    """An ID without the fal model identifies the missing field and warns about a separate run."""
    backend = RecoveryBackend()
    invoke = invoke_backend(monkeypatch, backend)
    assert (
        invoke(
            [
                "fal",
                "retry",
                "--reference",
                '{"request_id":"fal-1"}',
                "--server",
                "https://backend.example",
            ]
        )
        != 0
    )
    message = capsys.readouterr().err.lower()
    assert "model" in message
    assert "may have accepted" in message and "separate generation" in message
    assert "run -c" not in message
    assert backend.calls == []


@pytest.mark.req("SP-GEVANNI-188")
@pytest.mark.parametrize("recorded", [False, True])
def test_recovery_keeps_a_conflicting_file_and_the_existing_record(
    tmp_path, monkeypatch, capsys, recorded
):
    """A recovery cannot replace different bytes or change the job record for that file."""
    path = tmp_path / "job.json"
    record = job_record()
    if recorded:
        saved = {"number": 1, "filename": "2-1.glb", "sha256": hashlib.sha256(b"saved").hexdigest()}
        record["tasks"][1]["artifacts"] = [saved]
    path.write_text(json.dumps(record), encoding="utf-8")
    previous_record = path.read_bytes()
    occupied = tmp_path / "2-1.glb"
    occupied.write_bytes(b"local changes")
    invoke = invoke_backend(monkeypatch, RecoveryBackend())
    assert (
        invoke(
            [
                "sample",
                "retry",
                "--job-record",
                str(path),
                "--task",
                "2",
                "--server",
                "https://backend.example",
            ]
        )
        == 1
    )
    assert "2-1.glb" in capsys.readouterr().err
    assert occupied.read_bytes() == b"local changes"
    assert path.read_bytes() == previous_record


@pytest.mark.req("SP-GEVANNI-188")
def test_retry_restores_a_missing_file_and_keeps_the_saved_ones(tmp_path, monkeypatch):
    """A recovered file takes its recorded name and updates only its own checksum."""

    def saved(number, contents):
        # The recovery response alone would name this format .bin.
        return {
            "number": number,
            "filename": f"2-{number}.wav",
            "mime_type": "audio/wav",
            "sha256": hashlib.sha256(contents).hexdigest(),
        }

    record = job_record()
    kept = b"bytes with an embedded record"
    record["tasks"][1]["artifacts"] = [saved(1, b"lost bytes"), saved(2, kept)]
    path = tmp_path / "job.json"
    path.write_text(json.dumps(record), encoding="utf-8")
    (tmp_path / "1-1.png").write_bytes(b"original bytes")
    (tmp_path / "2-2.wav").write_bytes(kept)
    artifacts = [
        {"number": number, "url": "/api/artifacts/result-1", "mime_type": "audio/wav"}
        for number in (1, 2)
    ]
    invoke = invoke_backend(
        monkeypatch, RecoveryBackend(recovery={**RECOVERY, "artifacts": artifacts})
    )
    args = ["sample", "retry", "--job-record", str(path), "--server", "https://backend.example"]
    assert invoke(args) == 0

    files = {file.name: file.read_bytes() for file in tmp_path.iterdir() if file != path}
    assert files == {"1-1.png": b"original bytes", "2-1.wav": ARTIFACT, "2-2.wav": kept}
    record["tasks"][1]["artifacts"][0]["sha256"] = hashlib.sha256(ARTIFACT).hexdigest()
    assert json.loads(path.read_bytes()) == record


@pytest.mark.req("SP-GEVANNI-188")
@pytest.mark.parametrize("local_record", [None, {"id": JOB_ID, "tasks": []}])
def test_retrying_tasks_one_at_a_time_records_only_the_written_files(
    tmp_path, monkeypatch, local_record
):
    """The backend's download names do not appear in job.json as files that were never saved."""
    snapshot = job_record()
    for task in snapshot["tasks"]:
        filename = f"{JOB_ID}-{task['number']}-1.glb"
        task["artifacts"] = [{**RECOVERY["artifacts"][0], "filename": filename}]
    directory = tmp_path / JOB_ID
    path = directory / "job.json"
    if local_record is not None:
        directory.mkdir()
        path.write_text(json.dumps(local_record), encoding="utf-8")
    invoke = invoke_backend(monkeypatch, RecoveryBackend(snapshot))
    monkeypatch.setenv("GEVANNI_SERVER_URL", "https://backend.example")
    checksum = hashlib.sha256(ARTIFACT).hexdigest()
    for number in (1, 2):
        args = ["sample", "retry", "--job-id", JOB_ID, "--task", str(number)]
        assert invoke([*args, "--out", str(tmp_path)]) == 0
        entries = [
            entry for task in json.loads(path.read_bytes())["tasks"] for entry in task["artifacts"]
        ]
        assert [
            (entry["filename"], entry["sha256"]) for entry in entries if "filename" in entry
        ] == [(f"{task}-1.glb", checksum) for task in range(1, number + 1)]
    assert len(entries) == 2
    assert {file.name for file in directory.iterdir()} == {"1-1.glb", "2-1.glb", "job.json"}


@pytest.mark.req("SP-GEVANNI-174")
def test_retry_succeeds_when_stdout_cannot_encode_the_path_or_receipt(tmp_path, monkeypatch):
    """Reporting saved files in a limited encoding does not turn the recovery into a failure."""
    receipt = {"destination": "\u9ce5 \U0001f426"}
    recovery = {**RECOVERY, "result": {**RESULT, "receipt": receipt}}
    invoke = invoke_backend(monkeypatch, RecoveryBackend(recovery=recovery))
    stdout = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", stdout)
    out = tmp_path / "\u9ce5"
    args = ["sample", "retry", "--reference", json.dumps(REFERENCE), "--out", str(out)]
    assert invoke([*args, "--server", "https://backend.example"]) == 0
    stdout.flush()
    printed = stdout.buffer.getvalue().decode("cp1252").splitlines()
    assert len(printed) == 3
    assert json.loads(printed[-1]) == receipt
    (saved,) = out.glob("*/1.glb")
    assert saved.read_bytes() == ARTIFACT


@pytest.mark.req("SP-GEVANNI-176")
@pytest.mark.req("SP-GEVANNI-199")
def test_retry_reports_each_task_and_continues_after_an_unfinished_result(
    tmp_path, monkeypatch, capsys
):
    """Batch recovery reads unfinished tasks and reports their separate outcomes."""
    record = job_record()
    record["tasks"].append(
        {
            "number": 3,
            "attempts": [{"id": "attempt-3", "events": [{"phase": "accepted"}]}],
            "reference": {**REFERENCE, "request_id": "still-pending"},
            "artifacts": [],
        }
    )
    # Try the pending task first to check that remaining recoveries still run.
    record["tasks"].reverse()
    path = tmp_path / "job.json"
    path.write_text(json.dumps(record), encoding="utf-8")
    (tmp_path / "1-1.png").write_bytes(b"original bytes")
    backend = RecoveryBackend()

    def respond(request):
        if request.method == "POST" and (
            json.loads(request.content)["reference"]["request_id"] == "still-pending"
        ):
            return httpx.Response(
                200,
                json={
                    "result": {"status": "in_progress", "request_id": "still-pending"},
                    "artifacts": [],
                },
            )
        return backend(request)

    invoke = invoke_backend(monkeypatch, respond)
    assert (
        invoke(
            [
                "sample",
                "retry",
                "--job-record",
                str(path),
                "--server",
                "https://backend.example",
            ]
        )
        == 2
    )
    output = capsys.readouterr().err
    assert "Task 3: in_progress" in output and "Task 2: completed" in output
    assert (tmp_path / "2-1.glb").read_bytes() == ARTIFACT
    assert not (tmp_path / "3-1.glb").exists()


@pytest.mark.req("SP-GEVANNI-176")
@pytest.mark.req("SP-GEVANNI-192")
@pytest.mark.req("SP-GEVANNI-199")
def test_retry_without_attempt_id_recovers_the_same_artifact_as_a_direct_reference(
    tmp_path, monkeypatch
):
    """A typed reference in a job record recovers into the original task without an attempt ID."""
    record = job_record()
    record["tasks"][1]["attempts"][0].pop("id")
    job_dir = tmp_path / JOB_ID
    job_dir.mkdir()
    record_path = job_dir / "job.json"
    record_path.write_text(json.dumps(record), encoding="utf-8")
    backend = RecoveryBackend()
    invoke = invoke_backend(monkeypatch, backend)
    monkeypatch.setenv("GEVANNI_SERVER_URL", "https://backend.example")

    assert invoke(["sample", "retry", "--job-record", str(record_path), "--task", "2"]) == 0
    assert (
        invoke(["sample", "retry", "--reference", json.dumps(REFERENCE), "--out", str(tmp_path)])
        == 0
    )

    (direct_dir,) = tmp_path.glob("request-*")
    assert (job_dir / "2-1.glb").read_bytes() == (direct_dir / "1.glb").read_bytes() == ARTIFACT
    updated = json.loads(record_path.read_bytes())
    assert updated["tasks"][1]["artifacts"] == [
        {"number": 1, "filename": "2-1.glb", "sha256": hashlib.sha256(ARTIFACT).hexdigest()}
    ]
    assert [body for method, _, _, body in backend.calls if method == "POST"] == [
        {"reference": REFERENCE},
        {"reference": REFERENCE},
    ]


@pytest.mark.req("SP-GEVANNI-188")
@pytest.mark.req("SP-GEVANNI-199")
@pytest.mark.req("SP-GEVANNI-224")
@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig"])
def test_retry_recovers_unsaved_artifact_in_a_partially_saved_live_task(
    tmp_path, monkeypatch, encoding
):
    """Batch recovery checks local artifact records with or without a BOM."""
    job_dir = tmp_path / JOB_ID
    job_dir.mkdir()
    (job_dir / "2-1.glb").write_bytes(ARTIFACT)
    initial_file = {
        "number": 1,
        "filename": "2-1.glb",
        "sha256": hashlib.sha256(ARTIFACT).hexdigest(),
    }
    record = job_record()
    record["tasks"] = [record["tasks"][1]]
    record["tasks"][0]["artifacts"] = [initial_file]
    record_path = job_dir / "job.json"
    record_path.write_text(json.dumps(record), encoding=encoding)
    snapshot = job_record()
    snapshot["tasks"] = [snapshot["tasks"][1]]
    remote_artifacts = [RECOVERY["artifacts"][0], {**RECOVERY["artifacts"][0], "number": 2}]
    snapshot["tasks"][0]["artifacts"] = remote_artifacts
    backend = RecoveryBackend(snapshot, {**RECOVERY, "artifacts": remote_artifacts})
    invoke = invoke_backend(monkeypatch, backend)
    monkeypatch.setenv("GEVANNI_SERVER_URL", "https://backend.example")

    original_time = (job_dir / "2-1.glb").stat().st_mtime_ns
    args = ["sample", "retry", "--job-id", JOB_ID, "--out", str(tmp_path)]
    assert invoke(args) == 0
    assert (job_dir / "2-1.glb").read_bytes() == ARTIFACT
    assert (job_dir / "2-1.glb").stat().st_mtime_ns == original_time
    assert (job_dir / "2-2.glb").read_bytes() == ARTIFACT
    saved = json.loads(record_path.read_bytes())["tasks"][0]["artifacts"]
    assert saved == [initial_file, {**initial_file, "number": 2, "filename": "2-2.glb"}]
    backend.calls.clear()
    assert invoke(args) == 0
    assert [method for method, _, _, _ in backend.calls] == ["GET"]


@pytest.mark.req("SP-GEVANNI-188")
@pytest.mark.req("SP-GEVANNI-197")
@pytest.mark.req("SP-GEVANNI-224")
@pytest.mark.parametrize("existing_encoding", [None, "utf-8", "utf-8-sig"])
def test_retry_passes_metadata_to_origin_without_copying_it_to_new_job_entries(
    tmp_path, monkeypatch, existing_encoding
):
    """Recovery keeps routing metadata out of local entries when appending to either encoding."""
    snapshot = job_record()
    metadata = {"destination": {"channel": "provided-with-attempt"}}
    task = snapshot["tasks"][1]
    task["client_metadata"] = {"destination": {"channel": "provided-with-task"}}
    task["attempts"][0]["client_metadata"] = metadata
    record_path = tmp_path / JOB_ID / "job.json"
    if existing_encoding is not None:
        record_path.parent.mkdir()
        existing = {
            "id": JOB_ID,
            "client_metadata": {"manually": "recorded"},
            "tasks": [{"number": 1, "client_metadata": {"manually": "kept"}}],
        }
        record_path.write_text(json.dumps(existing), encoding=existing_encoding)
    backend = RecoveryBackend(snapshot)
    invoke = invoke_backend(monkeypatch, backend)
    monkeypatch.setenv("GEVANNI_SERVER_URL", "https://backend.example")

    assert (
        invoke(["sample", "retry", "--job-id", JOB_ID, "--task", "2", "--out", str(tmp_path)]) == 0
    )
    assert backend.calls[1][3]["origin"]["client_metadata"] == metadata
    record = json.loads(record_path.read_text(encoding="utf-8"))
    if existing_encoding is not None:
        assert record["client_metadata"] == existing["client_metadata"]
        assert record["tasks"][0] == existing["tasks"][0]
        assert "client_metadata" not in json.dumps(record["tasks"][1])
    else:
        assert "client_metadata" not in json.dumps(record)


@pytest.mark.req("SP-GEVANNI-188")
@pytest.mark.req("SP-GEVANNI-197")
@pytest.mark.parametrize("operation", ["export", "retry", "retry-append"])
def test_job_record_preserves_provider_client_metadata(tmp_path, monkeypatch, operation):
    """Export and recovery keep provider fields named client_metadata but omit routing data."""
    from gevanni_cli import Client

    snapshot = job_record()
    parameters = {"vgl": {"client_metadata": {"layer": "foreground"}}}
    job = {"app_id": "sample/image", "parameters": parameters}
    snapshot["job"] = {**job, "client_metadata": ORIGIN["client_metadata"]}
    task = snapshot["tasks"][1]
    task["parameters"] = {**parameters, "seed": 8}
    task["provider_result"] = {**RESULT, "metadata": {"client_metadata": {"output": 1}}}
    task["client_metadata"] = {"destination": "task"}
    task["attempts"][0]["client_metadata"] = {"destination": "attempt"}
    backend = RecoveryBackend(snapshot)
    record_path = tmp_path / JOB_ID / "job.json"

    if operation == "export":

        async def export():
            async with Client(
                "https://backend.example", transport=httpx.MockTransport(backend)
            ) as client:
                await client.export_job(JOB_ID, out=tmp_path, snapshot=snapshot)

        asyncio.run(export())
        assert task["attempts"][0]["client_metadata"] == {"destination": "attempt"}
    else:
        if operation == "retry-append":
            record_path.parent.mkdir()
            existing = {"id": JOB_ID, "job": job, "tasks": [snapshot["tasks"][0]]}
            record_path.write_text(json.dumps(existing), encoding="utf-8")
        invoke = invoke_backend(monkeypatch, backend)
        monkeypatch.setenv("GEVANNI_SERVER_URL", "https://backend.example")
        args = ["sample", "retry", "--job-id", JOB_ID, "--task", "2", "--out", str(tmp_path)]
        assert invoke(args) == 0
        assert backend.calls[1][3]["origin"]["client_metadata"] == {"destination": "attempt"}

    record = json.loads(record_path.read_bytes())
    saved = record["tasks"][1]
    assert "client_metadata" not in record
    assert "client_metadata" not in saved
    assert "client_metadata" not in saved["attempts"][0]
    assert record["job"] == job
    assert saved["parameters"] == task["parameters"]
    assert saved["provider_result"]["metadata"] == task["provider_result"]["metadata"]


@pytest.mark.req("SP-GEVANNI-45")
@pytest.mark.req("SP-GEVANNI-188")
@pytest.mark.skipif(os.name == "nt", reason="This filesystem error applies to POSIX hard links.")
def test_retry_leaves_no_final_artifact_when_atomic_publication_is_unavailable(
    tmp_path, monkeypatch
):
    """An unsupported hard link fails before exposing partial bytes and permits a later recovery."""
    backend = RecoveryBackend()
    invoke = invoke_backend(monkeypatch, backend)
    monkeypatch.setenv("GEVANNI_SERVER_URL", "https://backend.example")
    args = ["sample", "retry", "--reference", json.dumps(REFERENCE), "--out", str(tmp_path)]
    opened_for_copy = []

    def unsupported_link(source, destination):
        raise OSError(errno.ENOTSUP, "Hard link is unavailable")

    def interrupt_copy(incoming, outgoing):
        opened_for_copy.append(outgoing.name)
        outgoing.write(incoming.read(4))
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(os, "link", unsupported_link)
        patch.setattr(shutil, "copyfileobj", interrupt_copy)
        result = invoke(args)

    assert opened_for_copy == []
    assert result == 1
    (directory,) = tmp_path.glob("request-*")
    assert list(directory.iterdir()) == []
    assert invoke(args) == 0
    assert (directory / "1.glb").read_bytes() == ARTIFACT


@pytest.mark.req("SP-GEVANNI-199")
@pytest.mark.req("SP-GEVANNI-201")
def test_retry_preserves_cancellation_when_removing_staged_artifacts(tmp_path, monkeypatch):
    """A staging directory cleanup error cannot turn a cancelled recovery into an exit code."""
    from tempfile import TemporaryDirectory

    cleanup = TemporaryDirectory.cleanup
    cleaned = []
    backend = RecoveryBackend()

    def fail_cleanup(directory):
        cleanup(directory)
        cleaned.append(directory.name)
        raise OSError("cleanup failed")

    def respond(request):
        if request.method == "GET":
            raise asyncio.CancelledError("interrupted")
        return backend(request)

    monkeypatch.setattr(TemporaryDirectory, "cleanup", fail_cleanup)
    invoke = invoke_backend(monkeypatch, respond)
    args = ["sample", "retry", "--reference", json.dumps(REFERENCE), "--out", str(tmp_path)]
    with pytest.raises(asyncio.CancelledError, match="interrupted"):
        invoke([*args, "--server", "http://127.0.0.1"])
    assert len(cleaned) == 1
    assert [(method, url) for method, url, *_ in backend.calls] == [
        ("POST", "http://127.0.0.1/api/providers/sample/recover")
    ]
