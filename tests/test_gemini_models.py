"""Synthetic Gemini API response shapes for the image, speech and music models."""

import base64
import json
import wave
from io import BytesIO
from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner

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

    def exercise(path, response, operation="run", provider="gemini"):
        requests = []

        def respond(request):
            requests.append(request)
            return httpx.Response(200, json=response)

        app = create_cli(transport=httpx.MockTransport(respond))
        args = [provider, operation, "-c", str(path)]
        if operation == "fetch":
            args = [
                provider,
                operation,
                "--job-id",
                create_cli.recover(provider, path, "generated-001"),
            ]
        result = CliRunner().invoke(app, args)
        return result, requests

    return exercise


def saved(result):
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["status"] == "completed"
    assert payload["request_id"] == "generated-001"
    take = payload["takes"][0]
    assert take["request_id"] == "generated-001"
    paths = [Path(batch["file_path"]) for batch in take["batches"]]
    assert sorted(paths[0].parent.iterdir()) == sorted([*paths, paths[0].parent / "robot.json"])
    return [(path.suffix, path.read_bytes()) for path in paths]


@pytest.mark.req("SP-GEVANNI-4")
@pytest.mark.req("SP-GEVANNI-5")
@pytest.mark.req("SP-GEVANNI-25")
@pytest.mark.req("SP-GEVANNI-32")
@pytest.mark.parametrize("model,settings,video", IMAGE_SETTINGS)
@pytest.mark.parametrize("seed", [None, 0, 42])
@pytest.mark.req("SP-GEVANNI-56")
@pytest.mark.req("SP-GEVANNI-58")
def test_gemini_images_send_geometry_media_and_seed_and_save_only_images(
    tmp_path, write_job, gemini_cli, model, settings, video, seed
):
    """Each added image model sends its supported settings and saves images without commentary."""
    (tmp_path / "ref.png").write_bytes(b"reference")
    parameters = {"prompt": "A robot", "images": ["ref.png"], **settings}
    content = [{"type": "text", "text": "A robot"}, inline("image", "image/png", b"reference")]
    if video:
        (tmp_path / "ref.mp4").write_bytes(b"video input")
        parameters["videos"] = ["ref.mp4"]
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
    if seed is not None:
        expected["generation_config"] = {"seed": seed}
    assert json.loads(request.content) == expected
    assert path.read_bytes() == original


@pytest.mark.req("SP-GEVANNI-4")
@pytest.mark.req("SP-GEVANNI-5")
@pytest.mark.req("SP-GEVANNI-32")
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
@pytest.mark.req("SP-GEVANNI-32")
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
@pytest.mark.req("SP-GEVANNI-32")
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
        parameters["images"] = ["ref.png"]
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


@pytest.mark.req("SP-GEVANNI-5")
@pytest.mark.req("SP-GEVANNI-26")
@pytest.mark.req("SP-GEVANNI-32")
@pytest.mark.req("SP-GEVANNI-33")
@pytest.mark.parametrize("model", [*IMAGE_MODELS, *TTS_MODELS, *MUSIC_MODELS])
@pytest.mark.req("SP-GEVANNI-56")
@pytest.mark.req("SP-GEVANNI-58")
def test_fetch_uses_response_media_policy_without_validating_generation_inputs(
    write_job, gemini_cli, wav, model
):
    """Fetch needs only destination fields and applies image, speech or music output policy."""
    # Deliberately use another model's job: fetch interprets the response, not the job parameters.
    # The input exists so the result record can hash it, but it is not a valid image.
    path = write_job("gemini-nano-banana-2.1", {"images": ["not-an-image.png"]})
    (path.parent / "not-an-image.png").write_bytes(b"not an image")
    if model in IMAGE_MODELS:
        part, expected = inline("image", "image/png", b"image"), [(".png", b"image")]
    elif model in TTS_MODELS:
        part, expected = inline("audio", "audio/wav", wav), [(".wav", wav)]
    else:
        part = inline("audio", "audio/mpeg", b"ID3 music")
        expected = [(".mp3", b"ID3 music"), (".txt", "歌詞".encode())]
    response = interaction(model, [part, {"type": "text", "text": "歌詞"}])
    result, requests = gemini_cli(path, response, "fetch")
    assert saved(result) == expected
    assert len(requests) == 1
    assert requests[0].method == "GET"
    assert str(requests[0].url) == "https://gemini.test/v1beta/interactions/generated-001"


@pytest.mark.req("SP-GEVANNI-5")
@pytest.mark.req("SP-GEVANNI-32")
@pytest.mark.req("SP-GEVANNI-33")
@pytest.mark.parametrize("model", [*IMAGE_MODELS, *TTS_MODELS, *MUSIC_MODELS])
@pytest.mark.parametrize("operation", ["run", "fetch"])
@pytest.mark.parametrize("contents", [[], [{"type": "text", "text": "No media"}]])
def test_completed_generation_without_media_fails_and_creates_no_files(
    tmp_path, write_job, gemini_cli, model, operation, contents
):
    """A completed response with no generated media fails, including text-only music."""
    path = write_job(model)
    result, requests = gemini_cli(path, interaction(model, contents), operation)
    assert result.exit_code == 1
    assert result.stderr
    assert "Unknown model" not in result.stderr
    assert len(requests) == 1
    assert not any(path.is_file() for path in (tmp_path / "output").rglob("*"))


@pytest.mark.req("SP-GEVANNI-5")
@pytest.mark.req("SP-GEVANNI-32")
@pytest.mark.parametrize("operation", ["run", "fetch"])
@pytest.mark.parametrize("data", [None, "invalid!", ""])
def test_music_with_invalid_or_empty_audio_fails_without_saving_lyrics(
    tmp_path, write_job, gemini_cli, operation, data
):
    """Missing, malformed and empty music data cannot turn lyrics into a successful generation."""
    response = interaction(
        "lyria-3.5",
        [{"type": "text", "text": "Lyrics"}],
        [{"type": "audio", "mime_type": "audio/mpeg", "data": data}],
    )
    result, _ = gemini_cli(write_job("lyria-3.5"), response, operation)
    assert result.exit_code == 1
    assert result.stderr
    assert "Unknown model" not in result.stderr
    assert not any(path.is_file() for path in (tmp_path / "output").rglob("*"))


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
    ({"speakers": [SPEAKERS[0], SPEAKERS[0]], "turns": TURNS}, "names"),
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
@pytest.mark.req("SP-GEVANNI-30")
@pytest.mark.req("SP-GEVANNI-32")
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
    result, requests = gemini_cli(write_job(model, parameters), {}, operation, provider)
    assert result.exit_code == 1
    assert field in result.stderr, result.output
    assert "Unknown model" not in result.stderr
    assert requests == []


@pytest.mark.req("SP-GEVANNI-4")
@pytest.mark.req("SP-GEVANNI-32")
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
    path = write_job(model, {"prompt": "Music", "images": ["ref.png"] * count})
    app = create_cli(transport=httpx.MockTransport(unexpected_request))
    result = CliRunner().invoke(app, ["gemini", "validate", "-c", str(path)])
    assert result.exit_code == (0 if valid else 1), result.output
    if not valid:
        assert "images" in result.stderr
