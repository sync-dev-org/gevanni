"""Video, image and music endpoints use gevanni's shared fal path."""

import asyncio
import json

import httpx
import pytest
from typer.testing import CliRunner

from gevanni.core import FalConfig, JobValidationError
from gevanni.core.providers.fal import FalProvider
from gevanni.server import Job, Output, Session

APP_IDS = [
    "lightricks/ltx-2.5/alpha-gen",
    "lightricks/ltx-2.5/hdr",
    "lightricks/ltx-2.5/reframe",
    "lightricks/ltx-2.5/upscale",
    "luma/agent/ray/v3.2/image-to-video",
    "luma/agent/ray/v3.2/reframe",
    "luma/agent/ray/v3.2/text-to-video",
    "luma/agent/ray/v3.2/video-to-video",
    "minimax/h3-image/text-to-image",
    "minimax/h3-image/highspeed/text-to-image",
    "minimax/h3-image/edit",
    "minimax/h3-image/highspeed/edit",
    "minimax/h3/image-to-video",
    "minimax/h3/text-to-video/lora",
    "minimax/h3/image-to-video/lora",
    "minimax/h3/reference-to-video/lora",
    "minimax/h3-max/3d-to-video",
    "minimax/h3-max/camera-controls",
    "minimax/h3-max/extend-video",
    "minimax/h3-max/image-to-video",
    "minimax/h3-max/insert-video",
    "minimax/h3-max/lip-sync/image-to-video",
    "minimax/h3-max/recast",
    "minimax/h3-max/reference-to-video",
    "minimax/h3-max/reframe-video",
    "minimax/h3-max/relight",
    "minimax/h3-max/text-to-video",
    "minimax/h3-max-turbo/extend-video",
    "minimax/h3-max-turbo/image-to-video",
    "minimax/h3-max-turbo/reference-to-video",
    "minimax/h3-max-turbo/text-to-video",
    "minimax/h3/reference-to-video",
    "minimax/h3/text-to-video",
    "minimax/music-3",
    "fal-ai/pixverse/v6/extend",
    "pixverse/v6/max/image-to-video",
    "fal-ai/pixverse/v6/image-to-video",
    "pixverse/v6/max/text-to-video",
    "fal-ai/pixverse/v6/text-to-video",
    "fal-ai/pixverse/v6/transition",
    "fal-ai/vidu/q3/image-to-video",
    "fal-ai/vidu/q3/image-to-video/turbo",
    "fal-ai/vidu/q3/reference-to-video",
    "fal-ai/vidu/q3/reference-to-video/mix",
    "fal-ai/vidu/q3/text-to-video",
    "fal-ai/vidu/q3/text-to-video/turbo",
    "fal-ai/vidu/q4/image-to-video",
    "fal-ai/vidu/q4/reference-to-video",
    "alibaba/wan-3.0/image-to-video",
    "alibaba/wan-3.0-prime/image-to-video",
    "alibaba/wan-3.0-prime/reference-to-video",
    "alibaba/wan-3.0-prime/text-to-video",
    "alibaba/wan-3.0/reference-to-video",
    "alibaba/wan-3.0/text-to-video",
]


def parameters_for(app_id):
    parameters = {"prompt": "A quiet ocean"}
    if app_id.startswith("lightricks/"):
        parameters = {"video_url": "https://input.test/source.mp4"}
        if app_id.endswith("upscale"):
            parameters["resolution"] = "4k"
    elif app_id.startswith("luma/"):
        if app_id.endswith("image-to-video"):
            parameters["image_url"] = "https://input.test/start.png"
        elif app_id.endswith("video-to-video") or app_id.endswith("reframe"):
            parameters["video_url"] = "https://input.test/source.mp4"
            if app_id.endswith("reframe"):
                parameters["aspect_ratio"] = "9:16"
    elif app_id.startswith("minimax/"):
        if app_id == "minimax/music-3":
            parameters["lyrics"] = "[verse]\nMorning light"
        elif app_id.startswith("minimax/h3-image"):
            if app_id.endswith("edit"):
                parameters["image_urls"] = ["https://input.test/ref.png"]
        elif app_id.endswith("lip-sync/image-to-video"):
            parameters = {
                "image_url": "https://input.test/start.png",
                "audio_url": "https://input.test/song.mp3",
            }
        elif app_id.endswith("/lora"):
            parameters["loras"] = [{"path": "owner/adapter", "scale": 0.5}]
        elif (
            app_id.endswith(
                ("camera-controls", "image-to-video", "reference-to-video", "text-to-video")
            )
            and "h3-max" in app_id
        ):
            parameters["prompt_expansion_mode"] = "balanced"
            if app_id.endswith("camera-controls"):
                parameters["image_url"] = "https://input.test/start.png"
        elif app_id.endswith(
            ("extend-video", "insert-video", "recast", "reframe-video", "relight", "3d-to-video")
        ):
            parameters["video_url"] = "https://input.test/source.mp4"
            if app_id.endswith("insert-video"):
                parameters.update(start_time=2, resume_time=6)
            elif app_id.endswith("recast"):
                parameters["reference_image_urls"] = ["https://input.test/ref.png"]
            elif app_id.endswith("relight"):
                parameters.pop("prompt")
                parameters["reference_image_url"] = "https://input.test/light.png"
    elif "pixverse" in app_id:
        if app_id.endswith("image-to-video"):
            parameters["image_url"] = "https://input.test/start.png"
        elif app_id.endswith("extend"):
            parameters["video_url"] = "https://input.test/source.mp4"
        elif app_id.endswith("transition"):
            parameters.update(
                first_image_url="https://input.test/start.png",
                end_image_url="https://input.test/end.png",
            )
    elif "/vidu/" in app_id:
        if "image-to-video" in app_id:
            parameters["image_url"] = "https://input.test/start.png"
        elif "/q3/reference-to-video" in app_id:
            parameters["reference_image_urls"] = ["https://input.test/ref.png"]
    elif app_id.startswith("alibaba/wan") and app_id.endswith("image-to-video"):
        parameters["start_image_url"] = "https://input.test/start.png"
    return parameters


@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", APP_IDS)
def test_video_families_validate_jobs_and_reject_unknown_fields_without_credentials(
    tmp_path, monkeypatch, app_id, create_cli
):
    """Each migrated endpoint accepts valid jobs and rejects unknown parameters locally."""
    monkeypatch.delenv("FAL_KEY", raising=False)

    def unexpected_request(request):
        pytest.fail(f"Validation sent {request.method} {request.url}")

    app = create_cli(transport=httpx.MockTransport(unexpected_request))
    parameters = parameters_for(app_id)
    session = Session("fal")
    validated = session.validate(Job(app_id=app_id, parameters=parameters))
    assert validated.app_id == app_id
    with pytest.raises(JobValidationError):
        session.validate(Job(app_id=app_id, parameters={**parameters, "unknown_option": True}))
    schema = FalProvider.model_for(app_id).model_json_schema()
    assert "app_id" not in schema["properties"]
    path = tmp_path / "job.json"
    job = {
        "app_id": app_id,
        "parameters": parameters,
        "output_dir": str(tmp_path / "output"),
        "slug": "sample",
    }
    for invalid in (False, True):
        job["parameters"] = {**parameters, **({"unknown_option": True} if invalid else {})}
        with path.open("w") as stream:
            json.dump(job, stream, indent=2)
        result = CliRunner().invoke(app, ["fal", "validate", "-c", str(path)])
        assert result.exit_code == int(invalid), result.output
        if invalid:
            assert "unknown_option" in result.output


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.req("SP-GEVANNI-43")
@pytest.mark.req("SP-GEVANNI-45")
@pytest.mark.req("SP-GEVANNI-51")
@pytest.mark.parametrize("app_id", APP_IDS)
def test_video_families_send_parameters_to_the_selected_endpoint_and_save_each_take(
    tmp_path, app_id
):
    """Every endpoint preserves arguments, automatic seeds, batch sizes and generated media."""
    submissions = []
    parameters = parameters_for(app_id)
    is_image = app_id.startswith("minimax/h3-image")
    if is_image:
        parameters["num_images"] = 2
    if (
        app_id.startswith("lightricks/")
        or app_id.startswith("luma/")
        or app_id.endswith("3d-to-video")
        or is_image
    ):
        seed_field = None
    else:
        seed_field = "seed"
    assert FalProvider.model_for(app_id).seed_field == seed_field
    expected = FalProvider.validate(Job(app_id=app_id, parameters=parameters)).model_dump(
        exclude_none=True
    )
    suffix = (
        ".png"
        if is_image
        else ".mp3"
        if app_id == "minimax/music-3"
        else ".exr"
        if app_id.endswith("/hdr")
        else ".mp4"
    )
    content = b"generated media"
    artifact_count = 2 if is_image else 1

    def respond(request):
        if request.method == "POST":
            assert request.url.path == "/" + app_id
            submissions.append(json.loads(request.content))
            return httpx.Response(
                200, json={"request_id": str(len(submissions)), "status": "COMPLETED"}
            )
        if request.url.host == "output.test":
            return httpx.Response(200, content=content)
        return httpx.Response(
            200,
            json={
                "outputs": [
                    {"url": f"https://output.test/result-{index}{suffix}"}
                    for index in range(artifact_count)
                ]
            },
        )

    async def exercise():
        async with Session(
            "fal",
            config=FalConfig(api_key="test-key", base_url="https://queue.test"),
            transport=httpx.MockTransport(respond),
        ) as session:
            results = await session.run_all(
                Job(app_id=app_id, parameters=parameters, iterations=2),
                output=Output(output_dir=tmp_path, slug="sample"),
            )
        assert len(results) == len(submissions) == 2
        if seed_field:
            seeds = [item[seed_field] for item in submissions]
            assert seeds[0] != seeds[1]
            assert [r.metadata[seed_field] for r in results] == seeds
        for take, (submission, result) in enumerate(zip(submissions, results, strict=True), 1):
            assert {
                key: value for key, value in submission.items() if key != seed_field
            } == expected
            assert "app_id" not in submission
            assert len(result.artifacts) == artifact_count
            for batch, artifact in enumerate(result.artifacts, 1):
                assert (
                    artifact.file_path
                    == tmp_path / f"v1-{take}" / f"sample_v1-{take}-{batch}{suffix}"
                )
                assert artifact.file_path.read_bytes() == content

    asyncio.run(exercise())
