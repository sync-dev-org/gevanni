"""Image, video, audio and geometry endpoints use the shared fal job pipeline.

Fixture defaults come from falx at 00425e8 and the 2026-12-21 fal OpenAPI snapshot.
"""

import asyncio
import json
from pathlib import Path

import httpx
import pytest
from task_support import artifact_bytes, run_iterations, run_task

from gevanni.core import FalConfig, JobValidationError, Session
from gevanni.core.providers.fal import FalProvider
from gevanni.server import Job

CASES = json.loads(
    (Path(__file__).parent / "fixtures/fal/media-models.json").read_text(encoding="utf-8")
)

CONTRACTS = [
    pytest.param(app_id, marks=pytest.mark.req(case.get("requirement", "SP-GEVANNI-59")))
    for app_id, case in CASES.items()
]


@pytest.mark.parametrize("app_id", CONTRACTS)
def test_media_model_validation_without_credentials(app_id, monkeypatch):
    """Local validation identifies unsupported parameters without sending a request."""
    monkeypatch.delenv("FAL_KEY", raising=False)
    transport = httpx.MockTransport(lambda request: pytest.fail("Validation sent a request"))
    parameters = dict(CASES[app_id]["parameters"])
    session = Session("fal", transport=transport)
    assert session.validate(Job(app_id=app_id, parameters=parameters)).app_id == app_id
    parameters["unsupported_option"] = True
    with pytest.raises(JobValidationError) as failure:
        session.validate(Job(app_id=app_id, parameters=parameters))
    assert any("unsupported_option" in issue.location for issue in failure.value.issues)


@pytest.mark.req("SP-GEVANNI-43")
@pytest.mark.parametrize("app_id", CONTRACTS)
def test_endpoints_preserve_parameters_defaults_and_seed_declarations(app_id):
    """Endpoints expose their contract fields and defaults, with seeds left unset."""
    case = CASES[app_id]
    assert app_id in FalProvider.models
    model = FalProvider.model_for(app_id)
    assert model is FalProvider.model_for(case["canonical_app_id"])
    assert model.seed_field == case["seed_field"]
    parameters = FalProvider.validate(Job(app_id=app_id, parameters=case["parameters"]))
    expected = dict(case["expected"])
    if model.seed_field is not None:
        # SP-GEVANNI-59 leaves declared seeds unset even when falx supplies a default.
        expected[model.seed_field] = None
    assert parameters.model_dump() == expected
    schema = model.model_json_schema()
    assert set(schema["properties"]) == set(case["expected"])
    assert "app_id" not in schema.get("required", [])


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
        second = {
            **file,
            "url": file["url"].replace("https://cdn.test/", "https://cdn.test/second/"),
        }
        return httpx.Response(200, json={"outputs": [file, second]})

    async def exercise():
        async with Session(
            "fal",
            config=FalConfig(api_key="test-key", base_url="https://queue.test"),
            transport=httpx.MockTransport(respond),
        ) as session:
            results = await run_iterations(
                session, Job(app_id=app_id, parameters=parameters, iterations=2)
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
            for _take, result in enumerate(results, 1):
                assert len(result.artifacts) == 2
                for _batch, artifact in enumerate(result.artifacts, 1):
                    assert await artifact_bytes(artifact) == b"result"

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
            assert "public http or https URL" in failure.value.issues[0].message
            assert submissions == []
            result = await run_task(session, Job(app_id=app_id, parameters={"image_url": image}))
            assert await artifact_bytes(result.artifacts[0]) == b"result"
        assert submissions == [{"image_url": image, "autocrop": False, "sync_mode": False}]

    asyncio.run(exercise())
