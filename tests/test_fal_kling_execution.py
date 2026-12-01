import asyncio
import json

import httpx
import pytest
from typer.testing import CliRunner

from gevanni.core import FalConfig, JobValidationError
from gevanni.core.providers.fal import FalProvider
from gevanni.server import Job, Output, Session

APP_IDS = [
    *[
        f"fal-ai/kling-video/o3/{tier}/{mode}"
        for tier in ("pro", "4k", "standard")
        for mode in (
            "text-to-video",
            "image-to-video",
            "reference-to-video",
            "video-to-video/edit",
            "video-to-video/reference",
        )
    ],
    *[
        f"fal-ai/kling-video/v3/{tier}/{mode}-to-video"
        for tier in ("pro", "4k", "standard", "turbo/pro", "turbo/standard")
        for mode in ("text", "image")
    ],
    *[f"fal-ai/kling-video/v3/{tier}/motion-control" for tier in ("pro", "standard")],
    *[
        f"kling/v4/{mode}"
        for mode in (
            "text-to-video",
            "image-to-video",
            "reference-to-video",
            "video-to-video/edit",
            "flash/text-to-video",
            "flash/image-to-video",
            "flash/reference-to-video",
            "flash/video-to-video",
            "text-to-image",
            "image-to-image",
            "long-image",
        )
    ],
]


def parameters_for(app_id):
    parameters = {"prompt": "A heron takes flight."}
    if app_id.endswith("/image-to-video"):
        field = (
            "start_image_url"
            if app_id.startswith("kling/v4/") or "/v3/" in app_id and "/turbo/" not in app_id
            else "image_url"
        )
        parameters[field] = "https://input.test/first.png"
    if "/video-to-video" in app_id or app_id.endswith("/motion-control"):
        parameters["video_url"] = "https://input.test/video.mp4"
    if app_id.endswith("/motion-control"):
        parameters.update(image_url="https://input.test/actor.png", character_orientation="image")
    if app_id.endswith("/image-to-image"):
        parameters["image_urls"] = ["https://input.test/image.png"]
    return parameters


@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", APP_IDS)
def test_kling_endpoints_validate_locally_and_reject_unknown_parameters(
    tmp_path, monkeypatch, app_id, create_cli
):
    """Each Kling endpoint accepts its inputs and rejects unknown fields before authentication."""
    monkeypatch.delenv("FAL_KEY", raising=False)

    def unexpected_request(request):
        pytest.fail(f"Validation sent {request.method} {request.url}")

    assert app_id in FalProvider.models
    model = FalProvider.model_for(app_id)
    assert model.seed_field is None
    assert "app_id" not in model.model_json_schema()["properties"]
    app = create_cli(transport=httpx.MockTransport(unexpected_request))
    job = {
        "app_id": app_id,
        "parameters": parameters_for(app_id),
        "output_dir": str(tmp_path / "output"),
        "slug": "kling",
    }
    path = tmp_path / "job.json"
    for valid in (True, False):
        if not valid:
            job["parameters"]["unexpected_option"] = True
        if valid:
            assert (
                Session("fal").validate(Job.from_mapping(job, base_dir=tmp_path)).app_id == app_id
            )
        else:
            with pytest.raises(JobValidationError):
                Session("fal").validate(Job.from_mapping(job, base_dir=tmp_path))
        with path.open("w") as stream:
            json.dump(job, stream, indent=2)
        result = CliRunner().invoke(app, ["fal", "validate", "-c", str(path)])
        assert result.exit_code == (0 if valid else 1), result.output
        if not valid:
            assert "unexpected_option" in result.output


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", APP_IDS)
def test_kling_jobs_send_parameters_to_the_selected_endpoint(app_id):
    """Kling jobs send defaults and inputs to the selected endpoint, including aliases."""
    submissions = []
    parameters = parameters_for(app_id)
    expected = FalProvider.validate(Job(app_id=app_id, parameters=parameters))

    def respond(request):
        if request.method == "POST":
            assert request.url.path == "/" + app_id
            submissions.append(json.loads(request.content))
            return httpx.Response(200, json={"request_id": "kling", "status": "COMPLETED"})
        return httpx.Response(200, json={"video": {"url": "data:video/mp4,generated"}})

    async def exercise():
        async with Session(
            "fal",
            config=FalConfig(api_key="test-key", base_url="https://queue.test"),
            transport=httpx.MockTransport(respond),
        ) as session:
            result = await session.run(Job(app_id=app_id, parameters=parameters))
        assert result.artifacts[0].data == b"generated"
        assert result.reference.model == app_id
        assert submissions == [expected.model_dump(exclude_none=True)]
        assert "app_id" not in submissions[0]
        assert "seed" not in submissions[0]

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.req("SP-GEVANNI-45")
def test_kling_image_batches_save_every_image_without_changing_iterations(tmp_path):
    """Two Kling requests each preserve their three-image batch and save separate takes."""
    submissions = []

    def respond(request):
        if request.method == "POST":
            submissions.append(json.loads(request.content))
            return httpx.Response(
                200, json={"request_id": str(len(submissions)), "status": "COMPLETED"}
            )
        return httpx.Response(
            200,
            json={"images": [{"url": f"data:image/png,image-{n}"} for n in range(1, 4)]},
        )

    async def exercise():
        output = Output(output_dir=tmp_path / "output", slug="kling")
        async with Session(
            "fal",
            config=FalConfig(api_key="test-key", base_url="https://queue.test"),
            transport=httpx.MockTransport(respond),
        ) as session:
            results = await session.run_all(
                Job(
                    app_id="kling/v4/text-to-image",
                    parameters={"prompt": "Draw a heron.", "num_images": 3},
                    iterations=2,
                ),
                output=output,
            )
        assert len(results) == len(submissions) == 2
        assert [item["num_images"] for item in submissions] == [3, 3]
        for take, result in enumerate(results, start=1):
            assert len(result.artifacts) == 3
            for batch, artifact in enumerate(result.artifacts, start=1):
                assert artifact.file_path == (
                    output.output_dir / f"v1-{take}/kling_v1-{take}-{batch}.png"
                )
                assert artifact.file_path.read_bytes() == f"image-{batch}".encode()

    asyncio.run(exercise())
