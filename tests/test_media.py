import asyncio

import pytest


@pytest.mark.req("SP-GEVANNI-5")
@pytest.mark.req("SP-GEVANNI-24")
@pytest.mark.req("SP-GEVANNI-30")
def test_shared_storage_saves_wav_and_both_mp3_mime_types_without_changing_bytes(tmp_path):
    """Shared storage preserves WAV and MP3 bytes and chooses their expected extensions."""
    from gevanni.jobs import OutputJob
    from gevanni.media import Media, save_media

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
    from gevanni import ExternalReceipt, Output
    from gevanni.media import Media, save_outputs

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
