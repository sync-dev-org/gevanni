"""Export recorded artifacts without changing generation or stored bytes."""

import asyncio

import httpx
import pytest
from test_server_jobs import ServiceProvider
from test_task_format_boundaries import format_provider
from test_task_queue import job, response, service, settled, submit


@pytest.fixture(autouse=True)
def credentials(monkeypatch):
    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")


def stored_bytes(directory):
    return {
        p.relative_to(directory).as_posix(): p.read_bytes()
        for p in directory.rglob("*")
        if p.is_file() and len(p.name) == 64
    }


@pytest.mark.req("SP-GEVANNI-45")
@pytest.mark.req("SP-GEVANNI-70")
def test_export_copies_each_task_artifact_without_generation_or_record_changes(tmp_path):
    """Task/artifact names preserve duplicate outputs and copies are independent of the store."""
    calls = []
    root, store_dir = tmp_path / "root", tmp_path / "outside"

    def respond(request):
        calls.append(request)
        return response(len(calls), duplicate=True)

    async def exercise():
        async with service(root, respond, store_dir=store_dir) as (client, app):
            url = await submit(client, job(iterations=2, max_concurrency=1))
            before = await settled(client, app, url)
            assert before["status"] == "completed"
            original = stored_bytes(store_dir)
            exported = await client.post(url + "/export", json={"directory": "exports/nested"})
            assert exported.status_code == 200, exported.text
            paths = [
                f"exports/nested/{before['id']}/{task}-{artifact}.png"
                for task in (1, 2)
                for artifact in (1, 2)
            ]
            assert exported.json() == {"id": before["id"], "files": paths}
            for name, task in zip(paths, (1, 1, 2, 2), strict=True):
                assert (root / name).read_bytes() == f"generation {task} image 1".encode()
            assert (await client.get(url)).json() == before
            assert len(calls) == 2
            (root / paths[0]).write_bytes(b"edited export")
            assert (root / paths[1]).read_bytes() == b"generation 1 image 1"
            assert stored_bytes(store_dir) == original
            assert not list((store_dir / "tmp").glob("lend-*"))

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-45")
@pytest.mark.req("SP-GEVANNI-51")
@pytest.mark.parametrize(
    "mime,hint,suffix",
    [(None, "glb", ".glb"), ("application/x-opaque", None, ".bin"), ("image/webp", None, ".webp")],
)
def test_export_uses_the_download_extension_for_recorded_formats(
    tmp_path, host_mime_types, mime, hint, suffix
):
    """Recorded formats, provider hints and unknown formats agree on portable delivery names."""

    async def exercise():
        async with service(
            tmp_path, lambda r: response(count=1), provider=format_provider(mime, hint)
        ) as (client, app):
            url = await submit(client)
            before = await settled(client, app, url)
            artifact = before["tasks"][0]["artifacts"][0]
            downloaded = await client.get(artifact["url"])
            exported = await client.post(url + "/export", json={"directory": "exports"})
            assert exported.status_code == 200, exported.text
            name = f"exports/{before['id']}/1-1{suffix}"
            assert exported.json()["files"] == [name]
            assert artifact["filename"].endswith(suffix)
            assert (tmp_path / name).read_bytes() == downloaded.content

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-45")
def test_export_checks_all_collisions_before_writing_any_artifact(tmp_path):
    """A collision on the second output leaves the first absent and keeps all existing bytes."""

    async def exercise():
        async with service(tmp_path, lambda r: response()) as (client, app):
            url = await submit(client)
            before = await settled(client, app, url)
            destination = tmp_path / "exports" / before["id"]
            destination.mkdir(parents=True)
            existing = destination / "1-2.png"
            existing.write_bytes(b"existing export")
            original = stored_bytes(tmp_path / "store")
            result = await client.post(url + "/export", json={"directory": "exports"})
            assert result.status_code == 409, result.text
            assert result.json()["error"]["type"] == "http_error"
            assert not (destination / "1-1.png").exists()
            assert existing.read_bytes() == b"existing export"
            assert stored_bytes(tmp_path / "store") == original
            assert (await client.get(url)).json() == before

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-45")
def test_export_failure_after_first_copy_preserves_existing_files_and_store(tmp_path):
    """Missing bytes during a later copy fail without changing existing files or completion."""

    async def exercise():
        async with service(tmp_path, lambda r: response()) as (client, app):
            url = await submit(client)
            before = await settled(client, app, url)
            key = before["tasks"][0]["artifacts"][1]["digest"].removeprefix("sha256:")
            (tmp_path / "store" / key[:2] / key).unlink()
            original = stored_bytes(tmp_path / "store")
            destination = tmp_path / "exports" / before["id"]
            destination.mkdir(parents=True)
            unrelated = destination / "notes.txt"
            unrelated.write_bytes(b"keep this file")
            result = await client.post(url + "/export", json={"directory": "exports"})
            assert result.status_code == 404, result.text
            assert unrelated.read_bytes() == b"keep this file"
            assert stored_bytes(tmp_path / "store") == original
            assert (await client.get(url)).json() == before
            assert not list((tmp_path / "store/tmp").glob("lend-*"))

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-45")
@pytest.mark.req("SP-GEVANNI-70")
@pytest.mark.parametrize(
    "kind", ["absolute", "parent", "directory-link", "ancestor-link", "job-link", "file-link"]
)
def test_export_rejects_paths_outside_root_and_symlink_destinations(tmp_path, kind):
    """Export never follows a directory or file symlink, including links within root."""
    root, outside = tmp_path / "root", tmp_path / "outside"
    outside.mkdir()
    sentinel = outside / "sentinel.png"
    sentinel.write_bytes(b"outside bytes")

    async def exercise():
        async with service(root, lambda r: response()) as (client, app):
            url = await submit(client)
            before = await settled(client, app, url)
            directory = "exports"
            if kind == "absolute":
                directory = str(outside)
            elif kind == "parent":
                directory = "../outside"
            elif kind in {"directory-link", "ancestor-link"}:
                target = root / "inside" if kind == "directory-link" else outside
                target.mkdir(exist_ok=True)
                (root / "exports").symlink_to(target, target_is_directory=True)
                if kind == "ancestor-link":
                    directory += "/nested"
            else:
                (root / "exports").mkdir()
                destination = root / "exports" / before["id"]
                if kind == "job-link":
                    destination.symlink_to(outside, target_is_directory=True)
                else:
                    destination.mkdir()
                    (destination / "1-1.png").symlink_to(sentinel)
            original = stored_bytes(root / "store")
            result = await client.post(url + "/export", json={"directory": directory})
            assert result.status_code == 403, result.text
            assert sentinel.read_bytes() == b"outside bytes"
            assert sorted(p.name for p in outside.iterdir()) == ["sentinel.png"]
            assert stored_bytes(root / "store") == original
            assert (await client.get(url)).json() == before

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-45")
@pytest.mark.req("SP-GEVANNI-120")
@pytest.mark.parametrize("origin", ["https://unrelated.test", "null"])
def test_export_checks_origin_before_writing_and_accepts_local_clients(tmp_path, origin):
    """Foreign and opaque origins cannot export; absent and matching origins can export."""

    async def exercise():
        async with service(tmp_path, lambda r: response()) as (client, app):
            url = await submit(client)
            await settled(client, app, url)
            rejected = await client.post(
                url + "/export", json={"directory": "rejected"}, headers={"Origin": origin}
            )
            assert rejected.status_code == 403
            assert not (tmp_path / "rejected").exists()
            for name, headers in (("absent", {}), ("matching", {"Origin": "http://service.test"})):
                accepted = await client.post(
                    url + "/export", json={"directory": name}, headers=headers
                )
                assert accepted.status_code == 200, accepted.text
                assert all((tmp_path / p).is_file() for p in accepted.json()["files"])

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-45")
@pytest.mark.req("SP-GEVANNI-86")
def test_deleted_jobs_cannot_be_exported(tmp_path):
    """Deleting a job ends export by its ID while retaining the stored artifact bytes."""

    async def exercise():
        async with service(tmp_path, lambda r: response()) as (client, app):
            url = await submit(client)
            await settled(client, app, url)
            original = stored_bytes(tmp_path / "store")
            assert (await client.delete(url)).status_code == 204
            result = await client.post(url + "/export", json={"directory": "exports"})
            assert result.status_code == 404, result.text
            assert not (tmp_path / "exports").exists()
            assert stored_bytes(tmp_path / "store") == original

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-45")
def test_export_skips_receipts_that_have_no_stored_bytes(tmp_path):
    """An external delivery has no file to copy, so export returns an empty file list."""

    async def exercise():
        async with service(
            tmp_path,
            lambda r: httpx.Response(
                200, json={"id": "external", "state": "ready", "destination": "s3://media/output"}
            ),
            provider=ServiceProvider,
        ) as (client, app):
            url = await submit(
                client,
                job(parameters={"prompt": "Bird", "destination": "s3://media/output"}),
            )
            before = await settled(client, app, url)
            assert before["status"] == "completed"
            assert "receipt" in before["tasks"][0]["artifacts"][0]
            exported = await client.post(url + "/export", json={"directory": "exports"})
            assert exported.status_code == 200, exported.text
            assert exported.json() == {"id": before["id"], "files": []}
            assert not (tmp_path / "exports").exists()
            assert (await client.get(url)).json() == before

    asyncio.run(exercise())
