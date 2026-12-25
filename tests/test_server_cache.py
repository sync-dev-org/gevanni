import asyncio
from hashlib import sha256

import pytest

from gevanni.server import ProviderResult, ResultArtifact, ResultDelivery
from gevanni.server.cache import CacheCapacityError, DiskCache
from gevanni.server.failures import CacheInUseError

DAY = 24 * 60 * 60


async def chunks(*parts):
    for part in parts:
        yield part


def delivery(*contents):
    return ResultDelivery(
        ProviderResult("completed", "request", None, None, {}),
        tuple(
            ResultArtifact(number, "image/png", ".png", chunks(content))
            for number, content in enumerate(contents, 1)
        ),
    )


def cache(root, clock, *, max_bytes=100):
    return DiskCache(
        root,
        max_bytes=max_bytes,
        artifact_url=lambda key: f"/api/artifacts/{key}",
        clock=lambda: clock[0],
    )


def cache_id(url):
    return url.rsplit("/", 1)[1]


@pytest.mark.req("SP-GEVANNI-70")
@pytest.mark.req("SP-GEVANNI-180")
@pytest.mark.req("SP-GEVANNI-192")
def test_artifact_urls_survive_restart_until_expiry_and_open_reads_finish(tmp_path):
    """Each ordered artifact stays available after restart and an open read survives expiry."""
    clock = [1_000]
    stored = cache(tmp_path, clock)
    ack = asyncio.run(stored(delivery(b"first", b"second", b"first")))
    keys = [cache_id(url) for url in ack.artifact_refs]
    assert len(set(keys)) == 3

    clock[0] += DAY - 1
    stored.close()
    restarted = cache(tmp_path, clock)
    for key, expected in zip(keys, (b"first", b"second", b"first"), strict=True):
        with restarted.open_artifact(key) as artifact:
            assert artifact.path.name == key
            assert artifact.path.read_bytes() == expected
            assert artifact.mime_type == "image/png"
            assert artifact.extension_hint == ".png"

    with restarted.open_artifact(keys[0]) as artifact:
        clock[0] += 1
        restarted.sweep()
        with pytest.raises(FileNotFoundError), restarted.open_artifact(keys[0]):
            pytest.fail("an expired result was offered to a new reader")
        assert artifact.path.read_bytes() == b"first"
    assert not artifact.path.exists()


@pytest.mark.req("SP-GEVANNI-177")
@pytest.mark.req("SP-GEVANNI-192")
def test_capacity_refusal_preserves_unexpired_results_and_rolls_back_partial_delivery(tmp_path):
    """A failed delivery releases its partial files and preserves the earlier result."""
    clock = [1_000]
    stored = cache(tmp_path, clock, max_bytes=8)
    ack = asyncio.run(stored(delivery(b"hold")))
    key = cache_id(ack.artifact_refs[0])
    clock[0] += 10
    with pytest.raises(CacheCapacityError):
        asyncio.run(stored(delivery(b"abc", b"def")))
    with stored.open_artifact(key) as artifact:
        assert artifact.path.read_bytes() == b"hold"
    later = asyncio.run(stored(delivery(b"fits")))
    assert later.artifact_refs[0] != ack.artifact_refs[0]
    clock[0] = 1_000 + DAY
    stored.sweep()
    asyncio.run(stored(delivery(b"free")))


@pytest.mark.req("SP-GEVANNI-69")
@pytest.mark.req("SP-GEVANNI-181")
def test_input_expiry_starts_after_writing_and_waits_for_every_borrower(tmp_path):
    """Expired uploads refuse new jobs while accepted borrowers can still read their input."""
    clock = [1_000]
    stored = cache(tmp_path, clock)

    async def upload():
        yield b"first"
        clock[0] += 30
        yield b"second"

    entry = asyncio.run(stored.store_input(upload(), filename="input.txt", mime_type="text/plain"))
    assert entry.digest == f"sha256:{sha256(b'firstsecond').hexdigest()}"
    assert entry.size == 11
    clock[0] = 1_000 + DAY
    with stored.open_input(entry.key), stored.open_input(entry.key) as other:
        assert other.filename == "input.txt"
        clock[0] += 30
        stored.sweep()
        with pytest.raises(FileNotFoundError), stored.open_input(entry.key):
            pytest.fail("an expired input was offered to a new job")
        assert other.path.read_bytes() == b"firstsecond"
    assert not entry.path.exists()


@pytest.mark.req("SP-GEVANNI-177")
def test_concurrent_writes_share_the_same_capacity(tmp_path):
    """An upload cannot spend bytes already reserved by an unfinished result."""
    stored = cache(tmp_path, [1_000], max_bytes=8)

    async def exercise():
        staging = asyncio.Event()
        resume = asyncio.Event()

        async def output():
            yield b"12345"
            staging.set()
            await resume.wait()
            yield b"6"

        writing = asyncio.create_task(
            stored(
                ResultDelivery(
                    ProviderResult("completed", "request", None, None, {}),
                    (ResultArtifact(1, "text/plain", ".txt", output()),),
                )
            )
        )
        await asyncio.wait_for(staging.wait(), timeout=5)
        try:
            with pytest.raises(CacheCapacityError):
                await stored.store_input(chunks(b"1234"), filename="input", mime_type="text/plain")
        finally:
            resume.set()
            await writing

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-181")
@pytest.mark.req("SP-GEVANNI-228")
def test_second_cache_is_refused_until_the_first_closes_and_keeps_its_files(tmp_path):
    """The owner finishes its write and keeps a borrowed input; its successor removes leftovers."""
    clock = [1_000]
    owner = cache(tmp_path, clock)
    entry = asyncio.run(owner.store_input(chunks(b"in"), filename="in", mime_type="text/plain"))

    async def output():
        yield b"first"
        with pytest.raises(CacheInUseError):
            cache(tmp_path, clock)
        yield b"second"

    result = ResultDelivery(
        ProviderResult("completed", None, None, None, {}),
        (ResultArtifact(1, "text/plain", ".txt", output()),),
    )
    with owner.open_input(entry.key) as borrowed:
        clock[0] += DAY
        ack = asyncio.run(owner(result))
        assert borrowed.path.read_bytes() == b"in"
    owner.close()

    leftover = tmp_path / ".pending-interrupted"
    leftover.mkdir()
    successor = cache(tmp_path, clock)
    assert not leftover.exists()
    with successor.open_artifact(cache_id(ack.artifact_refs[0])) as artifact:
        assert artifact.path.read_bytes() == b"firstsecond"


@pytest.mark.req("SP-GEVANNI-72")
@pytest.mark.req("SP-GEVANNI-180")
@pytest.mark.parametrize("metadata", [None, b""], ids=["missing", "empty"])
def test_restart_removes_an_incomplete_item_and_serves_the_others(tmp_path, caplog, metadata):
    """An item without readable metadata neither blocks startup nor uses the cache capacity."""
    clock = [1_000]
    stored = cache(tmp_path, clock)
    ack = asyncio.run(stored(delivery(b"broken", b"kept")))
    broken, kept = map(cache_id, ack.artifact_refs)
    stored.close()
    path = tmp_path / broken / "metadata.json"
    if metadata is None:
        path.unlink()
    else:
        path.write_bytes(metadata)

    restarted = cache(tmp_path, clock, max_bytes=8)
    assert not path.parent.exists()
    assert "incomplete item" in caplog.text
    with restarted.open_artifact(kept) as artifact:
        assert artifact.path.read_bytes() == b"kept"
    asyncio.run(restarted(delivery(b"room")))


@pytest.mark.req("SP-GEVANNI-72")
def test_restart_continues_when_leftovers_cannot_be_removed(tmp_path):
    """Items the service may not delete do not stop it from accepting results."""
    leftovers = [tmp_path / ".pending-interrupted", tmp_path / ("0" * 32)]
    for directory in leftovers:
        directory.mkdir()
        (directory / "content").write_bytes(b"partial")
        directory.chmod(0o500)
    try:
        asyncio.run(cache(tmp_path, [1_000])(delivery(b"new")))
    finally:
        for directory in leftovers:
            if directory.exists():
                directory.chmod(0o700)
