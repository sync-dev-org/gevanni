"""Topaz video models expose one submission endpoint per model (core)."""

import asyncio
import json
from dataclasses import asdict

import httpx
import pytest
from pydantic import ValidationError
from task_support import artifact_bytes
from test_topaz import video_parameters

from gevanni.core import InteractionReference, Job, JobValidationError, Session, TopazConfig
from gevanni.core.providers.topaz import TopazProvider

VIDEO_MODELS = {
    "topaz/proteus": "prob-4",
    "topaz/astra-2": "ast-2",
    "topaz/starlight-precise-2.5": "slp-2.5",
    "topaz/starlight-precise-2.6": "slp-2.6",
    "topaz/starlight-fast-2": "slf-2",
    "topaz/starlight-hq": "slhq-1",
    "topaz/starlight-mini": "slm-1",
    "topaz/starlight-sharp": "wonder-1",
}
ENDPOINT_MODELS = [app_id + suffix for app_id in VIDEO_MODELS for suffix in ("", "/express")]


@pytest.mark.req("SP-GEVANNI-61")
@pytest.mark.req("SP-GEVANNI-64")
def test_each_video_model_lists_both_submission_endpoints():
    """Every registered video model has a regular ID and a distinct express ID."""
    assert {
        app_id for app_id, model in TopazProvider.models.items() if model.api_family == "video"
    } == set(ENDPOINT_MODELS)


@pytest.mark.req("SP-GEVANNI-61")
@pytest.mark.req("SP-GEVANNI-64")
@pytest.mark.parametrize("app_id", ENDPOINT_MODELS)
@pytest.mark.parametrize("flag", [False, True])
def test_video_endpoint_models_reject_input_route_switches(tmp_path, app_id, flag):
    """Video schemas omit express and reject either value of the old route-switching field."""
    source = tmp_path / "input.mp4"
    source.write_bytes(b"video")
    model = TopazProvider.model_for(app_id)
    schema = model.model_json_schema()
    properties = schema["properties"]
    assert "express" not in properties
    assert ("source_external" in properties) == app_id.endswith("/express")
    assert "destination_external" in properties
    assert ("source_path" in schema["required"]) == (not app_id.endswith("/express"))
    with pytest.raises(ValidationError) as caught:
        TopazProvider.validate(
            Job(app_id=app_id, parameters=video_parameters(source, express=flag))
        )
    assert any(
        error["loc"] == ("express",) and error["type"] == "extra_forbidden"
        for error in caught.value.errors()
    )


@pytest.mark.req("SP-GEVANNI-61")
@pytest.mark.parametrize("app_id", VIDEO_MODELS)
def test_regular_video_models_reject_express_sources(tmp_path, app_id):
    """Regular submissions reject external sources even with complete local video metadata."""
    source = tmp_path / "input.mp4"
    source.write_bytes(b"video")
    with pytest.raises(ValidationError) as caught:
        TopazProvider.validate(
            Job(
                app_id=app_id,
                parameters=video_parameters(
                    source, source_external={"presigned_url": "https://storage.test/source.mp4"}
                ),
            )
        )
    assert any(
        error["loc"] == ("source_external",) and error["type"] == "extra_forbidden"
        for error in caught.value.errors()
    )


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("app_id", ["topaz/proteus", "topaz/proteus/express"])
@pytest.mark.parametrize("unreadable", [False, True], ids=["missing", "unreadable"])
def test_video_submission_rejects_an_unusable_local_source(
    tmp_path, app_id, unreadable, remove_read_permission
):
    """Both video endpoints locate unusable files before sending, even with full metadata."""
    source = tmp_path / "video.mp4"
    source.write_bytes(b"input")
    parameters = video_parameters(source, source_path=source.name)
    session = Session("topaz")
    job = Job.from_mapping({"app_id": app_id, "parameters": parameters}, base_dir=tmp_path)
    assert session.validate(job).app_id == app_id

    if unreadable:
        remove_read_permission(source)
        hints = ("exists but cannot be read", "read permission", "path to a readable file")
    else:
        parameters["source_path"] = "missing.mp4"
        job = Job.from_mapping({"app_id": app_id, "parameters": parameters}, base_dir=tmp_path)
        hints = ("existing local file", "Correct the file path in source_path")

    def respond(request):
        pytest.fail(f"Unexpected provider request: {request.method} {request.url}")

    async def run():
        config = TopazConfig(api_key="synthetic", base_url="https://topaz.test")
        async with Session("topaz", config=config, transport=httpx.MockTransport(respond)) as live:
            with pytest.raises(JobValidationError) as caught:
                await live.run(job)
        return caught.value.issues

    with pytest.raises(JobValidationError) as validated:
        session.validate(job)
    (issue,) = validated.value.issues
    assert issue.location == ("source_path",)
    assert "source_path" in issue.message
    assert all(hint in issue.message for hint in hints)
    assert asyncio.run(run()) == (issue,)


@pytest.mark.req("SP-GEVANNI-61")
@pytest.mark.req("SP-GEVANNI-47")
@pytest.mark.parametrize("app_id", ENDPOINT_MODELS)
def test_video_models_submit_to_their_endpoint_and_restore_references(tmp_path, app_id):
    """Each endpoint uploads, completes, fetches in a new session and cancels its own reference."""
    source = tmp_path / "input.mp4"
    source.write_bytes(b"video")
    express = app_id.endswith("/express")
    model_code = VIDEO_MODELS[app_id.removesuffix("/express")]
    calls = []
    cancelled = False

    def respond(request):
        nonlocal cancelled
        calls.append((request.method, request.url.path))
        if request.method == "POST":
            assert request.url.path == ("/video/express" if express else "/video/")
            payload = json.loads(request.content)
            assert payload["filters"][0]["model"] == model_code
            assert "express" not in payload
            if express:
                assert payload["source"] == {"container": "mp4"}
            else:
                assert payload["source"]["size"] == len(b"video")
                assert payload["source"]["resolution"] == {"width": 32, "height": 24}
            return httpx.Response(
                200,
                json={
                    "requestId": "accepted",
                    **({"uploadUrls": ["https://storage.test/upload"]} if express else {}),
                },
            )
        if request.url.path == "/video/accepted/accept":
            assert not express
            return httpx.Response(200, json={"urls": ["https://storage.test/upload"]})
        if request.method == "PUT":
            assert request.content == b"video"
            assert "X-API-Key" not in request.headers
            return httpx.Response(200, headers={"ETag": "part"})
        if request.url.path == "/video/accepted/complete-upload/":
            assert not express
            assert json.loads(request.content) == {
                "uploadResults": [{"partNum": 1, "eTag": "part"}]
            }
            return httpx.Response(204)
        if request.method == "DELETE":
            assert request.url.path == "/video/accepted"
            cancelled = True
            return httpx.Response(204)
        if request.url.path == "/video/accepted/status":
            return httpx.Response(
                200,
                json={
                    "status": "canceled" if cancelled else "complete",
                    "download": {"url": "https://storage.test/output.mp4"},
                },
            )
        assert request.url == "https://storage.test/output.mp4"
        return httpx.Response(200, content=b"enhanced-video")

    async def exercise():
        config = TopazConfig("synthetic-key", "https://topaz.test")
        transport = httpx.MockTransport(respond)
        async with Session(
            TopazProvider, config=config, transport=transport, poll_interval=0
        ) as first:
            result = await first.run(Job(app_id=app_id, parameters=video_parameters(source)))
            assert result.status == "completed"
            assert await artifact_bytes(result.artifacts[0]) == b"enhanced-video"
        reference = InteractionReference(**asdict(result.reference))
        assert reference.model == app_id
        source.unlink()
        async with Session(TopazProvider, config=config, transport=transport) as second:
            fetched = await second.fetch(reference)
            assert fetched.status == "completed"
            assert await artifact_bytes(fetched.artifacts[0]) == b"enhanced-video"
            assert (await second.cancel(reference)).status == "cancelled"

    asyncio.run(exercise())
    assert calls == [
        ("POST", "/video/express" if express else "/video/"),
        *([] if express else [("PATCH", "/video/accepted/accept")]),
        ("PUT", "/upload"),
        *([] if express else [("PATCH", "/video/accepted/complete-upload/")]),
        ("GET", "/video/accepted/status"),
        ("GET", "/output.mp4"),
        ("GET", "/video/accepted/status"),
        ("GET", "/output.mp4"),
        ("DELETE", "/video/accepted"),
        ("GET", "/video/accepted/status"),
    ]


@pytest.mark.req("SP-GEVANNI-61")
@pytest.mark.parametrize("app_id", ENDPOINT_MODELS)
def test_video_estimates_preserve_each_endpoints_availability(tmp_path, app_id):
    """Regular models estimate through video/; express models explain post-submission costs."""
    source = tmp_path / "input.mp4"
    source.write_bytes(b"video")
    calls = []

    def respond(request):
        calls.append((request.method, request.url.path))
        assert json.loads(request.content)["source"]["size"] == len(b"video")
        return httpx.Response(200, json={"requestId": "estimate", "estimates": {"cost": [1, 2]}})

    async def exercise():
        async with Session(
            TopazProvider,
            config=TopazConfig("synthetic-key", "https://topaz.test"),
            transport=httpx.MockTransport(respond),
        ) as session:
            job = Job(app_id=app_id, parameters=video_parameters(source))
            if app_id.endswith("/express"):
                with pytest.raises(JobValidationError) as caught:
                    await session.estimate(job)
                assert any(
                    "only after submission" in issue.message for issue in caught.value.issues
                )
            else:
                result = await session.estimate(job)
                assert result == {"requestId": "estimate", "estimates": {"cost": [1, 2]}}

    asyncio.run(exercise())
    assert calls == ([] if app_id.endswith("/express") else [("POST", "/video/")])
