"""Artifact previews use a disposable cache without changing stored generations."""

import asyncio
import base64
import io
import os
import sys
import threading

import httpx
import pytest
from test_task_format_boundaries import format_provider
from test_task_queue import service, settled, submit


@pytest.fixture(autouse=True)
def credentials(monkeypatch):
    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")


def image_bytes(format="PNG"):
    image = pytest.importorskip("PIL.Image")
    np = pytest.importorskip("numpy")
    pixels = np.random.default_rng(0).integers(0, 256, (2160, 3840, 3), dtype=np.uint8)
    output = io.BytesIO()
    image.fromarray(pixels).save(output, format=format)
    return output.getvalue()


def image_response(data):
    return httpx.Response(
        200,
        json={"state": "ready", "images": [{"data": base64.b64encode(data).decode()}]},
    )


def assert_jpeg(data):
    image = pytest.importorskip("PIL.Image")
    with image.open(io.BytesIO(data)) as preview:
        assert preview.format == "JPEG"
        assert preview.size == (1024, 576)
        preview.load()


def stored_bytes(directory):
    return {
        path.relative_to(directory).as_posix(): path.read_bytes()
        for path in directory.rglob("*")
        if path.is_file() and len(path.name) == 64
    }


@pytest.mark.req("SP-GEVANNI-141")
@pytest.mark.parametrize(
    "format,mime",
    [("GIF", "image/gif"), ("WEBP", "image/webp"), ("PNG", "image/png")],
    ids=["GIF", "WebP", "APNG"],
)
def test_animated_image_thumbnail_uses_the_first_frame(tmp_path, format, mime):
    """Two-frame GIF, WebP and APNG artifacts return JPEGs showing the first, red frame."""
    image = pytest.importorskip("PIL.Image")
    frames = [image.new("RGB", (1600, 900), color) for color in ("red", "blue")]
    output = io.BytesIO()
    frames[0].save(
        output, format=format, save_all=True, append_images=frames[1:], duration=200, loop=0
    )
    data = output.getvalue()
    with image.open(io.BytesIO(data)) as animation:
        assert animation.n_frames == 2

    async def exercise():
        async with service(
            tmp_path,
            lambda request: image_response(data),
            provider=format_provider(mime, None),
        ) as (client, app):
            url = await submit(client)
            record = await settled(client, app, url)
            artifact_url = record["tasks"][0]["artifacts"][0]["url"]
            preview = await client.get(artifact_url + "/thumbnail")
            assert preview.status_code == 200, preview.text
            assert preview.headers["content-type"] == "image/jpeg"
            assert_jpeg(preview.content)
            with image.open(io.BytesIO(preview.content)) as jpeg:
                red, green, blue = jpeg.getpixel((jpeg.width // 2, jpeg.height // 2))
                assert red > 240 and green < 20 and blue < 20, (red, green, blue)

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-141")
@pytest.mark.parametrize("format,mime", [("PNG", "image/png"), ("JPEG", "image/jpeg")])
def test_thumbnail_is_cached_and_recreated_without_storage_or_record_changes(
    tmp_path, format, mime
):
    """4K artifacts yield small JPEGs; cache reuse and recreation preserve records and originals."""
    data = image_bytes(format)
    root, store_dir = tmp_path / "root", tmp_path / "outside"

    async def exercise():
        async with service(
            root,
            lambda request: image_response(data),
            provider=format_provider(mime, None),
            store_dir=store_dir,
        ) as (client, app):
            url = await submit(client)
            before = await settled(client, app, url)
            artifact = before["tasks"][0]["artifacts"][0]
            original = (await client.get(artifact["url"])).content
            stored = stored_bytes(store_dir)
            with app.state.record_store.connection() as db:
                records = list(db.iterdump())
            cache_dir = root / ".gevanni/thumbnails"
            assert not cache_dir.exists()

            preview = await client.get(artifact["url"] + "/thumbnail")
            assert preview.status_code == 200, preview.text
            assert preview.headers["content-type"] == "image/jpeg"
            assert preview.headers["cache-control"] == "public, max-age=31536000, immutable"
            assert_jpeg(preview.content)
            assert len(preview.content) < len(original)
            key = artifact["digest"].removeprefix("sha256:")
            cache = cache_dir / f"{key}.jpg"
            assert list(cache_dir.iterdir()) == [cache]
            assert cache.read_bytes() == preview.content

            os.utime(cache, ns=(1_000_000_000, 1_000_000_000))
            cached_stat = cache.stat()
            again = await client.get(artifact["url"] + "/thumbnail")
            assert again.status_code == 200
            assert again.content == preview.content
            assert cache.stat().st_ino == cached_stat.st_ino
            assert cache.stat().st_mtime_ns == cached_stat.st_mtime_ns

            cache.unlink()
            recreated = await client.get(artifact["url"] + "/thumbnail")
            assert recreated.status_code == 200
            assert recreated.content == preview.content == cache.read_bytes()
            assert (await client.get(artifact["url"])).content == original
            assert stored_bytes(store_dir) == stored
            assert (await client.get(url)).json() == before
            with app.state.record_store.connection() as db:
                assert list(db.iterdump()) == records
            assert not list((store_dir / "tmp").glob("lend-*"))

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-141")
def test_missing_job_task_or_artifact_has_no_thumbnail(tmp_path):
    """Unknown identifiers and positions return 404 without creating cache entries."""

    async def exercise():
        async with service(tmp_path, lambda request: image_response(b"not an image")) as (
            client,
            app,
        ):
            url = await submit(client)
            await settled(client, app, url)
            for missing in (
                "/api/jobs/unknown/tasks/1/artifacts/1/thumbnail",
                url + "/tasks/2/artifacts/1/thumbnail",
                url + "/tasks/1/artifacts/2/thumbnail",
            ):
                assert (await client.get(missing)).status_code == 404
            assert not (tmp_path / ".gevanni/thumbnails").exists()

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-141")
@pytest.mark.parametrize("mime", ["video/mp4", "audio/wav", "application/json", "image/png"])
def test_non_images_and_unreadable_images_have_no_thumbnail(tmp_path, mime):
    """Video, audio, JSON and corrupt image bytes remain downloadable but have no preview."""

    async def exercise():
        async with service(
            tmp_path,
            lambda request: image_response(b"not an image"),
            provider=format_provider(mime, None),
        ) as (client, app):
            url = await submit(client)
            before = await settled(client, app, url)
            artifact_url = before["tasks"][0]["artifacts"][0]["url"]
            preview = await client.get(artifact_url + "/thumbnail")
            assert preview.status_code == 404, preview.text
            assert (await client.get(artifact_url)).content == b"not an image"
            assert (await client.get(url)).json() == before
            assert not list((tmp_path / ".gevanni/thumbnails").glob("*"))
            assert not list((tmp_path / "store/tmp").glob("lend-*"))

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-141")
@pytest.mark.parametrize("problem", ["missing_media", "encode", "cache_directory", "missing_bytes"])
def test_thumbnail_failure_preserves_tasks_and_other_requests(tmp_path, monkeypatch, problem):
    """Media, encoding, cache and source failures yield 404 without partial files or leases."""
    data = image_bytes()

    async def exercise():
        async with service(tmp_path, lambda request: image_response(data)) as (client, app):
            url = await submit(client)
            before = await settled(client, app, url)
            artifact = before["tasks"][0]["artifacts"][0]
            cache_dir = tmp_path / ".gevanni/thumbnails"
            with monkeypatch.context() as patch:
                if problem == "missing_media":
                    patch.setitem(sys.modules, "cv2", None)
                elif problem == "encode":
                    cv2 = pytest.importorskip("cv2")
                    patch.setattr(cv2, "imencode", lambda *args: (False, None))
                elif problem == "cache_directory":
                    cache_dir.write_bytes(b"occupied")
                else:
                    key = artifact["digest"].removeprefix("sha256:")
                    app.state.input_store.delete(key)

                result = await client.get(artifact["url"] + "/thumbnail")
                assert result.status_code == 404, result.text
                assert (await client.get("/api/jobs")).status_code == 200
                assert (await client.get(url)).json() == before
                if cache_dir.is_dir():
                    assert not list(cache_dir.iterdir())
                assert not list((tmp_path / "store/tmp").glob("lend-*"))

            if problem in {"missing_media", "encode"}:
                recovered = await client.get(artifact["url"] + "/thumbnail")
                assert recovered.status_code == 200
                assert_jpeg(recovered.content)

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-107")
@pytest.mark.req("SP-GEVANNI-141")
def test_cached_thumbnail_respects_the_active_store(tmp_path):
    """Switching stores cannot expose cached previews of artifacts absent from the new store."""
    data = image_bytes()
    root = tmp_path / "root"

    async def exercise():
        async with service(root, lambda request: image_response(data)) as (client, app):
            url = await submit(client)
            before = await settled(client, app, url)
            artifact = before["tasks"][0]["artifacts"][0]
            thumbnail_url = artifact["url"] + "/thumbnail"
            assert (await client.get(thumbnail_url)).status_code == 200
            key = artifact["digest"].removeprefix("sha256:")
            cache = root / f".gevanni/thumbnails/{key}.jpg"
            assert cache.is_file()

        async with service(
            root,
            lambda request: pytest.fail("A completed job must not generate again"),
            store_dir=tmp_path / "other-store",
        ) as (client, app):
            assert (await client.get(artifact["url"])).status_code == 404
            result = await client.get(thumbnail_url)
            assert result.status_code == 404
            assert cache.is_file()
            assert (await client.get(url)).json() == before

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-141")
def test_simultaneous_requests_publish_complete_thumbnail_files(tmp_path, monkeypatch):
    """Concurrent misses return complete JPEGs and leave one final file without temporary files."""
    data = image_bytes()
    cv2 = pytest.importorskip("cv2")
    encode = cv2.imencode
    writers = threading.Barrier(4)

    def encode_together(*args):
        writers.wait(timeout=10)
        return encode(*args)

    async def exercise():
        async with service(tmp_path, lambda request: image_response(data)) as (client, app):
            url = await submit(client)
            before = await settled(client, app, url)
            artifact = before["tasks"][0]["artifacts"][0]
            monkeypatch.setattr(cv2, "imencode", encode_together)
            previews = await asyncio.gather(
                *(client.get(artifact["url"] + "/thumbnail") for _ in range(4))
            )
            assert all(preview.status_code == 200 for preview in previews)
            assert len({preview.content for preview in previews}) == 1
            assert_jpeg(previews[0].content)
            key = artifact["digest"].removeprefix("sha256:")
            cache = tmp_path / f".gevanni/thumbnails/{key}.jpg"
            assert list(cache.parent.iterdir()) == [cache]
            assert cache.read_bytes() == previews[0].content
            assert not list((tmp_path / "store/tmp").glob("lend-*"))

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-141")
def test_thumbnail_generation_keeps_other_requests_responsive(tmp_path, monkeypatch):
    """Image decoding runs outside the event loop while job history continues to respond."""
    data = image_bytes()
    cv2 = pytest.importorskip("cv2")
    decode = cv2.imdecode
    entered, release = threading.Event(), threading.Event()
    decoding_threads = []

    def slow_decode(*args):
        decoding_threads.append(threading.get_ident())
        entered.set()
        assert release.wait(timeout=60), "Image decoding was not released"
        return decode(*args)

    async def exercise():
        loop_thread = threading.get_ident()
        async with service(tmp_path, lambda request: image_response(data)) as (client, app):
            url = await submit(client)
            before = await settled(client, app, url)
            artifact_url = before["tasks"][0]["artifacts"][0]["url"]
            monkeypatch.setattr(cv2, "imdecode", slow_decode)
            preview = asyncio.create_task(client.get(artifact_url + "/thumbnail"))
            try:
                assert await asyncio.to_thread(entered.wait, 30), "Image decoding did not start"
                assert len(decoding_threads) == 1
                assert decoding_threads[0] != loop_thread
                history = await asyncio.wait_for(client.get("/api/jobs"), 30)
                assert history.status_code == 200
                assert not preview.done()
            finally:
                release.set()
                result = await preview
            assert result.status_code == 200
            assert_jpeg(result.content)

    asyncio.run(exercise())
