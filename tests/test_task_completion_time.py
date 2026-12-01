"""One adopted core completion timestamp drives persistence, REST and image metadata."""

import asyncio
import base64
import sqlite3
from dataclasses import replace
from datetime import UTC, datetime

import httpx
import pytest
from digestore import Store
from test_helper_operations import image_bytes
from test_image_metadata import read_record
from test_task_queue import TaskProvider, service, settled, submit
from test_task_update_order import assert_persisted


class AttentionProvider(TaskProvider):
    status_map = {**TaskProvider.status_map, "attention": "requires_action"}


def ready(data, mime, reference):
    return httpx.Response(
        200,
        json={
            "id": "1" if reference else None,
            "state": "ready",
            "images": [{"data": base64.b64encode(data).decode()}],
            "mime": mime,
        },
    )


def timed_provider(mime):
    class ImageProvider(AttentionProvider):
        def interpret(self, payload):
            interaction = super().interpret(payload)
            return replace(
                interaction, media=tuple(replace(m, mime_type=mime) for m in interaction.media)
            )

    return ImageProvider


def clock(monkeypatch):
    current = [datetime(2030, 1, 1, 0, 0, tzinfo=UTC)]

    class Clock:
        @staticmethod
        def now(tz=None):
            return current[0]

    monkeypatch.setattr("gevanni.core.runner.datetime", Clock)
    return current


@pytest.mark.req("SP-GEVANNI-56")
@pytest.mark.req("SP-GEVANNI-97")
@pytest.mark.parametrize("format,mime", [("PNG", "image/png"), ("JPEG", "image/jpeg")])
def test_nonterminal_results_have_no_completion_time_and_completed_images_use_core_time(
    tmp_path, monkeypatch, format, mime
):
    """Only the completed core result supplies the timestamp persisted and embedded for a task."""
    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")
    current = clock(monkeypatch)
    data = image_bytes(format)
    gets = 0

    def respond(request):
        nonlocal gets
        if request.method == "POST":
            return httpx.Response(200, json={"id": "1", "state": "attention"})
        gets += 1
        if gets == 1:
            return httpx.Response(200, json={"id": "1", "state": "waiting"})
        return ready(data, mime, True)

    async def exercise():
        async with service(tmp_path, respond, provider=timed_provider(mime)) as (client, app):
            url = await submit(client)
            first = await settled(client, app, url)
            assert first["tasks"][0]["status"] == "requires_action"
            assert first["tasks"][0]["completed_at"] is None
            assert "completed_at" not in first["tasks"][0]["provider_result"]["metadata"]
            assert_persisted(tmp_path, first)
            current[0] = datetime(2030, 1, 1, 4, 0, tzinfo=UTC)
            progress = (await client.post(url + "/fetch")).json()
            assert progress["tasks"][0]["status"] == "in_progress"
            assert progress["tasks"][0]["completed_at"] is None
            assert "completed_at" not in progress["tasks"][0]["provider_result"]["metadata"]
            assert_persisted(tmp_path, progress)
            current[0] = datetime(2030, 1, 1, 8, 0, tzinfo=UTC)
            final = (await client.post(url + "/fetch")).json()
            task = final["tasks"][0]
            adopted = current[0].isoformat()
            assert task["status"] == "completed"
            assert (
                task["completed_at"]
                == task["provider_result"]["metadata"]["completed_at"]
                == adopted
            )
            stored = assert_persisted(tmp_path, final)
            assert stored["provider_result"]["metadata"]["completed_at"] == adopted
            embedded = read_record((await client.get(task["artifacts"][0]["url"])).content)
            assert embedded["results"][0]["completed_at"] == adopted

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-97")
@pytest.mark.req("SP-GEVANNI-104")
@pytest.mark.req("SP-GEVANNI-113")
@pytest.mark.req("SP-GEVANNI-115")
@pytest.mark.req("SP-GEVANNI-116")
@pytest.mark.parametrize("reference", [False, True], ids=["new-attempt", "same-reference"])
@pytest.mark.parametrize("failure", ["put", "commit"])
def test_storage_retry_keeps_same_attempt_time_and_new_generation_adopts_new_time(
    tmp_path, monkeypatch, reference, failure
):
    """Saving a recovered result reuses its time; a new charged trial gets its own core time."""
    from gevanni.server.store import JobStore

    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")
    current = clock(monkeypatch)
    original_time = current[0].isoformat()
    data = image_bytes()
    sends = []
    fault = [True]
    if failure == "put":
        put = Store.put

        def save(*args, **kwargs):
            if fault[0]:
                fault[0] = False
                raise OSError("first put failed")
            return put(*args, **kwargs)

        monkeypatch.setattr(Store, "put", save)
    else:
        write = JobStore.write_record

        def commit(db, record):
            write(db, record)
            if fault[0] and any(t["status"] == "completed" for t in record["tasks"]):
                fault[0] = False
                raise sqlite3.OperationalError("first commit failed")

        monkeypatch.setattr(JobStore, "write_record", staticmethod(commit))

    def respond(request):
        if request.method == "POST":
            sends.append(request)
        return ready(data, "image/png", reference)

    async def exercise():
        async with service(tmp_path, respond) as (client, app):
            url = await submit(client)
            failed = await settled(client, app, url)
            assert failed["tasks"][0]["status"] == (
                "storage_failed" if failure == "put" else "record_failed"
            )
            assert failed["tasks"][0]["artifacts"] == []
            assert failed["tasks"][0]["completed_at"] == original_time
            assert_persisted(tmp_path, failed)
            current[0] = datetime(2030, 1, 2, 0, 0, tzinfo=UTC)
            assert (await client.post(url + "/retry")).status_code == 202
            final = await settled(client, app, url)
            task = final["tasks"][0]
            expected_time = original_time if reference else current[0].isoformat()
            assert task["status"] == "completed"
            assert len(task["attempts"]) == (1 if reference else 2)
            assert len(sends) == (1 if reference else 2)
            assert (
                task["completed_at"]
                == task["provider_result"]["metadata"]["completed_at"]
                == expected_time
            )
            stored = assert_persisted(tmp_path, final)
            assert stored["provider_result"]["metadata"]["completed_at"] == expected_time
            embedded = read_record((await client.get(task["artifacts"][0]["url"])).content)
            assert embedded["results"][0]["completed_at"] == expected_time

    asyncio.run(exercise())
