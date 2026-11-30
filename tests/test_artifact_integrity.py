import asyncio
import base64
import hashlib
import io
import json
import os

import httpx
import pytest
from test_server_jobs import ServiceProvider, job, service, submit, until


@pytest.mark.req("SP-GEVANNI-104")
@pytest.mark.parametrize("fmt,mime", [("PNG", "image/png"), ("JPEG", "image/jpeg")])
def test_artifact_hash_matches_embedded_download_and_survives_restart(
    tmp_path, monkeypatch, fmt, mime
):
    """Stored integrity values describe the file after metadata embedding and survive restart."""
    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")
    from PIL import Image

    original = io.BytesIO()
    Image.new("RGB", (3, 2), "green").save(original, fmt)
    source = original.getvalue()

    class ImageProvider(ServiceProvider):
        def interpret(self, payload):
            from dataclasses import replace

            interaction = super().interpret(payload)
            return replace(
                interaction, media=tuple(replace(m, mime_type=mime) for m in interaction.media)
            )

    def respond(request):
        return httpx.Response(
            200,
            json={
                "id": "image",
                "state": "ready",
                "images": [{"data": base64.b64encode(source).decode()}],
            },
        )

    async def exercise():
        async with service(tmp_path, respond, ImageProvider) as (client, app):
            url = await submit(client)
            body = await until(client, url, lambda b: b["status"] != "running")
            artifact = body["generations"][0]["result"]["artifacts"][0]
            content = (await client.get(f"/api/files/{artifact['path']}")).content
            assert content != source
            assert artifact["sha256"] == hashlib.sha256(content).hexdigest()
            assert artifact["size_bytes"] == len(content)
            assert (tmp_path / artifact["path"]).read_bytes() == content
            history = (await client.get("/api/jobs")).json()["jobs"][0]
            assert "artifacts" not in history["generations"][0]
        async with service(tmp_path, respond, ImageProvider) as (client, app):
            restored = (await client.get(url)).json()["generations"][0]["result"]["artifacts"][0]
            assert restored == artifact

    asyncio.run(exercise())


async def fifo_writer(path):
    """Wait until a real helper opens the FIFO for reading, without mocking file I/O."""
    import errno

    async with asyncio.timeout(3):
        while True:
            try:
                return os.open(path, os.O_WRONLY | os.O_NONBLOCK)
            except OSError as error:
                if error.errno not in {errno.ENXIO, errno.ENOENT}:
                    raise
                await asyncio.sleep(0.001)


@pytest.mark.req("SP-GEVANNI-103")
@pytest.mark.req("SP-GEVANNI-104")
@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="requires POSIX FIFO files")
@pytest.mark.parametrize("remove_artifact", [False, True])
def test_helper_finishes_before_artifacts_are_confirmed_or_capacity_is_released(
    tmp_path, monkeypatch, remove_artifact
):
    """A blocked helper holds its slot; unreadable output retains completed status."""

    from test_service_capacity import service as limited_service
    from test_service_capacity import submit as limited_submit

    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")
    sent = []
    folder = tmp_path / "output/v1-1"
    pipe = folder / "bird.json"

    def respond(request):
        if request.method == "POST":
            sent.append(request)
            n = len(sent)
            return httpx.Response(
                200,
                json={"id": str(n), "state": "ready", "images": [{"url": f"https://cdn.test/{n}"}]},
            )
        if request.url.path == "/1":
            os.mkfifo(pipe)
        return httpx.Response(200, content=b"image")

    async def exercise():
        async with limited_service(tmp_path, respond, 1) as (client, app):
            url = await limited_submit(
                client,
                {
                    "app_id": "example-image",
                    "parameters": {"prompt": "Bird"},
                    "output_dir": "output",
                    "slug": "bird",
                    "iterations": 2,
                },
            )
            fd = await fifo_writer(pipe)
            try:
                body = (await client.get(url)).json()
                first = body["generations"][0]
                assert not first["finished"]
                assert first["result"]["artifacts"] == []
                assert len(sent) == 1
                if remove_artifact:
                    (folder / "bird_v1-1-1.png").unlink()
                os.write(fd, b"{}")
            finally:
                os.close(fd)
            body = await until(client, url, lambda b: b["status"] != "running")
            first = body["generations"][0]
            assert first["result"]["status"] == "completed"
            assert len(sent) == 2
            if remove_artifact:
                assert first["result"]["artifacts"] == []
                assert first["artifact_errors"][0]["path"].endswith("bird_v1-1-1.png")
                assert "FileNotFoundError" in first["artifact_errors"][0]["message"]
            else:
                artifact = first["result"]["artifacts"][0]
                assert artifact["sha256"] == hashlib.sha256(b"image").hexdigest()
                assert artifact["size_bytes"] == 5
                assert first["helper_warnings"]  # Invalid image bytes leave output intact.

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-104")
def test_value_only_json_and_external_receipt_have_distinct_integrity_records(
    tmp_path, monkeypatch
):
    """Hash saved non-ASCII JSON; external delivery retains a receipt without downloading."""
    from dataclasses import replace

    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")
    value = {"text": "日本語の値", "nested": [1, "é"]}

    class ValueProvider(ServiceProvider):
        def interpret(self, payload):
            result = super().interpret(payload)
            return replace(result, value=value) if not result.receipt else result

    requests = []

    def respond(request):
        requests.append(request)
        assert request.method == "POST"
        external = json.loads(request.content).get("destination")
        return httpx.Response(
            200,
            json={
                "id": "value",
                "state": "ready",
                **({"destination": external} if external else {}),
            },
        )

    async def exercise():
        async with service(tmp_path, respond, ValueProvider) as (client, app):
            url = await submit(client)
            body = await until(client, url, lambda b: b["status"] != "running")
            artifact = body["generations"][0]["result"]["artifacts"][0]
            data = (tmp_path / artifact["path"]).read_bytes()
            assert json.loads(data) == value
            assert artifact["mime_type"] == "application/json"
            assert artifact["sha256"] == hashlib.sha256(data).hexdigest()
            assert artifact["size_bytes"] == len(data) > len(data.decode())
            url = await submit(
                client, job(parameters={"prompt": "External", "destination": "s3://bucket/key"})
            )
            body = await until(client, url, lambda b: b["status"] != "running")
            result = body["generations"][0]["result"]
            assert result["artifacts"] == []
            assert result["receipt"]["destination"] == "s3://bucket/key"
            assert "sha256" not in result["receipt"] and "size_bytes" not in result["receipt"]
            assert (tmp_path / result["receipt"]["path"]).is_file()
            assert len(requests) == 2

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-104")
def test_jpeg_too_large_for_embedded_record_still_records_original_integrity(tmp_path, monkeypatch):
    """An oversized Exif record leaves a warning and hashes the unchanged JPEG bytes."""
    from dataclasses import replace

    from PIL import Image

    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")
    source = io.BytesIO()
    Image.new("RGB", (2, 2), "blue").save(source, "JPEG")
    original = source.getvalue()

    class JpegProvider(ServiceProvider):
        def interpret(self, payload):
            result = super().interpret(payload)
            return replace(
                result, media=tuple(replace(m, mime_type="image/jpeg") for m in result.media)
            )

    def respond(request):
        return httpx.Response(
            200,
            json={
                "id": "large",
                "state": "ready",
                "images": [{"data": base64.b64encode(original).decode()}],
            },
        )

    async def exercise():
        async with service(tmp_path, respond, JpegProvider) as (client, app):
            url = await submit(client, job(parameters={"prompt": "x" * 70000}))
            body = await until(client, url, lambda b: b["status"] != "running")
            generation = body["generations"][0]
            assert generation["result"]["status"] == "completed"
            assert generation["helper_warnings"]
            artifact = generation["result"]["artifacts"][0]
            assert (tmp_path / artifact["path"]).read_bytes() == original
            assert artifact["sha256"] == hashlib.sha256(original).hexdigest()
            assert artifact["size_bytes"] == len(original)

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-103")
@pytest.mark.req("SP-GEVANNI-104")
@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="requires POSIX FIFO files")
def test_service_close_drains_helper_before_releasing_its_slot(tmp_path, monkeypatch):
    """Shutdown waits for a running helper thread before releasing its execution slot."""

    from test_service_capacity import service as limited_service
    from test_service_capacity import submit as limited_submit

    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")
    pipe = tmp_path / "output/v1-1/bird.json"

    def respond(request):
        if request.method == "POST":
            return httpx.Response(
                200,
                json={"id": "first", "state": "ready", "images": [{"url": "https://cdn.test/1"}]},
            )
        os.mkfifo(pipe)
        return httpx.Response(200, content=b"image")

    async def exercise():
        async with limited_service(tmp_path, respond, 1) as (client, app):
            await limited_submit(client, job())
            fd = await fifo_writer(pipe)
            closing = asyncio.create_task(app.state.jobs.close())
            try:
                await asyncio.sleep(0.01)
                assert not closing.done()
                assert app.state.jobs.capacity.active.total() == 1
                os.write(fd, b"{}")
            finally:
                os.close(fd)
                await asyncio.wait_for(closing, 2)

    asyncio.run(exercise())
