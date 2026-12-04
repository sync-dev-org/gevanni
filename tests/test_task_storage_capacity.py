"""Task capacity covers the complete storage lifetime, including shutdown drain."""

import asyncio
import base64
import threading

import httpx
import pytest
from digestore import Store
from test_helper_operations import image_bytes
from test_task_queue import job, response, service, settled, submit

from gevanni.server import artifacts as media
from gevanni.server.store import JobStore


def block_first_operation(monkeypatch, phase, entered, release, finished):
    original = media.embed_result_metadata if phase == "embedding" else Store.put
    calls = 0

    def operation(*args, **kwargs):
        nonlocal calls
        calls += 1
        first = calls == 1
        if first:
            entered.set()
            assert release.wait(60), "The test did not release storage work"
        try:
            return original(*args, **kwargs)
        finally:
            if first:
                finished.set()

    if phase == "embedding":
        monkeypatch.setattr(media, "embed_result_metadata", operation)
    else:
        monkeypatch.setattr(Store, "put", operation)


def image_response():
    body = response(count=1).json()
    body["images"][0]["data"] = base64.b64encode(image_bytes()).decode()
    return httpx.Response(200, json=body)


@pytest.mark.req("SP-GEVANNI-103")
@pytest.mark.parametrize("phase", ["embedding", "put", "commit"])
def test_storage_stages_keep_the_slot_until_the_task_is_committed(tmp_path, monkeypatch, phase):
    """Embedding, put and SQLite completion all count toward the same service slot."""
    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")
    entered, release, finished = threading.Event(), threading.Event(), threading.Event()
    sent = []
    counts = []
    original_commit = JobStore.complete_task
    running_jobs = None

    def commit(store, *args, **kwargs):
        counts.append(running_jobs.capacity.active.total())
        return original_commit(store, *args, **kwargs)

    if phase == "commit":
        monkeypatch.setattr(JobStore, "complete_task", commit)
    else:
        block_first_operation(monkeypatch, phase, entered, release, finished)

    def respond(request):
        sent.append(request)
        return image_response()

    async def exercise():
        nonlocal running_jobs
        async with service(tmp_path, respond, limit=1) as (client, app):
            running_jobs = app.state.jobs
            url = await submit(client, job(iterations=2))
            if phase != "commit":
                try:
                    assert await asyncio.to_thread(entered.wait, 30)
                    assert len(sent) == 1
                    assert running_jobs.capacity.active.total() == 1
                    body = (await client.get(url)).json()
                    assert body["status"] == "running"
                    assert body["tasks"][1]["status"] == "waiting"
                    assert (await client.delete(url)).status_code == 409
                finally:
                    release.set()
            body = await settled(client, app, url)
            assert body["status"] == "completed", body
            assert len(sent) == 2
            assert running_jobs.capacity.active.total() == 0
            if phase == "commit":
                assert counts == [1, 1]
            else:
                assert finished.is_set()

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-103")
@pytest.mark.parametrize("phase", ["embedding", "put"])
def test_shutdown_drains_storage_thread_before_releasing_the_slot(tmp_path, monkeypatch, phase):
    """Shutdown waits for file work and keeps its capacity until the worker thread returns."""
    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")
    entered, release, finished = threading.Event(), threading.Event(), threading.Event()
    block_first_operation(monkeypatch, phase, entered, release, finished)
    sent = []

    def respond(request):
        sent.append(request)
        return image_response()

    async def exercise():
        async with service(tmp_path, respond, limit=1) as (client, app):
            await submit(client, job(iterations=2))
            assert await asyncio.to_thread(entered.wait, 30)
            closing = asyncio.create_task(app.state.jobs.close())
            try:
                await asyncio.sleep(0)
                await asyncio.sleep(0)
                assert not closing.done()
                assert not finished.is_set()
                assert app.state.jobs.capacity.active.total() == 1
                assert len(sent) == 1
            finally:
                release.set()
                await asyncio.wait_for(closing, 30)
            assert finished.is_set()
            assert app.state.jobs.capacity.active.total() == 0
            assert len(sent) == 1

    asyncio.run(exercise())
