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
