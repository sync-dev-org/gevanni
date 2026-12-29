"""Core validation and execution for the December 29 fal audio and Bit Depth models."""

import asyncio
import json

import httpx
import pytest
from task_support import artifact_bytes

from gevanni.core import FalConfig, Job, JobValidationError, Session

MIRELO = "mirelo-ai/sfx2.1"
MUREKA = "mureka/v9.6/generate"
BIT_DEPTH = "topaz/bit-depth/video"
VIDEO_URL = "https://input.test/clip.mp4"


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("model", "parameters", "fields", "fix", "rule_kind"),
    [
        (
            f"{MIRELO}/text-to-audio",
            {"prompt": "A drop of water", "upload_audio_bitrate_kbps": 128},
            ("upload_audio_bitrate_kbps", "upload_audio_format"),
            'Set upload_audio_format to "mp3" or "aac"',
            None,
        ),
        (
            f"{MIRELO}/video-to-audio",
            {"video_url": VIDEO_URL, "upload_audio_format": "mp3", "upload_audio_bitrate_kbps": 33},
            ("upload_audio_bitrate_kbps", "upload_audio_format"),
            "Choose one of",
            None,
        ),
        (
            f"{MIRELO}/video-to-audio",
            {
                "video_url": VIDEO_URL,
                "upload_audio_format": "aac",
                "upload_audio_bitrate_kbps": 257,
            },
            ("upload_audio_bitrate_kbps", "upload_audio_format"),
            "Set upload_audio_bitrate_kbps to 256 or less",
            None,
        ),
        (
            f"{MUREKA}/instrumental",
            {"instrumental_id": "instrumental-1", "duration": 120},
            ("duration", "instrumental_id"),
            "Leave duration or instrumental_id empty.",
            "conflict",
        ),
        (
            f"{MUREKA}/song",
            {"lyrics": "Original words", "styles": ["ambient"]},
            ("styles", "lyrics"),
            "Leave styles or lyrics empty.",
            "conflict",
        ),
        (
            f"{MUREKA}/song",
            {"lyrics": "Original words", "prompt": "a" * 1025},
            ("prompt", "lyrics"),
            "Shorten prompt, or leave lyrics empty.",
            None,
        ),
        (
            f"{MUREKA}/song",
            {"prompt": "An original song", "melody_id": "melody-1"},
            ("melody_id", "prompt"),
            "Leave melody_id or prompt empty.",
            "conflict",
        ),
    ],
)
def test_fal_rejects_documented_parameter_combinations(model, parameters, fields, fix, rule_kind):
    """The fal queue OpenAPI descriptions (2026-12-29) give the encodings and input modes."""
    with pytest.raises(JobValidationError) as caught:
        Session("fal").validate(Job(app_id=model, parameters=parameters))
    issues = caught.value.issues
    assert {issue.location for issue in issues} == {(field,) for field in fields}
    assert len({issue.message for issue in issues}) == 1
    assert {issue.rule_kind for issue in issues} == {rule_kind}
    assert fix in issues[0].message


@pytest.mark.req("SP-GEVANNI-165")
def test_mureka_song_accepts_empty_styles_with_lyrics():
    """The fal queue OpenAPI for Mureka 9.6 Song (2026-12-29) says empty styles are ignored."""
    Session("fal").validate(
        Job(app_id=f"{MUREKA}/song", parameters={"lyrics": "Original words", "styles": []})
    )


@pytest.mark.req("SP-GEVANNI-222")
@pytest.mark.req("SP-GEVANNI-226")
@pytest.mark.req("SP-GEVANNI-49")
@pytest.mark.parametrize("mode", ["song", "instrumental"])
def test_mureka_keeps_each_song_once_and_preserves_the_response(mode):
    """The fal queue OpenAPI (2026-12-29) repeats the first result in its list of songs."""
    app_id = f"{MUREKA}/{mode}"
    first = {
        "audio": {"url": "https://output.test/first.mp3", "content_type": "audio/mpeg"},
        "song_id": "song-1",
        "duration": 120000,
        "lyrics_sections": [{"section_type": "verse", "start": 0}],
    }
    second = {
        "audio": {"url": "https://output.test/second.mp3", "content_type": "audio/mpeg"},
        "song_id": "song-2",
        "duration": 122000,
        "flac_audio": {"url": "https://output.test/second.flac", "content_type": "audio/flac"},
    }
    result_body = {**first, "songs": [first, second]}

    def respond(request):
        if request.method == "POST":
            assert request.url.path == f"/{app_id}"
            assert json.loads(request.content)["num_outputs"] == 2
            return httpx.Response(200, json={"request_id": "req-1", "status": "COMPLETED"})
        if request.url.host == "output.test":
            return httpx.Response(200, content=request.url.path.encode())
        return httpx.Response(200, json=result_body)

    async def exercise():
        async with Session(
            "fal",
            config=FalConfig("synthetic-key", "https://fal.test"),
            transport=httpx.MockTransport(respond),
        ) as session:
            result = await session.run(
                Job(
                    app_id=app_id,
                    parameters={"prompt": "Original musical arrangement", "num_outputs": 2},
                )
            )
            assert result.status == "completed"
            assert result.metadata["songs"] == result_body["songs"]
            assert result.metadata["song_id"] == "song-1"
            assert [await artifact_bytes(artifact) for artifact in result.artifacts] == [
                b"/first.mp3",
                b"/second.mp3",
                b"/second.flac",
            ]

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-222")
@pytest.mark.req("SP-GEVANNI-49")
@pytest.mark.parametrize(
    ("app_id", "output", "arguments"),
    [
        (
            f"{MIRELO}/video-to-audio",
            {
                "audio": [{"url": "data:audio/wav,soundtrack"}],
                "speech": {"audio": {"url": "data:audio/wav,speech"}, "outcome": "speech"},
                "model": "sfx-2.1",
            },
            {"return_speech": True},
        ),
        (BIT_DEPTH, {"video": {"url": "data:video/mp4,converted"}}, {"output_format": "mp4"}),
    ],
)
def test_fal_video_input_uploads_and_keeps_media_and_metadata(tmp_path, app_id, output, arguments):
    """The fal queue OpenAPI (2026-12-29) declares video_url and the media result shape."""
    source = tmp_path / "source.mp4"
    source.write_bytes(b"input-video")
    upload_url = "https://storage.test/upload"
    input_url = "https://storage.test/source.mp4"
    uploads = []

    def respond(request):
        path = request.url.path
        if path.endswith("/storage/upload/initiate"):
            return httpx.Response(200, json={"upload_url": upload_url, "file_url": input_url})
        if request.method == "PUT" and str(request.url) == upload_url:
            uploads.append(request.content)
            return httpx.Response(200)
        if request.method == "POST":
            assert path == f"/{app_id}"
            sent = json.loads(request.content)
            assert sent["video_url"] == input_url
            assert {key: sent[key] for key in arguments} == arguments
            return httpx.Response(200, json={"request_id": "req-1", "status": "COMPLETED"})
        return httpx.Response(200, json=output)

    async def exercise():
        async with Session(
            "fal",
            config=FalConfig("synthetic-key", "https://fal.test"),
            transport=httpx.MockTransport(respond),
        ) as session:
            result = await session.run(
                Job(app_id=app_id, parameters={"video_url": str(source), **arguments})
            )
            assert result.status == "completed"
            assert all(result.metadata[key] == value for key, value in output.items())
            expected = [b"converted"] if app_id == BIT_DEPTH else [b"soundtrack", b"speech"]
            assert [await artifact_bytes(artifact) for artifact in result.artifacts] == expected

    asyncio.run(exercise())
    assert uploads == [b"input-video"]
