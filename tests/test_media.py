import asyncio
import json
import os
import stat
from pathlib import Path
from types import SimpleNamespace

import pytest

from gevanni.server import ExternalReceipt, Output
from gevanni.server import media as storage


@pytest.fixture
def storage_operations(monkeypatch):
    """Trace OS boundaries while retaining real temporary files and directories."""
    trace = SimpleNamespace(events=[], files=[], closed=[], directories={}, cleanup_error=None)
    original_temporary = storage.tempfile.NamedTemporaryFile
    original_unlink = Path.unlink

    def temporary_file(*args, **kwargs):
        file = original_temporary(*args, **kwargs)
        trace.files.append(file)
        return file

    def open_directory(path, flags):
        descriptor = os.open(path, flags)
        trace.directories[descriptor] = Path(path)
        return descriptor

    def close_directory(descriptor):
        os.close(descriptor)
        del trace.directories[descriptor]

    def sync(descriptor):
        directory = stat.S_ISDIR(os.fstat(descriptor).st_mode)
        path = trace.directories[descriptor] if directory else Path(trace.files[-1].name)
        trace.events.append(("directory-sync" if directory else "file-sync", path))
        os.fsync(descriptor)

    def link(source, target):
        trace.closed.append(("link", trace.files[-1].closed))
        trace.events.append(("link", target))
        os.link(source, target)

    def unlink(path, *args, **kwargs):
        if path.name.startswith(".gevanni-"):
            trace.closed.append(("cleanup", trace.files[-1].closed))
            trace.events.append(("cleanup", path))
            if trace.cleanup_error is not None:
                raise trace.cleanup_error
        return original_unlink(path, *args, **kwargs)

    trace.os = SimpleNamespace(
        name="posix",
        O_RDONLY=os.O_RDONLY,
        open=open_directory,
        close=close_directory,
        fsync=sync,
        link=link,
    )
    monkeypatch.setattr(storage, "os", trace.os)
    monkeypatch.setattr(storage.tempfile, "NamedTemporaryFile", temporary_file)
    monkeypatch.setattr(Path, "unlink", unlink)
    return trace


async def no_download(url):
    raise AssertionError("Inline media must not be downloaded")


@pytest.mark.req("SP-GEVANNI-5")
@pytest.mark.req("SP-GEVANNI-24")
@pytest.mark.req("SP-GEVANNI-30")
def test_shared_storage_saves_wav_and_both_mp3_mime_types_without_changing_bytes(tmp_path):
    """Shared storage preserves WAV and MP3 bytes and chooses their expected extensions."""
    from gevanni.server.media import Media, save_media
    from gevanni.server.schema import OutputJob

    job = OutputJob(app_id="audio-model", output_dir=tmp_path / "output", slug="music")
    data = [b"RIFF WAV audio", b"first MP3 audio", b"second MP3 audio"]
    media = [
        Media(mime_type=mime, data=value)
        for mime, value in zip(("audio/wav", "audio/mp3", "audio/mpeg"), data, strict=True)
    ]

    async def download(url):
        raise AssertionError("Inline audio must not be downloaded")

    paths = asyncio.run(save_media(job, media, take=1, download=download))
    assert paths == [
        tmp_path / "output/v1-1/music_v1-1-1.wav",
        tmp_path / "output/v1-1/music_v1-1-2.mp3",
        tmp_path / "output/v1-1/music_v1-1-3.mp3",
    ]
    assert [path.read_bytes() for path in paths] == data
    assert sorted(paths[0].parent.iterdir()) == paths


@pytest.mark.req("SP-GEVANNI-45")
@pytest.mark.parametrize(
    ("folder", "identity"),
    [
        ("G-0001_demo", "G-0001_demo"),
        ("G-1234_作品", "G-1234_作品"),
        ("demo", "music"),
        ("G-001_demo", "music"),
        ("G-00001_demo", "music"),
        ("G-0001_", "music"),
    ],
)
def test_storage_uses_parent_identity_for_media_and_external_receipts(tmp_path, folder, identity):
    """Media and delivery receipts share the parent folder identity or the job slug."""
    from gevanni.server import ExternalReceipt, Output
    from gevanni.server.media import Media, save_outputs

    output = Output(output_dir=tmp_path / folder / "output", slug="music", version=2)

    async def download(url):
        raise AssertionError("Inline media must not be downloaded")

    paths, receipt = asyncio.run(
        save_outputs(
            output,
            [Media("image/png", data=b"image")],
            take=3,
            download=download,
            receipt=ExternalReceipt("s3://bucket/image.png"),
            request_id="accepted-id",
        )
    )
    folder = output.output_dir / "v2-3"
    assert paths == [folder / f"{identity}_v2-3-1.png"]
    assert paths[0].read_bytes() == b"image"
    assert receipt.file_path == folder / f"{identity}_v2-3.external.json"
    assert receipt.file_path.is_file()


@pytest.mark.req("SP-GEVANNI-63")
@pytest.mark.req("SP-GEVANNI-101")
@pytest.mark.parametrize("cleanup_fails", [False, True])
def test_publication_closes_before_link_and_cleanup_then_syncs_directory(
    tmp_path, storage_operations, caplog, cleanup_fails
):
    """Complete output is published after close and synced even when cleanup only warns."""
    trace = storage_operations
    if cleanup_fails:
        trace.cleanup_error = PermissionError("temporary name is in use")
    path = tmp_path / "output.png"

    storage._save_file(path, b"complete image")

    temporary = Path(trace.files[0].name)
    assert path.read_bytes() == b"complete image"
    assert trace.closed == [("link", True), ("cleanup", True)]
    assert trace.events == [
        ("file-sync", temporary),
        ("link", path),
        ("cleanup", temporary),
        ("directory-sync", tmp_path),
    ]
    assert temporary.exists() is cleanup_fails
    assert trace.directories == {}
    if cleanup_fails:
        assert any(
            record.levelname == "WARNING" and str(temporary) in record.getMessage()
            for record in caplog.records
        )


@pytest.mark.req("SP-GEVANNI-63")
@pytest.mark.parametrize("failure", ["file-sync", "link", "directory-sync"])
@pytest.mark.parametrize("cleanup_fails", [False, True])
def test_storage_failures_survive_cleanup_errors(
    tmp_path, monkeypatch, storage_operations, failure, cleanup_fails
):
    """Saving reports the original sync or publication error even if cleanup also fails."""
    trace = storage_operations
    error = OSError(f"{failure} failed")
    if cleanup_fails:
        trace.cleanup_error = PermissionError("temporary name is in use")
    original_sync, original_link = trace.os.fsync, trace.os.link

    def sync(descriptor):
        directory = stat.S_ISDIR(os.fstat(descriptor).st_mode)
        if failure == ("directory-sync" if directory else "file-sync"):
            raise error
        original_sync(descriptor)

    def link(source, target):
        if failure == "link":
            raise error
        original_link(source, target)

    monkeypatch.setattr(trace.os, "fsync", sync)
    monkeypatch.setattr(trace.os, "link", link)
    path = tmp_path / "output.png"
    with pytest.raises(OSError) as caught:
        storage._save_file(path, b"complete image")
    assert caught.value is error
    assert trace.files[0].closed
    assert trace.closed[-1] == ("cleanup", True)
    assert trace.directories == {}
    if failure == "directory-sync":
        assert path.read_bytes() == b"complete image"
    else:
        assert not path.exists()


@pytest.mark.req("SP-GEVANNI-63")
def test_directory_open_failure_is_a_save_failure(tmp_path, monkeypatch, storage_operations):
    """Failure to open the containing directory leaves the complete file and reports failure."""
    error = PermissionError("cannot open directory")

    def fail_open(path, flags):
        raise error

    monkeypatch.setattr(storage_operations.os, "open", fail_open)
    path = tmp_path / "output.png"
    with pytest.raises(PermissionError) as caught:
        storage._save_file(path, b"complete image")
    assert caught.value is error
    assert path.read_bytes() == b"complete image"
    assert not Path(storage_operations.files[0].name).exists()


@pytest.mark.req("SP-GEVANNI-45")
def test_existing_output_is_never_replaced(tmp_path, storage_operations):
    """An existing output retains its original bytes when publication collides."""
    path = tmp_path / "output.png"
    path.write_bytes(b"original image")
    with pytest.raises(FileExistsError):
        storage._save_file(path, b"new image")
    assert path.read_bytes() == b"original image"
    assert not Path(storage_operations.files[0].name).exists()


@pytest.mark.req("SP-GEVANNI-101")
def test_windows_skips_only_directory_sync(tmp_path, storage_operations):
    """Windows retains file sync and closed-file cleanup while omitting directory opens."""
    trace = storage_operations
    trace.os.name = "nt"
    output = Output(output_dir=tmp_path / "nested/output", slug="image")
    paths, _ = asyncio.run(
        storage.save_outputs(
            output, [storage.Media("image/png", data=b"image")], take=1, download=no_download
        )
    )
    assert paths[0].read_bytes() == b"image"
    assert [event for event, _ in trace.events] == ["file-sync", "link", "cleanup"]
    assert trace.closed == [("link", True), ("cleanup", True)]
    assert trace.directories == {}


@pytest.mark.req("SP-GEVANNI-44")
@pytest.mark.req("SP-GEVANNI-45")
@pytest.mark.parametrize("layout", ["direct", "reserved", "matrix", "receipt"])
def test_new_output_directories_and_published_names_are_synced(
    tmp_path, storage_operations, layout
):
    """Direct saves, service reservations, matrix cells and receipts sync each new folder entry."""
    from test_matrix import MatrixProvider, matrix_job

    from gevanni.server import Job, Session

    trace = storage_operations
    output = Output(output_dir=tmp_path / "new/outer/output", slug="image")
    media = [] if layout == "receipt" else [storage.Media("image/png", data=b"image")]
    receipt = ExternalReceipt("s3://bucket/image.png") if layout == "receipt" else None

    async def exercise():
        if layout in {"reserved", "matrix"}:
            job = (
                matrix_job({"field": "prompt", "values": ["A"]})
                if layout == "matrix"
                else Job(app_id="example-image", parameters={"prompt": "Bird"})
            )
            plan = Session(MatrixProvider).expand(job, output=output)
            async with plan as units:
                if layout == "reserved":
                    units = plan._reserve_plain()
                # This folder already exists when the provider returns its output.
                assert (output.output_dir / ("c1-v1-1" if layout == "matrix" else "v1-1")).is_dir()
                unit = units[0]
                return await storage.save_outputs(
                    output, media, take=unit.take, cell=unit.cell, reuse=True, download=no_download
                )
        return await storage.save_outputs(
            output, media, take=1, download=no_download, receipt=receipt
        )

    paths, saved_receipt = asyncio.run(exercise())
    folder = output.output_dir / ("c1-v1-1" if layout == "matrix" else "v1-1")
    assert [path for event, path in trace.events if event == "directory-sync"] == [
        tmp_path,
        tmp_path / "new",
        tmp_path / "new/outer",
        output.output_dir,
        folder,
    ]
    assert trace.events[-1] == ("directory-sync", folder)
    if layout == "receipt":
        assert paths == []
        assert saved_receipt.file_path == folder / "image_v1-1.external.json"
        assert json.loads(saved_receipt.file_path.read_text())["destination"] == receipt.destination
    else:
        assert paths[0].read_bytes() == b"image"
