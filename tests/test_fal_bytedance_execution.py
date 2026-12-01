"""ByteDance jobs use the shared validation, upload, batching and storage paths."""

import asyncio
import json

import httpx
import pytest
from typer.testing import CliRunner

from gevanni.core import FalConfig
from gevanni.core.providers.fal import FalProvider
from gevanni.server import Job, Output, Session

SEEDREAM_IDS = [
    "fal-ai/bytedance/seedream/v4.5/edit",
    "fal-ai/bytedance/seedream/v4.5/text-to-image",
    "fal-ai/bytedance/seedream/v5/lite/edit",
    "fal-ai/bytedance/seedream/v5/lite/text-to-image",
    *[
        f"bytedance/seedream/{tier}/{mode}"
        for tier in ("v5/lite", "v5/pro", "v5/flash", "v5.5", "v5/pro/us")
        for mode in ("edit", "text-to-image")
    ],
    *[f"bytedance/seedream/{tier}/layerize" for tier in ("v5/pro", "v5/flash", "v5.5")],
]
SEEDANCE_IDS = [
    f"bytedance/seedance-{tier}/{mode}-to-video"
    for tier in ("2.0", "2.0/fast", "2.0/mini", "2.0/us", "2.5", "2.5/flash", "2.5/us")
    for mode in ("image", "reference", "text")
]
APP_IDS = [
    "bytedance/seed-tts/v3",
    *SEEDREAM_IDS,
    *SEEDANCE_IDS,
    "bytedance/seedance-2.5/us/draft/complete",
]


def parameters_for(app_id):
    if app_id == "bytedance/seed-tts/v3":
        return {"text": "Hello from Seed TTS."}
    if app_id.endswith("/draft/complete"):
        return {"draft_id": "draft-from-preview"}
    if app_id.endswith("/layerize"):
        return {"image_url": "https://input.test/layers.png"}
    parameters = {"prompt": "A crane flies over a lake."}
    if app_id.endswith("/edit"):
        parameters["image_urls"] = ["https://input.test/reference.png"]
    if app_id.endswith("/image-to-video"):
        parameters["image_url"] = "https://input.test/start.png"
    return parameters


@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", APP_IDS)
def test_bytedance_jobs_validate_in_session_and_cli_without_credentials(
    app_id, tmp_path, monkeypatch, create_cli
):
    """The service validates every migrated endpoint and rejects unknown parameters."""
    monkeypatch.delenv("FAL_KEY", raising=False)
    assert app_id in FalProvider.models
    parameters = parameters_for(app_id)
    validated = Session("fal").validate(Job(app_id=app_id, parameters=parameters))
    assert validated.app_id == app_id
    assert "app_id" not in FalProvider.model_for(app_id).model_json_schema()["properties"]

    def unexpected_request(request):
        pytest.fail(f"Validation sent {request.method} {request.url}")

    app = create_cli(transport=httpx.MockTransport(unexpected_request))
    path = tmp_path / "job.json"
    for extra, expected_code in [({}, 0), ({"unknown_parameter": True}, 1)]:
        with path.open("w") as stream:
            json.dump(
                {
                    "app_id": app_id,
                    "parameters": {**parameters, **extra},
                    "output_dir": str(tmp_path / "output"),
                    "slug": "sample",
                },
                stream,
                indent=2,
            )
        result = CliRunner().invoke(app, ["fal", "validate", "-c", str(path)])
        assert result.exit_code == expected_code, result.output
        if expected_code:
            assert "unknown_parameter" in result.output


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", APP_IDS)
def test_bytedance_parameters_reach_the_requested_endpoint(app_id):
    """Canonical and alias endpoints receive parameters without app_id in the body."""
    submissions = []

    def respond(request):
        if request.method == "POST":
            assert request.url.path == "/" + app_id
            submissions.append(json.loads(request.content))
            return httpx.Response(200, json={"request_id": "result", "status": "COMPLETED"})
        mime = (
            "audio/mpeg"
            if "seed-tts" in app_id
            else "image/png"
            if "seedream" in app_id
            else "video/mp4"
        )
        return httpx.Response(200, json={"file": {"url": f"data:{mime},generated"}})

    async def exercise():
        parameters = parameters_for(app_id)
        async with Session(
            "fal",
            config=FalConfig(api_key="test-key", base_url="https://queue.test"),
            transport=httpx.MockTransport(respond),
        ) as session:
            expected = FalProvider.validate(Job(app_id=app_id, parameters=parameters))
            result = await session.run(Job(app_id=app_id, parameters=parameters))
        assert result.status == "completed"
        assert result.reference.model == app_id
        assert result.artifacts[0].data == b"generated"
        sent = submissions[0]
        assert "app_id" not in sent
        assert sent.items() >= expected.model_dump(exclude_none=True).items()
        if expected.seed_field is None:
            assert "seed" not in sent

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("prefix", ["fal-ai/", ""])
@pytest.mark.parametrize(
    ("return_urls", "expected"),
    [("true", True), ("false", False), ("1", True), ("0", False), (True, True), (False, False)],
)
def test_seedream_lite_preserves_boolean_url_preference(
    prefix, return_urls, expected, tmp_path, create_cli
):
    """Boolean values and strings become the same preference in validation and requests."""
    app_id = prefix + "bytedance/seedream/v5/lite/text-to-image"
    parameters = {"prompt": "A crane.", "return_byteplus_urls": return_urls}
    submissions = []

    def respond(request):
        if request.method == "POST":
            assert request.url.path == "/" + app_id
            submissions.append(json.loads(request.content))
            return httpx.Response(200, json={"request_id": "lite", "status": "COMPLETED"})
        return httpx.Response(200, json={"images": [{"url": "data:image/png,generated"}]})

    job = Job(app_id=app_id, parameters=parameters)
    assert Session("fal").validate(job).app_id == app_id
    assert FalProvider.validate(job).return_byteplus_urls is expected
    path = tmp_path / "job.json"
    with path.open("w") as stream:
        json.dump(
            {
                "app_id": app_id,
                "parameters": parameters,
                "output_dir": str(tmp_path / "output"),
                "slug": "crane",
            },
            stream,
            indent=2,
        )
    result = CliRunner().invoke(
        create_cli(transport=httpx.MockTransport(respond)), ["fal", "validate", "-c", str(path)]
    )
    assert result.exit_code == 0, result.output
    assert submissions == []

    async def exercise():
        async with Session(
            "fal",
            config=FalConfig(api_key="test-key", base_url="https://queue.test"),
            transport=httpx.MockTransport(respond),
        ) as session:
            result = await session.run(job)
        assert result.artifacts[0].data == b"generated"
        assert submissions[0]["return_byteplus_urls"] is expected

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.req("SP-GEVANNI-43")
@pytest.mark.parametrize("seed", [None, 0, -42])
def test_seedream_image_batches_and_iteration_seeds_are_saved(tmp_path, seed):
    """Two iterations preserve two images each and the selected automatic or fixed seed."""
    submissions = []

    def respond(request):
        if request.method == "POST":
            submissions.append(json.loads(request.content))
            return httpx.Response(
                200, json={"request_id": str(len(submissions)), "status": "COMPLETED"}
            )
        take = request.url.path.rsplit("/", 1)[-1]
        return httpx.Response(
            200,
            json={
                "images": [{"url": f"data:image/png,take-{take}-image-{batch}"} for batch in (1, 2)]
            },
        )

    async def exercise():
        parameters = {"prompt": "A crane.", "num_images": 2, "max_images": 1}
        if seed is not None:
            parameters["seed"] = seed
        output = Output(output_dir=tmp_path / "output", slug="crane")
        async with Session(
            "fal",
            config=FalConfig(api_key="test-key", base_url="https://queue.test"),
            transport=httpx.MockTransport(respond),
        ) as session:
            results = await session.run_all(
                Job(
                    app_id="fal-ai/bytedance/seedream/v4.5/text-to-image",
                    parameters=parameters,
                    iterations=2,
                ),
                output=output,
            )
        assert len(results) == len(submissions) == 2
        assert [sent["num_images"] for sent in submissions] == [2, 2]
        seeds = [sent["seed"] for sent in submissions]
        assert len(set(seeds)) == (2 if seed is None else 1)
        if seed is not None:
            assert seeds == [seed, seed]
        assert [result.metadata["seed"] for result in results] == seeds
        for take, result in enumerate(results, start=1):
            assert len(result.artifacts) == 2
            for batch, artifact in enumerate(result.artifacts, start=1):
                assert artifact.file_path == (
                    output.output_dir / f"v1-{take}/crane_v1-{take}-{batch}.png"
                )
                assert artifact.file_path.read_bytes() == f"take-{take}-image-{batch}".encode()

    asyncio.run(exercise())
