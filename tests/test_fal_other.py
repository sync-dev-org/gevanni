"""Fal model contracts migrated from falx 00425e8 tests/models."""

import asyncio
import json
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError
from typer.testing import CliRunner

from gevanni.core import FalConfig
from gevanni.core.errors import JobValidationError
from gevanni.core.providers.fal import FalProvider
from gevanni.server import Job, Output, Session

MODELS = json.loads((Path(__file__).parent / "fixtures/fal/other-models.json").read_text())[
    "models"
]
ENDPOINTS = [(app_id, case) for case in MODELS.values() for app_id in case["app_ids"]]
CASES = dict(ENDPOINTS)
URL = "https://input.test/reference.png"


def validate(app_id, **changes):
    parameters = {**CASES[app_id]["parameters"], **changes}
    return FalProvider.validate(Job(app_id=app_id, parameters=parameters))


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(("app_id", "case"), ENDPOINTS, ids=[app for app, _ in ENDPOINTS])
def test_registered_models_preserve_all_fields_and_defaults(app_id, case):
    """Each migrated endpoint retains falx's defaults, parameter fields, and seed policy."""
    assert app_id in FalProvider.models
    config = validate(app_id)
    assert config.model_dump(mode="json") == case["expected"]
    assert config.seed_field == case["seed_field"]
    schema = FalProvider.model_for(app_id).model_json_schema()
    assert set(schema["properties"]) == set(case["expected"])
    assert "app_id" not in schema["properties"]
    for alias in case["app_ids"]:
        assert FalProvider.model_for(alias) is type(config)
    with pytest.raises(ValidationError, match="unexpected"):
        validate(app_id, unexpected=True)


@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(("app_id", "case"), ENDPOINTS, ids=[app for app, _ in ENDPOINTS])
def test_session_and_cli_validate_all_migrated_endpoints_without_credentials(
    tmp_path, monkeypatch, app_id, case, create_cli
):
    """Library and CLI validate locally and reject unrecognized options before sending."""
    monkeypatch.delenv("FAL_KEY", raising=False)

    def unexpected_request(request):
        pytest.fail(f"Local validation sent {request.method} {request.url}")

    transport = httpx.MockTransport(unexpected_request)
    session = Session("fal", transport=transport)
    assert session.validate(Job(app_id=app_id, parameters=case["parameters"])).app_id == app_id
    path = tmp_path / "job.json"
    app = create_cli(transport=transport)
    for extra, exit_code in [({}, 0), ({"unexpected": True}, 1)]:
        parameters = {**case["parameters"], **extra}
        with path.open("w") as file:
            json.dump(
                {"app_id": app_id, "parameters": parameters, "output_dir": "out", "slug": "x"},
                file,
                indent=2,
            )
        result = CliRunner().invoke(app, ["fal", "validate", "-c", str(path)])
        assert result.exit_code == exit_code, result.output
        if extra:
            assert "unexpected" in result.output
            with pytest.raises(JobValidationError) as error:
                session.validate(Job(app_id=app_id, parameters=parameters))
            assert any(issue.location == ("unexpected",) for issue in error.value.issues)


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(("app_id", "case"), ENDPOINTS, ids=[app for app, _ in ENDPOINTS])
def test_requests_send_defaults_to_the_selected_endpoint_and_preserve_results(app_id, case):
    """Every endpoint, including aliases, sends its model parameters and retains metadata."""
    parameters = dict(case["parameters"])
    expected = {key: value for key, value in case["expected"].items() if value is not None}
    if case["seed_field"]:
        parameters[case["seed_field"]] = 42
        expected[case["seed_field"]] = 42
    sent = []

    def respond(request):
        assert request.url.host == "queue.test"
        if request.method == "POST":
            assert request.url.path == "/" + app_id
            sent.append(json.loads(request.content))
            return httpx.Response(200, json={"request_id": "generated", "status": "COMPLETED"})
        return httpx.Response(
            200,
            json={
                "audio": {"url": "data:audio/wav,sound"},
                "song_id": "song-id",
                "code": "void main() {}",
                "html": "<html>animation</html>",
            },
        )

    async def exercise():
        async with Session(
            "fal",
            config=FalConfig(api_key="test-key", base_url="https://queue.test"),
            transport=httpx.MockTransport(respond),
        ) as session:
            result = await session.run(Job(app_id=app_id, parameters=parameters))
        assert sent == [expected]
        assert result.status == "completed"
        assert result.artifacts[0].data == b"sound"
        assert result.metadata["song_id"] == "song-id"
        assert result.metadata["code"] == "void main() {}"
        assert result.metadata["html"] == "<html>animation</html>"

    asyncio.run(exercise())


# Numeric, string, and enum boundaries from falx's corresponding model tests.
BOUNDS = [
    ("elevenlabs/sound-effects/v3", "duration_seconds", 0.5, 30),
    ("elevenlabs/sound-effects/v3", "prompt_influence", 0, 1),
    ("openimaginglab/flashvsr-plus", "upscale_factor", 1, 4),
    ("alibaba/happy-horse/text-to-video", "seed", 0, 2147483647),
    ("heygen/heygen-video/text-to-video", "duration", 5, 30),
    ("heygen/heygen-video/text-to-video", "seed", 0, 4294967295),
    ("heygen/heygen-voice/turbo", "expressiveness_boost", 0, 1),
    ("hyper3d/lowpoly/text-to-3d", "face_count", 200, 10000),
    ("meshy/t2/image-to-3d", "target_polycount", 100, 15000),
    ("meshy/t2.5/text-to-3d", "target_polycount", 100, 30000),
    ("meshy/v7/text-to-3d", "target_polycount", 100, 300000),
    ("meshy/relief", "size_mm", 20, 250),
    ("meshy/relief", "carving_depth_mm", 0, 60),
    ("meshy/relief", "mesh_resolution", 512, 2048),
    ("mirelo-ai/sfx2.0/text-to-audio", "duration", 0.1, 600),
    ("mirelo-ai/sfx2.0/text-to-audio", "num_samples", 1, 4),
    ("mirelo-ai/sfx2.0/video-to-audio", "seed", -1, 18446744073709552000),
    ("fal-ai/moss-image", "num_inference_steps", 1, 100),
    ("fal-ai/moss-image", "guidance_scale", 0, 10),
    ("fal-ai/moss-image", "num_images", 1, 4),
    ("fal-ai/motion-to-code/glsl", "duration", 1, 15),
    ("fal-ai/motion-to-code/gsap", "refine_rounds", 0, 1),
    ("meta/muse-image/edit", "num_images", 1, 10),
    ("fal-ai/sam-3-1/image", "max_masks", 1, 32),
    ("fal-ai/sam-3-1/video", "detection_threshold", 0.1, 1),
    ("fal-ai/sam-3-1/video", "max_num_objects", 1, 128),
    ("sonilo/v1.1/text-to-music", "duration", 1, 600),
    ("sonilo/v1.1/text-to-music", "num_samples", 1, 3),
    ("sonilo/v1.1/text-to-sound-effects", "duration", 0.5, 180),
    ("sonilo/v1.1/video-to-music", "start_offset", 0, 600),
    ("topaz/upscale/image/creative", "creativity", 1, 9),
    ("topaz/upscale/image/generative", "creativity", 1, 6),
    ("topaz/upscale/image/generative", "texture", 1, 5),
    ("topaz/upscale/image/precision", "strength", 0.01, 1),
    ("topaz/denoise/video", "noise", 0, 1),
    ("topaz/interpolate/video", "target_fps", 16, 120),
    ("topaz/interpolate/video", "slowdown_factor", 1, 8),
    ("topaz/upscale/video/creative", "target_fps", 16, 60),
    ("topaz/upscale/video/generative", "softness", 1, 5),
    ("veed/dubbing/pro", "voice_cloning_strength", 0, 10),
    ("fal-ai/vggt-1b", "frame_sampling_rate", 1, 1000),
    ("fal-ai/vggt-1b", "confidence_percentile", 0, 100),
    ("fal-ai/vggt-1b", "max_points", 1000, 5000000),
    ("google/virtual-try-on", "num_images", 1, 4),
]


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(("app_id", "field", "low", "high"), BOUNDS)
def test_numeric_limits_accept_endpoints_and_reject_values_outside_them(app_id, field, low, high):
    """Fal's documented numeric ranges constrain requests at both boundaries."""
    for value in (low, high):
        assert getattr(validate(app_id, **{field: value}), field) == value
    for value in (low - 1, high + 1):
        with pytest.raises(ValidationError, match=field):
            validate(app_id, **{field: value})


@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("app_id", "changes", "needle"),
    [
        ("alibaba/happy-horse/reference-to-video", {"prompt": "character2"}, "character2"),
        ("alibaba/happy-horse/video-edit", {"prompt": "@Image1"}, "@Image1"),
        ("alibaba/happy-horse/text-to-video", {"duration": 16}, "duration"),
        ("alibaba/happy-horse/text-to-video", {"prompt": "x" * 2501}, "prompt"),
        (
            "heygen/heygen-video/reference-to-video",
            {"reference_video_urls": [URL] * 4},
            "reference_video_urls",
        ),
        ("heygen/heygen-voice", {"voice": "unknown"}, "voice"),
        ("hyper3d/rigging", {"bone_template": "custom"}, "exactly one"),
        ("hyper3d/rigging", {"hierarchy": [{"name": "root", "parent": -1}]}, "custom"),
        (
            "hyper3d/rigging",
            {
                "bone_template": "custom",
                "hierarchy": [{"name": "root", "parent": -1}],
                "skeleton_description": "Legs",
            },
            "exactly one",
        ),
        (
            "hyper3d/rigging",
            {
                "bone_template": "custom",
                "hierarchy": [{"name": "root", "parent": -1, "length": None}],
            },
            "length",
        ),
        ("hyper3d/rigging", {"animation_presets": ["walk", "walk"]}, "distinct"),
        (
            "hyper3d/rigging",
            {"animation_presets": ["walk"], "animation_urls": [URL]},
            "mutually exclusive",
        ),
        ("hyper3d/rigging", {"animation_urls": [URL], "in_place": True}, "in_place"),
        ("meshy/relief", {"remove_base": True, "base_thickness_mm": 1}, "base_thickness_mm"),
        ("meshy/n1/retexture", {"multiview_image_urls": [URL]}, "exactly one"),
        ("meshy/n1/retexture", {"image_style_url": None}, "exactly one"),
        ("meshy/v7/retexture", {"text_style_prompt": None}, "required"),
        (
            "meshy/rigging",
            {"enable_animation": True, "animation_action_id": 697},
            "animation_action_id",
        ),
        ("meshy/rigging/multi-animation", {"animation_action_ids": list(range(11))}, "10 distinct"),
        ("meshy/rigging/multi-animation", {"animation_action_ids": [-1]}, "animation_action_ids"),
        ("meshy/t2/image-to-3d", {"enable_animation": True}, "enable_rigging"),
        ("meshy/t2.5/image-to-3d", {"texture_model": "meshy-n1", "enable_pbr": True}, "meshy-n1"),
        ("meshy/t2.5/text-to-3d", {"texture_model": "meshy-n1"}, "texture_image_url"),
        (
            "meshy/t2/text-to-3d",
            {"texture_prompt": "wood", "texture_image_url": URL},
            "texture_prompt",
        ),
        ("mirelo-ai/sfx2.0/text-to-audio", {"upload_audio_bitrate_kbps": 128}, "requires mp3"),
        (
            "mirelo-ai/sfx2.0/video-to-audio",
            {"upload_audio_format": "mp3", "upload_audio_bitrate_kbps": 100},
            "constant bitrate",
        ),
        (
            "mirelo-ai/sfx2.0/video-to-audio",
            {"upload_audio_format": "aac", "upload_audio_bitrate_kbps": 320},
            "at most 256",
        ),
        ("fal-ai/motion-to-code/glsl", {"prompt": ""}, "At least one"),
        ("fal-ai/motion-to-code/gsap", {"video_url": URL, "image_url": URL}, "mutually exclusive"),
        ("mureka/v8/generate/instrumental", {"instrumental_id": "id"}, "exactly one"),
        ("mureka/v9/generate/instrumental", {"prompt": None}, "exactly one"),
        ("mureka/v8/generate/song", {"prompt": None}, "prompt is required"),
        ("mureka/v9/generate/song", {"lyrics": "Sing", "styles": ["pop"]}, "styles"),
        ("mureka/v9/generate/song", {"lyrics": "Sing", "prompt": "p" * 1025}, "1024"),
        ("mureka/v8/generate/song", {"melody_id": "id"}, "melody_id"),
        ("mureka/v9/generate/soundtrack", {"video_id": "id"}, "exactly one"),
        ("mureka/v8/generate/soundtrack", {"audio_start": 1000, "audio_end": 3999}, "3000"),
        ("mureka/v8/generate/track", {"generate_end": 1}, "generate_start"),
        (
            "mureka/v8/generate/track",
            {"generate_type": "Instrumental", "vocal_gender": "female"},
            "Vocals",
        ),
        ("mureka/v8/song/extend", {"upload_audio_id": "id"}, "exactly one"),
        ("mureka/v8/song/remix", {"song_id": None}, "exactly one"),
        ("meta/muse-image/edit", {"aspect_ratio": "17:1"}, "1:16"),
        ("meta/muse-image/text-to-image", {"aspect_ratio": "0:1"}, "aspect_ratio"),
        ("fal-ai/sam-3-1/image", {"point_prompts": [{"label": 2}]}, "label"),
        ("fal-ai/sam-3-1/video", {"box_prompts": [{"frame_index": 0}]}, "frame_index"),
        ("sonilo/v1.1/video-to-sound-effects", {"segments": [{"start": -1}]}, "start"),
        ("topaz/upscale/video/precision", {"grain": 0.015}, "grain"),
        ("topaz/upscale/image/transparent", {"output_format": "jpeg"}, "output_format"),
        ("topaz/adjust/image", {"model": "Wonder 4"}, "model"),
        ("topaz/denoise/image", {"enable_safety_checker": None}, "enable_safety_checker"),
        ("veed/dubbing", {"keyterms": ["one two three four five six"]}, "5 words"),
        ("veed/dubbing/pro", {"keyterms": ["<tag>"]}, "keyterms"),
        ("fal-ai/marigold-v2", {"image_size": {"width": 0}}, "width"),
        ("fal-ai/moss-image", {"image_size": {"height": 14143}}, "height"),
    ],
)
def test_model_relationships_and_nested_constraints_reject_invalid_requests(
    tmp_path, app_id, changes, needle, create_cli
):
    """Falx's validators reject conflicting references, invalid nested values, and formats."""
    with pytest.raises(ValidationError, match=needle):
        validate(app_id, **changes)
    parameters = {**CASES[app_id]["parameters"], **changes}
    with pytest.raises(JobValidationError):
        Session("fal").validate(Job(app_id=app_id, parameters=parameters))
    path = tmp_path / "invalid.json"
    with path.open("w") as file:
        json.dump(
            {"app_id": app_id, "parameters": parameters, "output_dir": "out", "slug": "x"},
            file,
            indent=2,
        )
    result = CliRunner().invoke(create_cli(), ["fal", "validate", "-c", str(path)])
    assert result.exit_code == 1, result.output
    assert needle in result.output


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("app_id", "changes"),
    [
        ("alibaba/happy-horse/reference-to-video", {"prompt": "character1"}),
        ("alibaba/happy-horse/video-edit", {"prompt": "@Image1", "reference_image_urls": [URL]}),
        (
            "hyper3d/rigging",
            {"bone_template": "custom", "hierarchy": [{"name": "root", "parent": -1}]},
        ),
        ("hyper3d/rigging", {"bone_template": "custom", "skeleton_description": "Four legs"}),
        ("meshy/rigging", {"animation_action_id": 697}),
        ("meshy/rigging/multi-animation", {"animation_action_ids": [92] * 11}),
        (
            "meshy/t2/text-to-3d",
            {"mode": "preview", "texture_prompt": "wood", "texture_image_url": URL},
        ),
        (
            "meshy/t2.5/image-to-3d",
            {"should_texture": False, "texture_model": "meshy-n1", "enable_pbr": True},
        ),
        (
            "mirelo-ai/sfx2.0/video-to-audio",
            {"upload_audio_format": "mp3", "upload_audio_bitrate_kbps": 128},
        ),
        (
            "mirelo-ai/sfx2.0/text-to-audio",
            {"upload_audio_format": "aac", "upload_audio_bitrate_kbps": 256},
        ),
        ("mureka/v9/generate/instrumental", {"prompt": None, "instrumental_id": "id"}),
        ("mureka/v8/generate/song", {"lyrics": "Sing", "prompt": None, "melody_id": "id"}),
        ("mureka/v8/generate/soundtrack", {"audio_start": 1000, "audio_end": 4000}),
        (
            "mureka/v8/generate/track",
            {
                "generate_type": "Vocals",
                "vocal_gender": "female",
                "generate_start": 0,
                "generate_end": 1,
            },
        ),
        ("meta/muse-image/text-to-image", {"aspect_ratio": "16:1"}),
        ("meta/muse-image/edit", {"aspect_ratio": "1:16"}),
        ("topaz/upscale/image/generative", {"model": "Wonder 4"}),
        ("topaz/upscale/image/precision", {"model": "Faces"}),
        ("topaz/upscale/video/precision", {"grain": 0.01}),
        ("veed/dubbing/pro", {"target_language": "es-MX", "keyterms": ["one two three four five"]}),
    ],
)
def test_valid_model_relationships_preserve_the_supplied_values(app_id, changes):
    """Allowed reference choices, codec settings, and boundary combinations remain usable."""
    result = validate(app_id, **changes).model_dump()
    for key, value in changes.items():
        if key == "hierarchy":
            assert result[key][0]["length"] is None
            assert result[key][0]["name"] == "root"
        else:
            assert result[key] == value


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.req("SP-GEVANNI-43")
@pytest.mark.req("SP-GEVANNI-51")
@pytest.mark.parametrize(
    "app_id", ["meshy/rigging/multi-animation", "mirelo-ai/sfx2.0/text-to-audio"]
)
def test_nested_3d_files_and_audio_batches_are_saved_for_each_iteration(tmp_path, app_id):
    """3D files retain provider extensions; audio batches retain each request's seed."""
    sent = []
    audio = app_id.startswith("mirelo-ai/")
    parameters = dict(CASES[app_id]["parameters"])
    if audio:
        parameters["num_samples"] = 2
    payload = (
        {"audios": [{"url": "data:audio/wav,wind-1"}, {"url": "data:audio/wav,wind-2"}]}
        if audio
        else {
            "animations": [
                {"animation_glb": {"url": "https://cdn.test/mesh", "file_name": "rig.glb"}},
                {"animation_fbx": {"url": "https://cdn.test/anim", "file_name": "walk.fbx"}},
            ]
        }
    )

    def respond(request):
        if request.method == "POST":
            sent.append(json.loads(request.content))
            return httpx.Response(200, json={"request_id": str(len(sent)), "status": "COMPLETED"})
        if request.url.host == "cdn.test":
            return httpx.Response(200, content=request.url.path.encode())
        return httpx.Response(200, json=payload)

    async def exercise():
        async with Session(
            "fal",
            config=FalConfig(api_key="test-key", base_url="https://queue.test"),
            transport=httpx.MockTransport(respond),
        ) as session:
            results = await session.run_all(
                Job(app_id=app_id, parameters=parameters, iterations=2),
                output=Output(output_dir=tmp_path / "out", slug="sample"),
            )
        assert len(results) == 2
        if audio:
            assert [item["num_samples"] for item in sent] == [2, 2]
            assert len({item["seed"] for item in sent}) == 2
            assert [result.metadata["seed"] for result in results] == [
                item["seed"] for item in sent
            ]
        else:
            assert all("seed" not in item for item in sent)
        for take, result in enumerate(results, 1):
            assert len(result.artifacts) == 2
            extensions = [".wav", ".wav"] if audio else [".glb", ".fbx"]
            assert [artifact.file_path for artifact in result.artifacts] == [
                tmp_path / f"out/v1-{take}/sample_v1-{take}-{batch}{extension}"
                for batch, extension in enumerate(extensions, 1)
            ]
            contents = [b"wind-1", b"wind-2"] if audio else [b"/mesh", b"/anim"]
            assert [artifact.file_path.read_bytes() for artifact in result.artifacts] == contents

    asyncio.run(exercise())
