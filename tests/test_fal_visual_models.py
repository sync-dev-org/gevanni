"""Validate and run the new visual fal models against an offline HTTP transport."""

import asyncio
import json

import httpx
import pytest
from task_support import artifact_bytes, run_task

from gevanni.core import FalConfig, Job, JobValidationError, Session, default_registry

FLASH = "bytedance/seedance-2.6/flash/"
KLING = "kling/v4.5-preview/reference-to-video"
TRIPO = "tripo3d/h3.5/"
LAYERIZE = "ideogram/v4.6/layerize"
IMAGE = "https://input.test/front.png"
VIDEO = "https://input.test/clip.mp4"
TRIPO_INPUTS = {
    TRIPO + "text-to-3d": {"prompt": "A wooden stool."},
    TRIPO + "image-to-3d": {"image_url": IMAGE},
    TRIPO + "multiview-to-3d": {"image_urls": [IMAGE, "https://input.test/left.png"]},
}


def validate(model, parameters):
    return Session("fal").validate(Job(app_id=model, parameters=parameters))


def invalid(model, parameters):
    with pytest.raises(JobValidationError) as caught:
        validate(model, parameters)
    return caught.value.issues


def assert_rule(issues, locations, fix, rule_kind=None):
    assert [issue.location for issue in issues] == [(name,) for name in locations]
    assert {issue.rule_kind for issue in issues} == {rule_kind}
    messages = {issue.message for issue in issues}
    assert len(messages) == 1
    message = messages.pop()
    assert not message.startswith("Value error, ")
    assert all(name in message for name in locations)
    assert fix in message


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("field", "limit"), [("image_urls", 10), ("video_urls", 5), ("audio_urls", 5)]
)
def test_flash_reference_counts_are_declared(field, limit):
    """Fal's 2026-12-29 Flash reference-to-video API describes a separate limit per media type."""
    model = FLASH + "reference-to-video"
    url = {
        "image_urls": IMAGE,
        "video_urls": VIDEO,
        "audio_urls": "https://input.test/audio.wav",
    }[field]
    assert [issue.location for issue in invalid(model, {field: [url] * (limit + 1)})] == [(field,)]
    parameters = {"image_urls": [IMAGE], field: [url] * limit}
    assert validate(model, parameters).app_id == model


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("task", ["editing", "extension"])
def test_flash_video_tasks_need_a_reference_video(task):
    """Fal's 2026-12-29 Flash API describes editing and extension as using a reference video."""
    model = FLASH + "reference-to-video"
    parameters = {"task": task, "image_urls": [IMAGE]}
    assert_rule(invalid(model, parameters), ("task", "video_urls"), "Write a video URL", "requires")
    assert validate(model, parameters | {"video_urls": [VIDEO]}).app_id == model


@pytest.mark.req("SP-GEVANNI-165")
def test_kling_reference_prompt_accepts_the_weighted_boundary():
    """Fal's 2026-12-29 Kling reference API gives one weighted limit for both character groups."""
    parameters = {"image_urls": [IMAGE], "prompt": "a" * 26_000 + "海" * 11_000}
    assert validate(KLING, parameters).app_id == KLING
    assert_rule(
        invalid(KLING, parameters | {"prompt": parameters["prompt"] + "海"}),
        ("prompt",),
        "Shorten prompt",
    )


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("tag", ["@Image", "@image_"])
@pytest.mark.parametrize("number", ["0", "2", pytest.param("9" * 4301, id="4301-digits")])
def test_kling_reference_tags_index_the_supplied_images(tag, number):
    """Both one-indexed spellings from fal's 2026-12-29 API report out-of-range numbers alike."""
    reference = f"{tag}{number}"
    assert_rule(
        invalid(KLING, {"image_urls": [IMAGE], "prompt": f"Animate {reference}."}),
        ("prompt", "image_urls"),
        f"numbered from 1. Add entries to image_urls, or change {reference} in prompt.",
    )


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("tag", ["@Image", "@image_"])
@pytest.mark.parametrize(
    "number", ["1", "01", "٠١", pytest.param("0" * 4301 + "1", id="4301-leading-zeros")]
)
def test_kling_reference_tags_accept_one_with_or_without_leading_zeros(tag, number):
    """Both spellings resolve a leading-zero index to the same reference image."""
    parameters = {"image_urls": [IMAGE], "prompt": f"Animate {tag}{number}."}
    assert validate(KLING, parameters).app_id == KLING


@pytest.mark.req("SP-GEVANNI-165")
def test_kling_o3_validates_only_its_documented_image_tag():
    """Kling o3 reports a bad @Image index on both fields and leaves Preview's alias alone."""
    model = "fal-ai/kling-video/o3/pro/reference-to-video"
    parameters = {"image_urls": [IMAGE], "prompt": "Animate @image_2."}
    assert validate(model, parameters).app_id == model
    assert_rule(
        invalid(model, parameters | {"prompt": "Animate @Image2."}),
        ("prompt", "image_urls"),
        "numbered from 1. Add entries to image_urls, or change @Image2 in prompt.",
    )


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("model", TRIPO_INPUTS)
def test_tripo_face_limit_depends_on_geometry_quality(model):
    """Fal's 2026-12-29 Tripo H3.5 API caps standard geometry at 2M faces and detailed at 5M."""
    parameters = TRIPO_INPUTS[model]
    assert validate(model, parameters | {"face_limit": 2_000_000}).app_id == model
    assert_rule(
        invalid(model, parameters | {"face_limit": 2_000_001}),
        ("face_limit", "geometry_quality"),
        'set geometry_quality to "detailed"',
    )
    detailed = parameters | {"geometry_quality": "detailed", "face_limit": 5_000_000}
    assert validate(model, detailed).app_id == model
    assert [issue.location for issue in invalid(model, detailed | {"face_limit": 5_000_001})] == [
        ("face_limit",)
    ]


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("count", [1, 5])
def test_tripo_multiview_requires_two_to_four_views(count):
    """Fal's 2026-12-29 Tripo multiview OpenAPI requires two to four ordered images."""
    model = TRIPO + "multiview-to-3d"
    assert [issue.location for issue in invalid(model, {"image_urls": [IMAGE] * count})] == [
        ("image_urls",)
    ]


FLASH_OUTPUT = {
    "video": {"url": "data:video/mp4,video"},
    "last_frame": {"url": "data:image/png,frame"},
    "seed": 42,
}
TRIPO_OUTPUT = {
    "model_mesh": {
        "url": "https://results.test/stool.glb",
        "content_type": "application/octet-stream",
    },
    "model_urls": {
        "glb": {"url": "https://results.test/stool.glb"},
        "fbx": {"url": "https://results.test/stool.fbx"},
        "base_model": None,
        "pbr_model": None,
    },
    "rendered_image": {"url": "data:image/png,preview"},
    "task_id": "tripo-task",
}
LAYER_OUTPUT = {
    "width": 256,
    "height": 192,
    "seed": 73,
    "layers": [
        {
            "type": "image",
            "box": {"x": 0, "y": 0, "width": 256, "height": 192},
            "rotation": 0,
            "image": {"url": "data:image/png,background"},
        },
        {
            "type": "text",
            "box": {"x": 7, "y": 8, "width": 80, "height": 40},
            "rotation": 1.5,
            "text": {"content": "A sign", "font": {"family": "Example Sans"}},
        },
        {
            "type": "image",
            "box": {"x": 22, "y": 24, "width": 31, "height": 60},
            "rotation": 0,
            "image": {"url": "https://results.test/foreground.png"},
        },
    ],
}


@pytest.mark.req("SP-GEVANNI-49")
@pytest.mark.req("SP-GEVANNI-34")
@pytest.mark.req("SP-GEVANNI-226")
@pytest.mark.parametrize(
    ("model", "parameters", "output", "artifacts", "modality"),
    [
        (
            FLASH + "text-to-video",
            {"prompt": "Clouds move."},
            FLASH_OUTPUT,
            [b"video", b"frame"],
            "video",
        ),
        (
            FLASH + "image-to-video",
            {"image_url": "front.png", "end_image_url": "last.png"},
            FLASH_OUTPUT,
            [b"video", b"frame"],
            "video",
        ),
        (
            FLASH + "reference-to-video",
            {
                "image_urls": ["front.png"],
                "video_urls": ["clip.mp4"],
                "audio_urls": ["sound.wav"],
                "seed": 42,
            },
            FLASH_OUTPUT,
            [b"video", b"frame"],
            "video",
        ),
        (
            KLING,
            {"image_urls": ["front.png"], "prompt": "Animate @Image1.", "resolution": "480p"},
            {
                "video": {"url": "data:video/mp4,video"},
                "draft_id": "draft-id",
                "draft_expires_at": 1_800_000_000_000,
            },
            [b"video"],
            "video",
        ),
        (
            TRIPO + "text-to-3d",
            {"prompt": "A stool.", "pbr": False, "texture": False},
            TRIPO_OUTPUT,
            [b"stool.glb", b"stool.fbx", b"preview"],
            "3d",
        ),
        (
            TRIPO + "image-to-3d",
            {"image_url": "front.png"},
            TRIPO_OUTPUT,
            [b"stool.glb", b"stool.fbx", b"preview"],
            "3d",
        ),
        (
            TRIPO + "multiview-to-3d",
            {"image_urls": ["front.png", "left.png"]},
            TRIPO_OUTPUT,
            [b"stool.glb", b"stool.fbx", b"preview"],
            "3d",
        ),
        (
            LAYERIZE,
            {"image_url": "front.png", "editable_text": True, "sync_mode": True},
            LAYER_OUTPUT,
            [b"background", b"foreground.png"],
            "image",
        ),
    ],
)
def test_visual_model_sends_inputs_and_preserves_the_result(
    tmp_path, model, parameters, output, artifacts, modality
):
    """Uploads reach fal and artifacts and metadata follow its 2026-12-29 output schemas."""
    for filename in ("front.png", "last.png", "left.png", "clip.mp4", "sound.wav"):
        (tmp_path / filename).write_bytes(filename.encode())
    uploads = {}
    submitted = []

    def respond(request):
        if request.url.path == "/storage/auth/token":
            return httpx.Response(
                200,
                json={
                    "token": "test-token",
                    "token_type": "Bearer",
                    "base_url": "https://cdn.test",
                    "expires_at": "9999-01-01T00:00:00+00:00",
                },
            )
        if request.url.host == "v3.fal.media":
            filename = request.headers["X-Fal-File-Name"]
            uploads[filename] = request.content
            return httpx.Response(200, json={"access_url": f"https://cdn.test/{filename}"})
        if request.url.host == "results.test":
            return httpx.Response(200, content=request.url.path[1:].encode())
        if request.method == "POST":
            assert request.url.path == "/" + model
            submitted.append(json.loads(request.content))
            return httpx.Response(
                200,
                json={
                    "request_id": "request-id",
                    "status": "COMPLETED",
                    "response_url": "https://queue.test/result",
                },
            )
        assert request.url.path == "/result"
        return httpx.Response(200, json=output)

    async def exercise():
        async with Session(
            "fal",
            config=FalConfig(api_key="test-key", base_url="https://queue.test"),
            transport=httpx.MockTransport(respond),
        ) as session:
            result = await run_task(
                session,
                Job.from_mapping({"app_id": model, "parameters": parameters}, base_dir=tmp_path),
            )
            assert result.status == "completed"
            assert [await artifact_bytes(item) for item in result.artifacts] == artifacts
            assert {name: result.metadata[name] for name in output} == output

    asyncio.run(exercise())
    assert len(submitted) == 1
    expected = {}
    expected_uploads = {}
    for name, value in parameters.items():
        if name.endswith("_url"):
            expected[name] = f"https://cdn.test/{value}"
            expected_uploads[value] = value.encode()
        elif name.endswith("_urls"):
            expected[name] = [f"https://cdn.test/{filename}" for filename in value]
            expected_uploads.update({filename: filename.encode() for filename in value})
        else:
            expected[name] = value
    assert {name: submitted[0][name] for name in expected} == expected
    assert uploads == expected_uploads
    provider = next(provider for provider in default_registry().all() if provider.name == "fal")
    assert provider.models[model].output_modalities == (modality,)
