"""Synthetic Gemini API response shapes for the image, speech and music models."""

import asyncio
import base64
import json
import wave
from io import BytesIO
from pathlib import Path

import httpx
import pytest
from server_fixtures import upload_input
from typer.testing import CliRunner

from gevanni.core import Session

IMAGE_SETTINGS = [
    ("gemini-3-pro-image", {"aspect_ratio": "1:4", "image_size": "2K"}, False),
    ("gemini-3.1-flash-image", {"aspect_ratio": "16:9", "image_size": "512"}, True),
    ("gemini-3.1-flash-lite-image", {"aspect_ratio": "21:9", "image_size": "1K"}, True),
    ("gemini-2.5-flash-image", {"aspect_ratio": "3:2"}, False),
]
IMAGE_MODELS = [row[0] for row in IMAGE_SETTINGS]
TTS_MODELS = ["gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts"]
MUSIC_MODELS = ["lyria-3-pro-preview", "lyria-3-clip-preview", "lyria-3.5"]
SPEAKERS = [{"name": "Joe", "voice": "Puck"}, {"name": "Jane", "voice": "Kore"}]
TURNS = [
    {"speaker": "Joe", "text": "Hello!"},
    {"speaker": "Jane", "text": "こんにちは。", "style": "excited"},
    {"speaker": "Joe", "text": "Good morning.", "style": "calm"},
]


def inline(kind, mime, data):
    return {"type": kind, "mime_type": mime, "data": base64.b64encode(data).decode()}


def interaction(model, *contents):
    return {
        "id": "generated-001",
        "model": model,
        "status": "completed",
        "steps": [
            {"type": "thought", "content": [inline("image", "image/png", b"thought")]},
            *[{"type": "model_output", "content": content} for content in contents],
        ],
    }


@pytest.fixture
def wav():
    stream = BytesIO()
    with wave.open(stream, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(24000)
        audio.writeframes(b"\x01\x00\x02\x00")
    return stream.getvalue()


@pytest.fixture
def gemini_cli(monkeypatch, create_cli):
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-gemini-key")
    monkeypatch.setenv("GOOGLE_GEMINI_BASE_URL", "https://gemini.test/")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "test-project")

    requests = []
    body = None

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json=body)

    app = create_cli(transport=httpx.MockTransport(respond))

    def exercise(path, response, operation="run", provider="gemini"):
        nonlocal body
        body = response
        args = [provider, operation, "-c", str(path)]
        result = CliRunner().invoke(app, args)
        result.client = create_cli.service().client
        return result, requests

    exercise.upload = lambda path: upload_input(create_cli.service().client, path)
    return exercise


def saved(result):
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    task = payload["tasks"][0]
    assert task["status"] == "completed"
    assert task["provider_result"]["request_id"] == "generated-001"
    return [
        (Path(a["filename"]).suffix, result.client.get(a["url"]).content) for a in task["artifacts"]
    ]


@pytest.mark.req("SP-GEVANNI-4")
@pytest.mark.req("SP-GEVANNI-5")
@pytest.mark.req("SP-GEVANNI-25")
@pytest.mark.req("SP-GEVANNI-219")
@pytest.mark.req("SP-GEVANNI-43")
@pytest.mark.parametrize("model,settings,video", IMAGE_SETTINGS)
@pytest.mark.parametrize("seed", [None, 0, 42])
@pytest.mark.req("SP-GEVANNI-56")
@pytest.mark.req("SP-GEVANNI-58")
def test_gemini_images_send_geometry_media_and_seed_and_save_only_images(
    tmp_path, write_job, gemini_cli, model, settings, video, seed
):
    """Each added image model sends its supported settings and saves images without commentary."""
    (tmp_path / "ref.png").write_bytes(b"reference")
    parameters = {
        "prompt": "A robot",
        "images": [gemini_cli.upload(tmp_path / "ref.png")],
        **settings,
    }
    content = [{"type": "text", "text": "A robot"}, inline("image", "image/png", b"reference")]
    if video:
        (tmp_path / "ref.mp4").write_bytes(b"video input")
        parameters["videos"] = [gemini_cli.upload(tmp_path / "ref.mp4")]
        content.append(inline("video", "video/mp4", b"video input"))
    if seed is not None:
        parameters["seed"] = seed
    path = write_job(model, parameters)
    original = path.read_bytes()
    response = interaction(
        model,
        [{"type": "text", "text": "Here is an image."}],
        [inline("image", "image/jpeg", b"first"), {"type": "text", "text": "Commentary"}],
        [inline("image", "image/png", b"second")],
    )
    result, requests = gemini_cli(path, response)
    assert saved(result) == [(".jpg", b"first"), (".png", b"second")]
    assert len(requests) == 1
    request = requests[0]
    assert request.method == "POST"
    assert str(request.url) == "https://gemini.test/v1beta/interactions"
    assert request.headers["x-goog-api-key"] == "synthetic-gemini-key"
    expected = {
        "model": model,
        "input": [{"type": "user_input", "content": content}],
        "response_format": {"type": "image", **settings},
    }
    task_seed = json.loads(result.stdout)["tasks"][0]["seed"]
    if model == "gemini-2.5-flash-image":
        assert task_seed is None
        if seed is not None:
            expected["generation_config"] = {"seed": seed}
    else:
        if seed is None:
            assert 0 <= task_seed <= 2**31 - 1
        else:
            assert task_seed == seed
        expected["generation_config"] = {"seed": task_seed}
    assert json.loads(request.content) == expected
    assert path.read_bytes() == original


@pytest.mark.req("SP-GEVANNI-4")
@pytest.mark.req("SP-GEVANNI-5")
@pytest.mark.req("SP-GEVANNI-219")
@pytest.mark.parametrize("model", TTS_MODELS)
@pytest.mark.parametrize("voice", [None, "Kore"])
@pytest.mark.parametrize("style", [None, "cheerful"])
@pytest.mark.req("SP-GEVANNI-56")
@pytest.mark.req("SP-GEVANNI-58")
def test_gemini_tts_maps_optional_voice_and_style_and_saves_the_returned_wav(
    write_job, gemini_cli, wav, model, voice, style
):
    """Single-speaker TTS keeps spoken text intact, maps metadata and preserves WAV bytes."""
    parameters = {"prompt": "こんにちは。"}
    part = {"type": "text", "text": "こんにちは。"}
    if voice is not None:
        parameters["voice"] = voice
    if style is not None:
        parameters["style"] = style
        part["annotations"] = [{"type": "speech_metadata", "style": style}]
    path = write_job(model, parameters)
    result, requests = gemini_cli(path, interaction(model, [inline("audio", "audio/wav", wav)]))
    assert saved(result) == [(".wav", wav)]
    assert len(requests) == 1
    expected = {
        "model": model,
        "input": [{"type": "user_input", "content": [part]}],
        "response_format": {"type": "audio"},
    }
    if voice is not None:
        expected["generation_config"] = {"speech_config": [{"voice": voice}]}
    assert json.loads(requests[0].content) == expected


@pytest.mark.req("SP-GEVANNI-4")
@pytest.mark.req("SP-GEVANNI-5")
@pytest.mark.req("SP-GEVANNI-25")
@pytest.mark.req("SP-GEVANNI-219")
@pytest.mark.parametrize("model", TTS_MODELS)
@pytest.mark.req("SP-GEVANNI-56")
@pytest.mark.req("SP-GEVANNI-58")
def test_gemini_tts_maps_two_speakers_and_keeps_turns_and_styles_in_order(
    write_job, gemini_cli, wav, model
):
    """Dialogue TTS maps voices by name and sends ordered utterances with their own annotations."""
    path = write_job(model, {"speakers": SPEAKERS, "turns": TURNS})
    result, requests = gemini_cli(path, interaction(model, [inline("audio", "audio/wav", wav)]))
    assert saved(result) == [(".wav", wav)]
    assert len(requests) == 1
    assert json.loads(requests[0].content) == {
        "model": model,
        "input": [
            {
                "type": "user_input",
                "content": [
                    {
                        "type": "text",
                        "text": turn["text"],
                        "annotations": [
                            {
                                "type": "speech_metadata",
                                "speaker": turn["speaker"],
                                **({"style": turn["style"]} if "style" in turn else {}),
                            }
                        ],
                    }
                    for turn in TURNS
                ],
            }
        ],
        "response_format": {"type": "audio"},
        "generation_config": {
            "speech_config": {
                "speakers": [{"speaker": s["name"], "voice": s["voice"]} for s in SPEAKERS]
            }
        },
    }


@pytest.mark.req("SP-GEVANNI-4")
@pytest.mark.req("SP-GEVANNI-5")
@pytest.mark.req("SP-GEVANNI-219")
@pytest.mark.req("SP-GEVANNI-33")
@pytest.mark.parametrize("model", MUSIC_MODELS)
@pytest.mark.parametrize("images", [False, True])
@pytest.mark.req("SP-GEVANNI-56")
@pytest.mark.req("SP-GEVANNI-58")
def test_gemini_music_sends_prompt_and_optional_images_and_saves_mp3_and_all_text(
    tmp_path, write_job, gemini_cli, model, images
):
    """Music sends the requested model unchanged and saves MP3 plus each full lyrics content."""
    parameters = {"prompt": "A folk song at 100 BPM, 40 seconds long"}
    content = [{"type": "text", "text": parameters["prompt"]}]
    if images:
        (tmp_path / "ref.png").write_bytes(b"reference")
        parameters["images"] = [gemini_cli.upload(tmp_path / "ref.png")]
        content.append(inline("image", "image/png", b"reference"))
    path = write_job(model, parameters)
    # The API resolves lyria-3-pro-preview to lyria-3.5 in observed responses.
    response = interaction(
        "lyria-3.5" if model == "lyria-3-pro-preview" else model,
        [{"type": "text", "text": "歌詞\nverse"}],
        [inline("audio", "audio/mpeg", b"ID3 music"), {"type": "text", "text": "Description"}],
    )
    result, requests = gemini_cli(path, response)
    assert saved(result) == [
        (".txt", "歌詞\nverse".encode()),
        (".mp3", b"ID3 music"),
        (".txt", b"Description"),
    ]
    assert len(requests) == 1
    assert json.loads(requests[0].content) == {
        "model": model,
        "input": [{"type": "user_input", "content": content}],
    }


@pytest.mark.req("SP-GEVANNI-219")
@pytest.mark.req("SP-GEVANNI-221")
def test_lyria4_rest_schema_exposes_its_music_inputs(gemini_cli, create_cli):
    """Gemini lists Lyria 4 with its prompt, audio reference, edit and output fields."""
    client = create_cli.service().client
    assert (
        "lyria-4" in client.get("/api/providers/gemini/models").raise_for_status().json()["models"]
    )
    assert (
        "lyria-4"
        not in client.get("/api/providers/vertex-ai/models").raise_for_status().json()["models"]
    )
    response = client.get("/api/providers/gemini/schema", params={"model": "lyria-4"})
    schema = response.raise_for_status().json()
    assert schema["required"] == ["prompt"]
    assert schema["additionalProperties"] is False
    fields = schema["properties"]
    assert set(fields) == {"prompt", "reference_audio", "previous_interaction_id", "output_format"}
    assert {"type": "string", "format": "path"} in fields["reference_audio"]["anyOf"]
    assert {"type": "string", "minLength": 1} in fields["previous_interaction_id"]["anyOf"]
    assert fields["output_format"]["enum"] == ["mp3", "wav"]
    assert fields["output_format"]["default"] == "mp3"


@pytest.mark.req("SP-GEVANNI-221")
@pytest.mark.req("SP-GEVANNI-33")
@pytest.mark.parametrize(
    "reference_format,options,request_options,output_mime,output_extension",
    [
        (None, {}, {}, "audio/mpeg", ".mp3"),
        (None, {"output_format": "mp3"}, {}, "audio/mpeg", ".mp3"),
        ("wav", {}, {}, "audio/mpeg", ".mp3"),
        ("mp3", {}, {}, "audio/mpeg", ".mp3"),
        (
            None,
            {"output_format": "wav"},
            {"response_format": {"type": "audio", "mime_type": "audio/wav"}},
            "audio/wav",
            ".wav",
        ),
        (
            None,
            {"previous_interaction_id": "previous-song"},
            {"previous_interaction_id": "previous-song"},
            "audio/mpeg",
            ".mp3",
        ),
    ],
    ids=["default-mp3", "explicit-mp3", "wav-input", "mp3-input", "wav-output", "edit"],
)
def test_lyria4_sends_only_requested_inputs_and_saves_audio_and_text(
    tmp_path,
    write_job,
    gemini_cli,
    wav,
    reference_format,
    options,
    request_options,
    output_mime,
    output_extension,
):
    """A local audio reference and edit options map to Interactions and preserve the artifacts."""
    parameters = {"prompt": "A song about sunrise", **options}
    content = [{"type": "text", "text": parameters["prompt"]}]
    if reference_format:
        reference = tmp_path / f"instrumental.{reference_format}"
        data = wav if reference_format == "wav" else b"ID3 instrumental"
        reference.write_bytes(data)
        parameters["reference_audio"] = reference.name
        mime = "audio/wav" if reference_format == "wav" else "audio/mpeg"
        content.append(inline("audio", mime, data))
    audio = wav if output_extension == ".wav" else b"ID3 music"
    response = interaction(
        "lyria-4",
        [{"type": "text", "text": "Verse and chorus"}],
        [inline("audio", output_mime, audio), {"type": "text", "text": "Here comes the sun"}],
    )

    path = write_job("lyria-4", parameters)
    result, requests = gemini_cli(path, response)
    assert saved(result) == [
        (".txt", b"Verse and chorus"),
        (output_extension, audio),
        (".txt", b"Here comes the sun"),
    ]
    assert len(requests) == 1
    request = requests[0]
    assert request.method == "POST"
    assert request.url.path == "/v1beta/interactions"
    assert json.loads(request.content) == {
        "model": "lyria-4",
        "input": [{"type": "user_input", "content": content}],
        **request_options,
    }


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-221")
@pytest.mark.parametrize("field", ["images", "reference_audio"])
def test_lyria4_rejects_an_image_before_contacting_gemini(
    tmp_path, write_job, gemini_cli, create_cli, field
):
    """An image produces a field location and a correction without any provider call."""
    image = tmp_path / "reference.png"
    image.write_bytes(b"image")
    uploaded = gemini_cli.upload(image)
    parameters = {
        "prompt": "A song about sunrise",
        field: [uploaded] if field == "images" else uploaded,
    }
    response = create_cli.service().client.post(
        "/api/providers/gemini/jobs/validate",
        json={"app_id": "lyria-4", "parameters": parameters},
    )
    assert response.status_code == 422
    (issue,) = response.json()["error"]["issues"]
    assert issue["location"] == [field]
    correction = "Remove images" if field == "images" else "Use a WAV or MP3"
    assert correction in issue["message"]

    result, requests = gemini_cli(write_job("lyria-4", parameters), {})
    assert result.exit_code == 1
    assert correction in result.stderr
    assert requests == []


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-221")
@pytest.mark.parametrize("field", ["reference_audio", "previous_interaction_id"])
def test_lyria4_rejects_mp2_and_empty_edit_ids_before_sending(
    tmp_path, write_job, gemini_cli, create_cli, field
):
    """A local MP2 or an empty ID is rejected at the field and never sent to Gemini."""
    client = create_cli.service().client
    value = ""
    if field == "reference_audio":
        reference = tmp_path / "instrumental.mp2"
        reference.write_bytes(b"MP2 reference")
        value = upload_input(client, reference, mime_type="audio/mpeg")
        assert value["mime_type"] == "audio/mpeg"
    parameters = {"prompt": "A song about sunrise", field: value}
    response = client.post(
        "/api/providers/gemini/jobs/validate",
        json={"app_id": "lyria-4", "parameters": parameters},
    )
    assert response.status_code == 422, response.text
    (issue,) = response.json()["error"]["issues"]
    assert issue["location"] == [field]
    if field == "reference_audio":
        assert "Use a WAV or MP3" in issue["message"]
    result, requests = gemini_cli(write_job("lyria-4", parameters), {})
    assert result.exit_code == 1, result.output
    assert field in result.stderr
    assert requests == []


@pytest.mark.req("SP-GEVANNI-46")
@pytest.mark.parametrize(
    "code,expected",
    [
        ("prohibited_content", "rejected"),
        ("recitation", "rejected"),
        ("safety", "rejected"),
        ("blocklist", "rejected"),
        ("content_blocked", "rejected"),
        ("internal_error", "failed"),
    ],
)
def test_gemini_fetch_preserves_failed_status_and_classifies_documented_content_blocks(
    monkeypatch, code, expected
):
    """Fetching a blocked interaction preserves Gemini's status and reports a rejection."""
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-gemini-key")
    monkeypatch.setenv("GOOGLE_GEMINI_BASE_URL", "https://gemini.test/")

    def respond(request):
        assert request.method == "GET"
        assert request.url.path == "/v1beta/interactions/song-001"
        return httpx.Response(
            200,
            json={
                "id": "song-001",
                "model": "lyria-4",
                "status": "failed",
                "errors": [{"code": code, "message": "Generation stopped."}],
            },
        )

    async def fetch():
        async with Session("gemini", transport=httpx.MockTransport(respond)) as session:
            return await session.fetch("song-001")

    result = asyncio.run(fetch())
    assert result.status == expected
    assert result.provider_status == "failed"


INVALID_IMAGES = [
    *[(model, {"aspect_ratio": "7:5"}, "aspect_ratio") for model in IMAGE_MODELS],
    *[(model, {"image_size": "8K"}, "image_size") for model in IMAGE_MODELS],
    ("gemini-3-pro-image", {"image_size": "512"}, "image_size"),
    ("gemini-3-pro-image", {"videos": ["ref.mp4"]}, "videos"),
    *[
        ("gemini-3.1-flash-lite-image", {"image_size": size}, "image_size")
        for size in ("512", "2K", "4K")
    ],
    *[
        ("gemini-2.5-flash-image", {"image_size": size}, "image_size")
        for size in ("512", "1K", "2K", "4K")
    ],
    *[
        ("gemini-2.5-flash-image", {"aspect_ratio": ratio}, "aspect_ratio")
        for ratio in ("1:4", "4:1", "1:8", "8:1")
    ],
    ("gemini-2.5-flash-image", {"videos": ["ref.mp4"]}, "videos"),
    *[(model, {"images": ["missing.png"]}, "images") for model in IMAGE_MODELS],
    *[(model, {"images": ["ref.mp4"]}, "images") for model in IMAGE_MODELS],
    *[(model, {"videos": ["ref.png"]}, "videos") for model in IMAGE_MODELS[1:3]],
]
INVALID_TTS = [
    ({}, "prompt"),
    ({"prompt": ""}, "prompt"),
    ({"prompt": "hello", "speakers": SPEAKERS, "turns": TURNS}, "prompt"),
    ({"prompt": "hello", "turns": TURNS}, "prompt"),
    ({"prompt": "hello", "speakers": SPEAKERS}, "prompt"),
    ({"speakers": SPEAKERS}, "turns"),
    ({"turns": TURNS}, "speakers"),
    ({"speakers": SPEAKERS[:1], "turns": TURNS}, "speakers"),
    ({"speakers": [*SPEAKERS, {"name": "Sam", "voice": "Puck"}], "turns": TURNS}, "speakers"),
    ({"speakers": [SPEAKERS[0], SPEAKERS[0]], "turns": TURNS}, "speakers[1].name"),
    ({"speakers": [{"name": "Joe"}, SPEAKERS[1]], "turns": TURNS}, "voice"),
    ({"speakers": SPEAKERS, "turns": [{"speaker": "Sam", "text": "hello"}]}, "speaker"),
    ({"speakers": SPEAKERS, "turns": []}, "turns"),
    ({"speakers": SPEAKERS, "turns": [{"speaker": "Joe", "text": ""}]}, "text"),
    ({"speakers": SPEAKERS, "turns": TURNS, "voice": "Kore"}, "voice"),
    ({"speakers": SPEAKERS, "turns": TURNS, "style": "calm"}, "style"),
    ({"prompt": "hello", "voice": ""}, "voice"),
    ({"prompt": "hello", "style": ""}, "style"),
    ({"prompt": "hello", "seed": 42}, "seed"),
    ({"prompt": "hello", "speech_config": {}}, "speech_config"),
]


@pytest.mark.req("SP-GEVANNI-4")
@pytest.mark.req("SP-GEVANNI-24")
@pytest.mark.req("SP-GEVANNI-25")
@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("provider", ["gemini", "vertex-ai"])
@pytest.mark.parametrize("operation", ["validate", "run"])
@pytest.mark.parametrize(
    "model,parameters,field",
    [(model, {"prompt": "p", **extra}, field) for model, extra, field in INVALID_IMAGES]
    + [(model, parameters, field) for model in TTS_MODELS for parameters, field in INVALID_TTS]
    + [
        (model, parameters, field)
        for model in MUSIC_MODELS[:2]
        for parameters, field in [
            ({}, "prompt"),
            ({"prompt": ""}, "prompt"),
            ({"prompt": "p", "images": ["missing.png"]}, "images"),
            ({"prompt": "p", "images": ["ref.mp4"]}, "images"),
            ({"prompt": "p", "bpm": 100}, "bpm"),
            ({"prompt": "p", "duration": 30}, "duration"),
        ]
    ],
)
def test_shared_input_contract_rejects_invalid_jobs_before_api_access(
    tmp_path, write_job, gemini_cli, provider, operation, model, parameters, field
):
    """Both APIs reject unsupported media, geometry and inconsistent speech or music inputs."""
    (tmp_path / "ref.mp4").write_bytes(b"video")
    (tmp_path / "ref.png").write_bytes(b"image")
    for name in ("images", "videos"):
        if name in parameters:
            parameters = {
                **parameters,
                name: [
                    gemini_cli.upload(tmp_path / path) if (tmp_path / path).is_file() else path
                    for path in parameters[name]
                ],
            }
    result, requests = gemini_cli(write_job(model, parameters), {}, operation, provider)
    assert result.exit_code == 1
    assert field in result.stderr, result.output
    assert "Unknown model" not in result.stderr
    assert requests == []


@pytest.mark.req("SP-GEVANNI-4")
@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.parametrize(
    "model,count,valid",
    [
        ("lyria-3.5", 10, True),
        ("lyria-3.5", 11, False),
        ("lyria-3-pro-preview", 11, True),
        ("lyria-3-clip-preview", 11, True),
    ],
)
def test_only_lyria35_limits_reference_images_to_ten(
    tmp_path, write_job, model, count, valid, create_cli, monkeypatch
):
    """Lyria 3.5 accepts ten images, rejects eleven and leaves other music models unrestricted."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    def unexpected_request(request):
        pytest.fail(f"Validation called the provider: {request.method} {request.url}")

    (tmp_path / "ref.png").write_bytes(b"reference")
    app = create_cli(transport=httpx.MockTransport(unexpected_request))
    ref = upload_input(create_cli.service().client, tmp_path / "ref.png")
    path = write_job(model, {"prompt": "Music", "images": [ref] * count})
    result = CliRunner().invoke(app, ["gemini", "validate", "-c", str(path)])
    assert result.exit_code == (0 if valid else 1), result.output
    if not valid:
        assert "images" in result.stderr
