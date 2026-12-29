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
    "topaz/starlight-2.7": "sl-2.7",
    "topaz/starlight-fast-2": "slf-2",
    "topaz/starlight-fast-3": "slf-3",
    "topaz/starlight-mini": "slm-1",
    "topaz/hyperion-3-hdr": "hyp-3",
    "topaz/hyperion-3-bit-depth": "hbd-1",
}
ENDPOINT_MODELS = [app_id + suffix for app_id in VIDEO_MODELS for suffix in ("", "/express")]
METADATA_EXPRESS_MODELS = (
    "topaz/starlight-2.7/express",
    "topaz/starlight-fast-3/express",
    "topaz/hyperion-3-hdr/express",
    "topaz/hyperion-3-bit-depth/express",
)


def endpoint_parameters(app_id, source, **updates):
    parameters = video_parameters(source)
    if app_id.removesuffix("/express") in {"topaz/hyperion-3-hdr", "topaz/hyperion-3-bit-depth"}:
        parameters["output_width"] = parameters["input_width"]
        parameters["output_height"] = parameters["input_height"]
    return parameters | updates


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
            if app_id in METADATA_EXPRESS_MODELS:
                assert payload["source"] == {
                    "container": "mp4",
                    "frameCount": 24,
                    "frameRate": 24,
                    "resolution": {"width": 32, "height": 24},
                }
            elif express:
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
            result = await first.run(
                Job(app_id=app_id, parameters=endpoint_parameters(app_id, source))
            )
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
            job = Job(app_id=app_id, parameters=endpoint_parameters(app_id, source))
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


@pytest.mark.req("SP-GEVANNI-223")
@pytest.mark.parametrize(
    ("source_field", "value"),
    [
        ("source_path", None),
        ("source_url", "https://storage.test/image.png?size=small&format=png"),
        ("source_id", "existing-image"),
    ],
)
@pytest.mark.parametrize(
    ("app_id", "endpoint", "model", "parameters", "sent"),
    [
        ("topaz/wonder-4", "enhance-gen", "Wonder 4", {}, {}),
        (
            "topaz/standard-2",
            "enhance",
            "Standard V2",
            {},
            {
                "sharpen": "0.5",
                "fix_compression": "0.5",
                "denoise": "0.5",
                "subject_detection": "All",
                "face_enhancement": "true",
                "face_enhancement_strength": "0.8",
                "face_enhancement_creativity": "0",
            },
        ),
        (
            "topaz/standard-2",
            "enhance",
            "Standard V2",
            {
                "subject_detection": "Foreground",
                "face_enhancement": False,
                "face_enhancement_strength": 0.25,
                "face_enhancement_creativity": 0.75,
            },
            {
                "sharpen": "0.5",
                "fix_compression": "0.5",
                "denoise": "0.5",
                "subject_detection": "Foreground",
                "face_enhancement": "false",
                "face_enhancement_strength": "0.25",
                "face_enhancement_creativity": "0.75",
            },
        ),
    ],
)
def test_topaz_image_models_send_the_correct_multipart_request(
    tmp_path, app_id, endpoint, model, parameters, sent, source_field, value
):
    """Both image endpoints receive exactly one source in a multipart form.

    On 2026-12-21, Wonder 4 and Standard V2 requests with source_url pointing to
    Topaz's Bird.png and application/x-www-form-urlencoded returned HTTP 400
    "Request must be multipart/form-data". Neither response had a request ID.
    """
    from email.parser import BytesParser
    from email.policy import default

    if source_field == "source_path":
        source = tmp_path / "input.png"
        source.write_bytes(b"source image")
        value = str(source)
        expected_source = {"image": b"source image"}
    else:
        expected_source = {source_field: value.encode()}

    def respond(request):
        if request.url.path == "/image/v1/status/image-job":
            return httpx.Response(200, json={"status": "Completed", "output_format": "jpeg"})
        if request.url.path == "/image/v1/download/image-job":
            return httpx.Response(200, json={"download_url": "https://storage.test/image.jpg"})
        assert request.method == "POST"
        assert request.url.path == f"/image/v1/{endpoint}/async"
        message = BytesParser(policy=default).parsebytes(
            f"Content-Type: {request.headers['content-type']}\r\n\r\n".encode() + request.content
        )
        assert message.get_content_type() == "multipart/form-data"
        assert [part.get_filename() for part in message.iter_parts() if part.get_filename()] == (
            ["input.png"] if source_field == "source_path" else []
        )
        fields = {
            part.get_param("name", header="content-disposition"): part.get_payload(decode=True)
            for part in message.iter_parts()
        }
        assert fields == {
            **expected_source,
            "model": model.encode(),
            "output_format": b"jpeg",
            "crop_to_fill": b"false",
            **{key: value.encode() for key, value in sent.items()},
        }
        return httpx.Response(200, json={"process_id": "image-job", "status": "Pending"})

    async def exercise():
        async with Session(
            "topaz",
            config=TopazConfig(api_key="synthetic", base_url="https://topaz.test"),
            transport=httpx.MockTransport(respond),
            poll_interval=0,
        ) as session:
            job = Job(app_id=app_id, parameters=parameters | {source_field: value})
            result = await session.run(job)
            assert result.reference is not None
            assert result.reference.request_id == "image-job"
            assert result.reference.model == app_id

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-223")
@pytest.mark.parametrize("suffix", ("", "/express"))
@pytest.mark.parametrize("profile", ("422", "422 Std"))
def test_fast_3_sends_the_requested_standard_prores_profile(tmp_path, suffix, profile):
    """On 2026-12-21 Fast 3 completed both ProRes/MOV requests at 320x180, 24 fps.

    POST /video/ with videoProfile "422" (01a297fb-58a9-736e-b84f-ee51625d2081)
    and "422 Std" (01a297fb-4fea-761a-998f-ec1db7eebb35) each produced a
    one-second video that ffprobe identified as ProRes Standard.
    """
    source = tmp_path / "input.mp4"
    source.write_bytes(b"video")
    parameters = video_parameters(
        source, video_encoder="ProRes", video_profile=profile, output_container="mov"
    )
    job = Job(app_id=f"topaz/starlight-fast-3{suffix}", parameters=parameters)
    sent = []
    urls = ["https://storage.test/upload"]

    def respond(request):
        if request.method == "POST":
            sent.append((request.url.path, json.loads(request.content)["output"]))
            return httpx.Response(200, json={"requestId": "video", "uploadUrls": urls})
        if request.url.path.endswith("/accept"):
            return httpx.Response(200, json={"urls": urls})
        if request.url.path.endswith("/status"):
            return httpx.Response(
                200,
                json={"status": "complete", "download": {"url": "https://storage.test/out.mov"}},
            )
        return httpx.Response(200, headers={"ETag": "part"})

    async def exercise():
        async with Session(
            "topaz",
            config=TopazConfig("synthetic-key", "https://topaz.test"),
            transport=httpx.MockTransport(respond),
            poll_interval=0,
        ) as session:
            assert (await session.run(job)).status == "completed"

    asyncio.run(exercise())
    ((endpoint, output),) = sent
    assert endpoint == ("/video/express" if suffix else "/video/")
    assert output["videoEncoder"] == "ProRes"
    assert output["videoProfile"] == profile
    assert output["container"] == "mov"


@pytest.mark.req("SP-GEVANNI-223")
@pytest.mark.parametrize("suffix", ("", "/express"))
def test_hyperion_hdr_output_formats_reach_topaz(tmp_path, suffix):
    """Hyperion converts with EXR or ProRes; the EXR sequence leaves container unset."""
    source = tmp_path / "input.mp4"
    source.write_bytes(b"video")
    app_id = f"topaz/hyperion-3-hdr{suffix}"
    for encoder, profile, container in (
        ("EXR", None, None),
        ("EXR", "Rec2020", None),
        ("ProRes", "4444 XQ", "mov"),
    ):
        model = TopazProvider.validate(
            Job(
                app_id=app_id,
                parameters=endpoint_parameters(
                    app_id, source, video_encoder=encoder, video_profile=profile
                ),
            )
        )
        payload = (
            model.to_create_express_request_payload()
            if suffix
            else model.to_create_request_payload()
        )
        assert payload["filters"] == [{"model": "hyp-3"}]
        assert payload["output"]["videoEncoder"] == encoder
        assert payload["output"].get("videoProfile") == profile
        assert payload["output"].get("container") == container


@pytest.mark.req("SP-GEVANNI-223")
@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("app_id", METADATA_EXPRESS_MODELS)
def test_topaz_express_requires_metadata_for_external_sources(app_id):
    """On 2026-12-21 sl-2.7, slf-3 and hyp-3 returned HTTP 400 INVALID_INPUT
    from /video/express when source.frameCount and source.resolution were absent.

    With those present and source.frameRate omitted, slf-3 returned HTTP 400
    SERVER_ERROR saying that the filter's input_frame_rate must be positive.
    The sl-2.7 and hyp-3 model pages also require source.frameRate.
    """
    parameters = {
        "source_external": {"presigned_url": "https://storage.test/source.mp4"},
        "source_container": "mp4",
        "output_width": 640,
        "output_height": 360,
    }
    with pytest.raises(JobValidationError) as caught:
        Session("topaz").validate(Job(app_id=app_id, parameters=parameters))
    issues = caught.value.issues
    assert {issue.location for issue in issues} == {
        ("source_external",),
        ("frame_count",),
        ("frame_rate",),
        ("input_width",),
        ("input_height",),
    }
    assert len({issue.message for issue in issues}) == 1
    assert "Fill in the missing metadata, or use source_path" in issues[0].message

    model = TopazProvider.validate(
        Job(
            app_id=app_id,
            parameters=parameters
            | {"frame_count": 36, "frame_rate": 23.976, "input_width": 640, "input_height": 360},
        )
    )
    source = model.to_create_express_request_payload()["source"]
    assert source["frameCount"] == 36
    assert source["frameRate"] == 23.976
    assert source["resolution"] == {"width": 640, "height": 360}
    assert "external" in source


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("app_id", METADATA_EXPRESS_MODELS)
def test_topaz_express_reports_unreadable_video_metadata_at_source_path(tmp_path, app_id):
    """A local video that cannot be opened for metadata gets a field error with a fix."""
    pytest.importorskip("cv2")
    source = tmp_path / "invalid.mp4"
    source.write_bytes(b"file without video data")
    parameters = {"source_path": str(source), "output_width": 640, "output_height": 360}

    with pytest.raises(JobValidationError) as caught:
        Session("topaz").validate(Job(app_id=app_id, parameters=parameters))
    (issue,) = caught.value.issues
    assert issue.location == ("source_path",)
    assert "readable video" in issue.message
    for field in ("frame_count", "frame_rate", "input_width", "input_height"):
        assert field in issue.message
    assert str(tmp_path) not in issue.message
