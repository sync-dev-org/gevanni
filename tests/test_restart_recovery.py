import asyncio
import copy
import json

import httpx
import pytest
from test_iterations import image_payload
from test_server_jobs import job, read_records, service, submit, until

from gevanni.server import Session
from gevanni.server.store import JobStore


@pytest.fixture(autouse=True)
def credentials(monkeypatch):
    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")


@pytest.mark.req("SP-GEVANNI-63")
@pytest.mark.req("SP-GEVANNI-102")
@pytest.mark.parametrize("matrix", [False, True])
@pytest.mark.parametrize("completed_sibling", [False, True])
def test_restart_retrieves_accepted_and_sends_waiting_fixed_units(
    tmp_path, monkeypatch, matrix, completed_sibling
):
    """Restart fetches the accepted unit and submits unsent siblings with their settled seeds."""

    async def exercise():
        sent, fetched = [], []
        restarting = False
        block = asyncio.Event()

        async def respond(request):
            if request.method == "POST":
                sent.append(json.loads(request.content))
                return httpx.Response(200, json={"id": str(len(sent)), "state": "waiting"})
            fetched.append(request.url.path)
            if not restarting and not (completed_sibling and request.url.path.endswith("/1")):
                await block.wait()
            return httpx.Response(200, json=image_payload(int(request.url.path.rsplit("/", 1)[1])))

        payload = job(iterations=3, max_concurrency=1)
        if matrix:
            payload["matrix_axes"] = {
                "mode": "cartesian",
                "axes": [{"field": "prompt", "values": ["A", "B", "C"]}],
            }
        async with service(tmp_path, respond) as (client, app):
            url = await submit(client, payload)
            await until(
                client,
                url,
                lambda b: b["generations"][int(completed_sibling)]["result"] is not None,
            )
        record = next(iter(read_records(tmp_path).values()))
        expected = [g["job"]["parameters"]["noise_seed"] for g in record["generations"]]
        assert len(sent) == 1 + int(completed_sibling)
        finished_sibling = copy.deepcopy(record["generations"][0]) if completed_sibling else None
        restarting = True
        fetched.clear()
        monkeypatch.setattr(
            Session, "expand", lambda *a, **k: pytest.fail("Recovery re-expanded job")
        )
        async with service(tmp_path, respond) as (client, app):
            running = (await client.get(url)).json()
            assert running["status"] == "running"
            assert (await client.post(url + "/fetch")).status_code == 409
            assert (await client.delete(url)).status_code == 409
            body = await until(client, url, lambda b: b["status"] != "running")
            assert body["status"] == "completed", body
            assert [p["noise_seed"] for p in sent] == expected
            assert fetched.count("/generations/1") == int(not completed_sibling)
            if completed_sibling:
                assert body["generations"][0] == finished_sibling
            assert [g["result"]["take"] for g in body["generations"]] == (
                [1, 1, 1] if matrix else [1, 2, 3]
            )
            for i, generation in enumerate(body["generations"], 1):
                artifact = generation["result"]["artifacts"][0]
                assert (tmp_path / artifact["path"]).read_bytes() == f"image {i}".encode()
                assert artifact["sha256"]
                if matrix:
                    assert f"c{i}-v1-1/" in artifact["path"]
            before = copy.deepcopy(body["generations"])
        count = len(sent), len(fetched)
        async with service(tmp_path, respond) as (client, app):
            assert (await client.get(url)).json()["generations"] == before
            assert (len(sent), len(fetched)) == count

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-63")
def test_failed_start_commit_prevents_provider_request(tmp_path, monkeypatch):
    """A failed send-start commit never reaches the provider."""
    writes, sent = [], []
    original = JobStore.write

    def write(self, record, secrets):
        writes.append(copy.deepcopy(record))
        if any(g.get("attempts") for g in record["generations"]):
            raise OSError("disk unavailable")
        return original(self, record, secrets)

    async def exercise():
        monkeypatch.setattr(JobStore, "write", write)
        async with service(
            tmp_path, lambda r: sent.append(r) or httpx.Response(200, json=image_payload(1))
        ) as (client, app):
            url = await submit(client)
            await until(client, url, lambda b: b["status"] != "running")
            assert sent == []
        assert any(g.get("attempts") for r in writes for g in r["generations"])

    asyncio.run(exercise())


CRASH_SCRIPT = r"""
import asyncio, json, os, sys
from pathlib import Path
import httpx
from test_server_jobs import service, submit, job, ServiceProvider
from test_topaz import video_parameters
from test_iterations import image_payload
from gevanni.core.providers.topaz import TopazProvider
from gevanni.server.store import JobStore

root, checkpoint, side, provider_name = (
    Path(sys.argv[1]),
    sys.argv[2],
    sys.argv[3],
    sys.argv[4],
)
os.environ["EXAMPLE_API_KEY"] = "synthetic-key"
os.environ["TOPAZ_API_KEY"] = "synthetic-key"
os.environ["TOPAZ_BASE_URL"] = "https://topaz.test"
original = JobStore.write
initial = JobStore(root, secrets=set()).records
initial_attempts = max(
    (len(g.get("attempts", [])) for r in initial.values() for g in r["generations"]),
    default=0,
)


def write(self, record, secrets):
    g = record["generations"][0]
    attempts = g.get("attempts", [])
    a = attempts[-1] if attempts else None
    hit = (
        (checkpoint == "accepted" and a and a["reference"] and not a["submitted_at"])
        or (
            checkpoint == "started"
            and a
            and len(attempts) > initial_attempts
            and not a["reference"]
        )
        or (checkpoint == "submitted" and a and a["submitted_at"])
        or (
            checkpoint == "saved"
            and g["finished"]
            and g["result"]
            and g["result"]["artifacts"]
        )
        or (checkpoint == "cancel" and record["cancel_requested"])
        or (checkpoint == "layout" and g.get("unit", {}).get("take") is not None)
    )
    if hit and side == "before":
        os._exit(91)
    original(self, record, secrets)
    if hit:
        os._exit(91)


JobStore.write = write
if checkpoint == "before_save":
    import gevanni.server.execution as runner

    async def crash_save(*args, **kwargs):
        os._exit(91)

    runner.save_outputs = crash_save


async def respond(request):
    if request.method == "POST":
        if provider_name.startswith("topaz"):
            return httpx.Response(200, json={"requestId": "old"})
        return httpx.Response(
            200,
            json={**image_payload(1), "id": None}
            if checkpoint == "sync"
            else {"id": "old", "state": "waiting"},
        )
    return httpx.Response(200, json=image_payload(1))


if checkpoint == "sync":
    original_write = JobStore.write

    def sync_write(self, record, secrets):
        if (
            record["generations"][0].get("attempts")
            and record["generations"][0]["attempts"][-1]["submitted_at"]
        ):
            os._exit(91)
        original_write(self, record, secrets)

    JobStore.write = sync_write


async def exercise():
    provider = TopazProvider if provider_name.startswith("topaz") else ServiceProvider
    async with service(root, respond, provider) as (client, app):
        if checkpoint == "cancel":
            records = list(app.state.jobs.store.records)
            await client.post(f"/api/jobs/{records[0]}/cancel")
        elif not app.state.jobs.store.records:
            if provider_name.startswith("topaz"):
                source = root / "source.mp4"
                source.write_bytes(b"video")
                payload = job(
                    app_id="topaz/proteus",
                    parameters=video_parameters(source),
                    max_concurrency=1,
                )
                if provider_name == "topaz-secret":
                    payload["parameters"].update(
                        source_path=None, source_external=None, express=True
                    )
                    payload["matrix_axes"] = {
                        "mode": "cartesian",
                        "axes": [
                            {
                                "fields": ["source_path", "source_external"],
                                "value_set": [
                                    [
                                        None,
                                        {
                                            "presigned_url": "https://store.test/source?signature=private"
                                        },
                                    ],
                                    ["source.mp4", None],
                                ],
                            }
                        ],
                    }
                response = await client.post("/api/providers/topaz/jobs", json=payload)
                assert response.status_code == 202, response.text
            else:
                payload = job(max_concurrency=1)
                if provider_name == "matrix":
                    payload["matrix_axes"] = {
                        "mode": "cartesian",
                        "axes": [{"field": "prompt", "values": ["A", "B"]}],
                    }
                await submit(client, payload)
        await asyncio.sleep(2)
        raise AssertionError("Checkpoint was not reached")


asyncio.run(exercise())
"""


def crash(root, checkpoint, side="after", provider="example"):
    import os
    import subprocess
    import sys
    from pathlib import Path

    result = subprocess.run(
        [sys.executable, "-c", CRASH_SCRIPT, str(root), checkpoint, side, provider],
        env={**os.environ, "PYTHONPATH": str(Path(__file__).parent)},
        capture_output=True,
        text=True,
        timeout=8,
    )
    assert result.returncode == 91, result.stderr
    return next(iter(read_records(root).values()))


@pytest.mark.req("SP-GEVANNI-63")
@pytest.mark.parametrize(
    "checkpoint,side,resends",
    [
        ("started", "before", True),
        ("started", "after", True),
        ("accepted", "before", True),
        ("accepted", "after", False),
        ("submitted", "before", False),
        ("submitted", "after", False),
        ("before_save", "after", False),
        ("saved", "before", False),
        ("saved", "after", False),
        ("sync", "before", True),
    ],
)
def test_process_exit_recovers_from_durable_boundary(tmp_path, checkpoint, side, resends):
    """Only SQLite and outputs survive abrupt exit; restart follows the recorded send boundary."""
    record = crash(tmp_path, checkpoint, side)
    previous = {p: p.read_bytes() for p in (tmp_path / "output").rglob("*.png")}
    calls = []

    def respond(request):
        calls.append(request)
        return httpx.Response(200, json=image_payload(2))

    async def exercise():
        async with service(tmp_path, respond) as (client, app):
            app.state.jobs.start()
            app.state.jobs.start()
            url = f"/api/jobs/{record['id']}"
            body = await until(client, url, lambda b: b["status"] != "running")
            assert body["status"] == "completed", body
            assert sum(r.method == "POST" for r in calls) == int(resends)
            assert len(calls) == (0 if checkpoint == "saved" and side == "after" else 1)
            g = body["generations"][0]
            assert g["result"]["take"] == 1
            assert (
                g["job"]["parameters"]["noise_seed"]
                == record["generations"][0]["job"]["parameters"]["noise_seed"]
            )
            for path, content in previous.items():
                assert path.read_bytes() == content
            assert len(g["attempts"]) == len(record["generations"][0]["attempts"]) + int(resends)

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-63")
@pytest.mark.parametrize("second", ["started", "accepted"])
def test_repeated_crash_uses_new_attempt_reference_or_resends_again(tmp_path, second):
    """A second crash fetches the latest recorded reference, or resends if none was recorded."""
    crash(tmp_path, "started")
    record = crash(tmp_path, second)
    calls = []

    async def exercise():
        async with service(
            tmp_path, lambda r: calls.append(r) or httpx.Response(200, json=image_payload(3))
        ) as (client, app):
            body = await until(
                client, f"/api/jobs/{record['id']}", lambda b: b["status"] != "running"
            )
            assert body["status"] == "completed"
            assert len(calls) == 1
            assert calls[0].method == ("GET" if second == "accepted" else "POST")
            assert len(body["generations"][0]["attempts"]) == (2 if second == "accepted" else 3)

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-63")
@pytest.mark.req("SP-GEVANNI-68")
@pytest.mark.parametrize("side", ["before", "after"])
def test_cancel_commit_precedes_recovery(tmp_path, side):
    """A committed cancellation survives process exit and takes priority over a resend."""
    crash(tmp_path, "started")
    record = crash(tmp_path, "cancel", side)
    calls = []

    async def exercise():
        async with service(
            tmp_path, lambda r: calls.append(r) or httpx.Response(200, json=image_payload(1))
        ) as (client, app):
            body = await until(
                client, f"/api/jobs/{record['id']}", lambda b: b["status"] != "running"
            )
            assert body["generations"][0]["result"]["status"] == (
                "not_submitted" if side == "after" else "completed"
            )
            assert len(calls) == (0 if side == "after" else 1)

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-63")
@pytest.mark.req("SP-GEVANNI-110")
@pytest.mark.parametrize(
    "state,fields,cancel_outcome,resend",
    [
        ("requested", {"uploadId": "upload"}, "canceling", True),
        ("accepted", {"urls": ["https://store.test/put?signature=secret"]}, "canceling", True),
        ("requested", {}, "canceling", True),
        ("requested", {}, "delete_error", True),
        ("requested", {}, "status_error", True),
        ("canceling", {}, "unused", True),
        ("initializing", {}, "unused", False),
        ("preprocessing", {}, "unused", False),
        ("processing", {}, "unused", False),
        ("postprocessing", {}, "unused", False),
        ("complete", {}, "unused", False),
        ("failed", {}, "unused", False),
    ],
)
def test_topaz_partial_submission_queries_then_retrieves_or_replaces(
    tmp_path, monkeypatch, state, fields, cancel_outcome, resend
):
    """Topaz partial uploads use provider progress and keep old cancellations out of new results."""
    from gevanni.core.providers.topaz import TopazProvider

    monkeypatch.setenv("TOPAZ_API_KEY", "synthetic-key")
    monkeypatch.setenv("TOPAZ_BASE_URL", "https://topaz.test")
    record = crash(tmp_path, "accepted", provider="topaz")
    calls = []
    old_reads = 0
    deleted = False

    def respond(request):
        nonlocal old_reads, deleted
        calls.append((request.method, request.url.path))
        if request.method == "DELETE":
            deleted = True
            return httpx.Response(400 if cancel_outcome == "delete_error" else 204)
        if request.url.path == "/video/old/status":
            old_reads += 1
            if deleted:
                if cancel_outcome == "status_error":
                    return httpx.Response(400)
                return httpx.Response(200, json={"status": "canceling"})
            if (
                state in {"initializing", "preprocessing", "processing", "postprocessing"}
                and old_reads > 1
            ):
                return httpx.Response(
                    200,
                    json={"status": "complete", "download": {"url": "https://store.test/old.mp4"}},
                )
            return httpx.Response(
                200,
                json={
                    "status": state,
                    **fields,
                    **(
                        {"download": {"url": "https://store.test/old.mp4"}}
                        if state == "complete"
                        else {}
                    ),
                },
            )
        if request.method == "POST":
            return httpx.Response(200, json={"requestId": "new"})
        if request.url.path.endswith("/accept"):
            return httpx.Response(202, json={"urls": ["https://store.test/put?signature=secret"]})
        if request.method == "PUT":
            return httpx.Response(200, headers={"ETag": "part"})
        if request.url.path.endswith("/complete-upload/"):
            return httpx.Response(202)
        if request.url.path.endswith("/status"):
            return httpx.Response(
                200, json={"status": "complete", "download": {"url": "https://store.test/new.mp4"}}
            )
        return httpx.Response(200, content=b"output")

    async def exercise():
        async with service(tmp_path, respond, TopazProvider) as (client, app):
            # Preserve the ordering, with no artificial wait between polls in this test.
            app.state.sessions["topaz"].core._poll_interval = 0
            body = await until(
                client, f"/api/jobs/{record['id']}", lambda b: b["status"] != "running"
            )
            assert body["status"] == ("failed" if state == "failed" else "completed"), body
            assert sum(method == "POST" for method, _ in calls) == int(resend)
            assert sum(method == "DELETE" for method, _ in calls) == int(
                resend and state != "canceling"
            )
            generation = body["generations"][0]
            assert len(generation["attempts"]) == 1 + int(resend)
            assert generation["result"]["request_id"] == ("new" if resend else "old")
            assert not body["cancel_requested"]
            if resend:
                old = generation["attempts"][0]["cancellation"]
                assert (
                    old["error"]
                    if cancel_outcome.endswith("error")
                    else old["result"]["status"] == "in_progress"
                )
            assert "signature=secret" not in json.dumps(body)

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-63")
@pytest.mark.req("SP-GEVANNI-68")
@pytest.mark.parametrize("provider_state", ["canceling", "canceled"])
def test_topaz_user_cancellation_never_replaces_previous_attempt(
    tmp_path, monkeypatch, provider_state
):
    """Durable user cancellation wins even when the old Topaz request is canceling or canceled."""
    from gevanni.core.providers.topaz import TopazProvider

    monkeypatch.setenv("TOPAZ_API_KEY", "synthetic-key")
    monkeypatch.setenv("TOPAZ_BASE_URL", "https://topaz.test")
    record = crash(tmp_path, "accepted", provider="topaz")
    record["cancel_requested"] = True
    JobStore(tmp_path, secrets=set()).write(record, set())
    calls = []

    def respond(request):
        calls.append(request)
        return (
            httpx.Response(204)
            if request.method == "DELETE"
            else httpx.Response(200, json={"status": provider_state})
        )

    async def exercise():
        async with service(tmp_path, respond, TopazProvider) as (client, app):
            body = await until(
                client, f"/api/jobs/{record['id']}", lambda b: b["status"] != "running"
            )
            assert all(r.method != "POST" for r in calls)
            assert len(body["generations"][0]["attempts"]) == 1
            assert body["cancel_requested"]

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-63")
@pytest.mark.req("SP-GEVANNI-74")
@pytest.mark.parametrize("side", ["before", "after"])
def test_missing_job_credentials_do_not_block_sibling_recovery(tmp_path, monkeypatch, side):
    """Missing job credentials prevent that resend while a local-input sibling recovers."""
    from gevanni.core.providers.topaz import TopazProvider

    monkeypatch.setenv("TOPAZ_API_KEY", "synthetic-key")
    monkeypatch.setenv("TOPAZ_BASE_URL", "https://topaz.test")
    record = crash(tmp_path, "started", side, provider="topaz-secret")
    calls = []

    def respond(request):
        calls.append(request)
        assert b"[REDACTED]" not in request.content
        if request.method == "POST":
            return httpx.Response(
                200, json={"requestId": "local", "uploadUrls": ["https://store.test/put"]}
            )
        if request.url.path.endswith("/accept"):
            return httpx.Response(202, json={"urls": ["https://store.test/put"]})
        if request.method == "PUT":
            return httpx.Response(200, headers={"ETag": "part"})
        if request.url.path.endswith("/complete-upload/"):
            return httpx.Response(202)
        if request.url.path.endswith("/status"):
            return httpx.Response(
                200,
                json={"status": "complete", "download": {"url": "https://store.test/result.mp4"}},
            )
        return httpx.Response(200, content=b"local output")

    async def exercise():
        async with service(tmp_path, respond, TopazProvider) as (client, app):
            app.state.sessions["topaz"].core._poll_interval = 0
            body = await until(
                client, f"/api/jobs/{record['id']}", lambda b: b["status"] != "running"
            )
            assert body["status"] == "partial_failure", body
            failed, successful = body["generations"]
            assert failed["result"] is None
            assert "credentials are unavailable after service restart" in json.dumps(
                failed["error"]
            )
            assert successful["result"]["status"] == "completed"
            assert sum(r.method == "POST" for r in calls) == 1
            assert "signature=private" not in json.dumps(body)
            assert "signature=private" not in (
                tmp_path / ".gevanni/jobs.sqlite3"
            ).read_bytes().decode("utf-8", errors="ignore")

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-63")
@pytest.mark.req("SP-GEVANNI-103")
@pytest.mark.req("SP-GEVANNI-86")
def test_recovery_new_jobs_and_explicit_fetch_share_capacity(tmp_path):
    """Recovered work, explicit retrieval and fresh jobs share capacity."""
    from test_service_capacity import service as limited_service

    async def exercise():
        first_boot = True
        block = asyncio.Event()
        sent = []
        held = []

        async def respond(request):
            if not first_boot:
                assert app.state.jobs.capacity.active.total() <= 2
                assert max(app.state.jobs.capacity.active.values(), default=0) <= 1
            if request.url.path == "/generate":
                prompt = json.loads(request.content)["prompt"]
                sent.append(prompt)
                return httpx.Response(200, json={"id": prompt, "state": "waiting"})
            if first_boot and request.url.path.endswith("/B"):
                return httpx.Response(400)
            held.append(request.url.path)
            await block.wait()
            return httpx.Response(200, json=image_payload(1))

        async with limited_service(tmp_path, respond, 2) as (client, first_app):
            a = await submit(
                client, job(iterations=2, max_concurrency=1, parameters={"prompt": "A"})
            )
            b = await submit(client, job(max_concurrency=1, parameters={"prompt": "B"}))
            await until(client, a, lambda r: r["generations"][0]["result"] is not None)
            await until(client, b, lambda r: r["generations"][0]["error"] is not None)
        first_boot = False
        held.clear()
        async with limited_service(tmp_path, respond, 2) as (client, app):
            fetching = asyncio.create_task(client.post(b + "/fetch"))
            async with asyncio.timeout(2):
                while len(held) < 2:
                    await asyncio.sleep(0.001)
            c = await submit(client, job(max_concurrency=1, parameters={"prompt": "C"}))
            assert sent == ["A", "B"]
            assert (await client.get(c)).json()["status"] == "running"
            assert (await client.delete(c)).status_code == 409
            assert (await client.post(a + "/fetch")).status_code == 409
            block.set()
            assert (await fetching).status_code == 200
            for url in (a, b, c):
                assert (await until(client, url, lambda r: r["status"] != "running"))[
                    "status"
                ] == "completed"
            assert sorted(sent) == ["A", "A", "B", "C"]

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-63")
@pytest.mark.req("SP-GEVANNI-68")
def test_cancellation_while_recovery_waits_for_capacity_prevents_resend(tmp_path):
    """Cancellation stops queued recovery before it gets capacity."""
    from test_service_capacity import service as limited_service

    async def exercise():
        release = asyncio.Event()
        calls = []

        async def respond(request):
            calls.append((request.method, request.url.path))
            if request.url.path == "/generate":
                return httpx.Response(
                    200, json={"id": json.loads(request.content)["prompt"], "state": "waiting"}
                )
            if request.url.path.endswith("/cancel"):
                return httpx.Response(200, json={"id": "B", "state": "stopped"})
            await release.wait()
            return httpx.Response(200, json=image_payload(1))

        async with limited_service(tmp_path, respond, 2) as (client, app):
            a = await submit(client, job(parameters={"prompt": "A"}))
            b = await submit(client, job(parameters={"prompt": "B"}))
            for url in (a, b):
                await until(client, url, lambda r: r["generations"][0]["result"] is not None)
        count = len(calls)
        async with limited_service(tmp_path, respond, 1) as (client, app):
            async with asyncio.timeout(2):
                while app.state.jobs.capacity.active.total() != 1:
                    await asyncio.sleep(0.001)
            body = (await client.post(b + "/cancel")).json()
            assert body["cancel_requested"]
            release.set()
            for url in (a, b):
                await until(client, url, lambda r: r["status"] != "running")
            assert (await client.get(b)).json()["generations"][0]["result"]["status"] == "cancelled"
            assert all(
                method != "POST" or path.endswith("/cancel") for method, path in calls[count:]
            )

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-63")
@pytest.mark.req("SP-GEVANNI-102")
@pytest.mark.parametrize("side", ["before", "after"])
def test_matrix_recovery_before_any_send_preserves_fixed_units(tmp_path, side):
    """A crash around layout persistence recovers every fixed cell without expanding the job."""
    record = crash(tmp_path, "layout", side, provider="matrix")
    sent = []

    def respond(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200, json=image_payload(len(sent)))

    async def exercise():
        async with service(tmp_path, respond) as (client, app):
            body = await until(
                client, f"/api/jobs/{record['id']}", lambda r: r["status"] != "running"
            )
            assert body["status"] == "completed", body
            assert [g["cell"] for g in body["generations"]] == [1, 2]
            assert [p["noise_seed"] for p in sent] == [
                g["job"]["parameters"]["noise_seed"] for g in record["generations"]
            ]

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-63")
@pytest.mark.req("SP-GEVANNI-68")
def test_user_cancel_after_recovery_query_prevents_replacement(tmp_path, monkeypatch):
    """A cancellation committed while Topaz is queried wins before any replacement starts."""
    from gevanni.core.providers.topaz import TopazProvider

    monkeypatch.setenv("TOPAZ_API_KEY", "synthetic-key")
    monkeypatch.setenv("TOPAZ_BASE_URL", "https://topaz.test")
    record = crash(tmp_path, "accepted", provider="topaz")

    async def exercise():
        queried, release = asyncio.Event(), asyncio.Event()
        calls = []
        reads = 0

        async def respond(request):
            nonlocal reads
            calls.append(request.method)
            if request.method == "DELETE":
                return httpx.Response(204)
            reads += 1
            if reads == 1:
                queried.set()
                await release.wait()
                return httpx.Response(200, json={"status": "requested"})
            return httpx.Response(200, json={"status": "canceled"})

        async with service(tmp_path, respond, TopazProvider) as (client, app):
            await asyncio.wait_for(queried.wait(), 2)
            url = f"/api/jobs/{record['id']}"
            response = await client.post(url + "/cancel")
            assert response.status_code == 200
            assert response.json()["cancel_requested"]
            release.set()
            body = await until(client, url, lambda r: r["status"] != "running")
            assert "POST" not in calls
            assert body["generations"][0]["result"]["status"] == "cancelled"
            assert len(body["generations"][0]["attempts"]) == 1

    asyncio.run(exercise())
