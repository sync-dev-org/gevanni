"""Image, video, audio and geometry endpoints use the shared fal job pipeline.

Fixture parameters and defaults come from falx's model definitions at 00425e8.
"""

import asyncio
import json
from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner

from gevanni.core import FalConfig, JobValidationError
from gevanni.core.providers.fal import FalProvider
from gevanni.server import Job, Output, Session

CASES = json.loads((Path(__file__).parent / "fixtures/fal/media-models.json").read_text())


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.req("SP-GEVANNI-43")
@pytest.mark.parametrize("app_id", CASES)
def test_endpoints_preserve_parameters_defaults_and_seed_declarations(app_id):
    """Each endpoint exposes falx's parameters and defaults, including aliases and seeds."""
    case = CASES[app_id]
    assert app_id in FalProvider.models
    model = FalProvider.model_for(app_id)
    assert model is FalProvider.model_for(case["canonical_app_id"])
    assert model.seed_field == case["seed_field"]
    parameters = FalProvider.validate(Job(app_id=app_id, parameters=case["parameters"]))
    assert parameters.model_dump() == case["expected"]
    schema = model.model_json_schema()
    assert set(schema["properties"]) == set(case["expected"])
    assert "app_id" not in schema.get("required", [])


@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", CASES)
def test_library_and_cli_validate_endpoints_without_credentials(
    tmp_path, monkeypatch, app_id, create_cli
):
    """Service validation rejects unsupported fields before provider HTTP for every endpoint."""
    monkeypatch.delenv("FAL_KEY", raising=False)

    def unexpected(request):
        pytest.fail(f"Validation sent {request.method} {request.url}")

    transport = httpx.MockTransport(unexpected)
    parameters = dict(CASES[app_id]["parameters"])
    session = Session("fal", transport=transport)
    assert session.validate(Job(app_id=app_id, parameters=parameters)).app_id == app_id
    path = tmp_path / "job.json"
    app = create_cli(transport=transport)
    for invalid in (False, True):
        if invalid:
            parameters["unsupported_option"] = True
            with pytest.raises(JobValidationError) as failure:
                session.validate(Job(app_id=app_id, parameters=parameters))
            assert any("unsupported_option" in issue.location for issue in failure.value.issues)
        with path.open("w") as stream:
            json.dump(
                {
                    "app_id": app_id,
                    "parameters": parameters,
                    "output_dir": str(tmp_path / "output"),
                    "slug": "sample",
                },
                stream,
                indent=2,
            )
        result = CliRunner().invoke(app, ["fal", "validate", "-c", str(path)])
        assert result.exit_code == int(invalid), result.output
        if invalid:
            assert "unsupported_option" in result.output


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.req("SP-GEVANNI-43")
@pytest.mark.req("SP-GEVANNI-45")
@pytest.mark.req("SP-GEVANNI-51")
@pytest.mark.parametrize(
    ("app_id", "file", "extension"),
    [
        ("ideogram/v4.6", {"url": "data:image/png,result"}, ".png"),
        ("blackforestlabs/flux-3/text-to-video/draft", {"url": "data:video/mp4,result"}, ".mp4"),
        ("alibaba/qwen-audio-3-tts", {"url": "data:audio/mpeg,result"}, ".mp3"),
        ("recraft/vectorize/pro", {"url": "https://cdn.test/result.svg"}, ".svg"),
        (
            "speridlabs/idol/max/turbo",
            {"url": "https://cdn.test/result", "file_name": "object.glb"},
            ".glb",
        ),
    ],
)
def test_representative_outputs_use_job_endpoint_and_shared_storage(
    tmp_path, app_id, file, extension
):
    """Aliases submit to their job's endpoint and all supported media shapes are saved."""
    submissions = []
    case = CASES[app_id]
    parameters = dict(case["parameters"])
    if "num_images" in case["expected"]:
        parameters["num_images"] = 2

    def respond(request):
        if request.method == "POST":
            assert request.url.path == "/" + app_id
            submissions.append(json.loads(request.content))
            return httpx.Response(
                200, json={"request_id": str(len(submissions)), "status": "COMPLETED"}
            )
        if request.url.host == "cdn.test":
            return httpx.Response(200, content=b"result")
        return httpx.Response(200, json={"outputs": [file, file]})

    async def exercise():
        output = Output(output_dir=tmp_path / "output", slug="sample")
        async with Session(
            "fal",
            config=FalConfig(api_key="test-key", base_url="https://queue.test"),
            transport=httpx.MockTransport(respond),
        ) as session:
            results = await session.run_all(
                Job(app_id=app_id, parameters=parameters, iterations=2), output=output
            )
        assert len(results) == len(submissions) == 2
        expected = {key: value for key, value in case["expected"].items() if value is not None}
        if "num_images" in expected:
            expected["num_images"] = 2
        if case["seed_field"]:
            seeds = [item[case["seed_field"]] for item in submissions]
            assert len(set(seeds)) == 2
            assert [result.metadata[case["seed_field"]] for result in results] == seeds
            expected.pop(case["seed_field"], None)
        for submission in submissions:
            sent = dict(submission)
            if case["seed_field"]:
                sent.pop(case["seed_field"])
            assert sent == expected
        for take, result in enumerate(results, 1):
            assert len(result.artifacts) == 2
            for batch, artifact in enumerate(result.artifacts, 1):
                assert (
                    artifact.file_path
                    == output.output_dir / f"v1-{take}/sample_v1-{take}-{batch}{extension}"
                )
                assert artifact.file_path.read_bytes() == b"result"

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-59")
def test_guided_background_removal_preserves_inline_images_and_rejects_bare_base64():
    """Guided removal sends data URIs unchanged and rejects ambiguous bare base64 paths."""
    app_id = "bria/guided-remove-background"
    image = "data:image/png;base64,aW1hZ2U="
    submissions = []

    def respond(request):
        if request.method == "POST":
            assert request.url.path == "/" + app_id
            submissions.append(json.loads(request.content))
            return httpx.Response(200, json={"request_id": "guided", "status": "COMPLETED"})
        return httpx.Response(200, json={"image": {"url": "data:image/png,result"}})

    async def exercise():
        async with Session(
            "fal",
            config=FalConfig(api_key="test-key", base_url="https://queue.test"),
            transport=httpx.MockTransport(respond),
        ) as session:
            with pytest.raises(JobValidationError) as failure:
                session.validate(Job(app_id=app_id, parameters={"image_url": "aW1hZ2U="}))
            assert "public URL or local file path" in failure.value.issues[0].message
            assert submissions == []
            result = await session.run(Job(app_id=app_id, parameters={"image_url": image}))
        assert result.artifacts[0].data == b"result"
        assert submissions == [{"image_url": image, "autocrop": False, "sync_mode": False}]

    asyncio.run(exercise())
