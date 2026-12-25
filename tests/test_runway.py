"""Runway jobs through the public core session and provider schema."""

import asyncio
import json
from pathlib import Path

import httpx
import pytest
from runway_openapi_support import documented_models

from gevanni.core import APIError, Job, JobValidationError, Session, credentials_configured
from gevanni.core.providers._runway_models import RunwayModel
from gevanni.core.providers.runway import RunwayProvider
from gevanni.core.registry import provider_type

IMAGE = "text_to_image/gen4_image"
EDIT = "image_to_video/gen4_turbo"
PARAMETERS = {"promptText": "A paper boat", "ratio": "1280:720"}
BASE = "http://runway.test/gateway"
SECRET = "synthetic-runway-key"
URI = "runway://uploaded-image"


@pytest.fixture(autouse=True)
def runway_environment(monkeypatch):
    monkeypatch.setenv("RUNWAYML_API_SECRET", SECRET)
    monkeypatch.setenv("RUNWAYML_BASE_URL", BASE)


def provider_request(request):
    assert request.headers["Authorization"] == f"Bearer {SECRET}"
    assert request.headers["X-Runway-Version"] == "2024-11-06"


def uncredentialed_request(request):
    assert "Authorization" not in request.headers
    assert "X-Runway-Version" not in request.headers


@pytest.mark.req("SP-GEVANNI-216")
@pytest.mark.parametrize(("override", "expected_interval"), [(None, 5), (0, 5), (12, 12)])
def test_runway_acceptance_polling_and_ordered_output(monkeypatch, override, expected_interval):
    """Send one creation and observe Runway's statuses and ordered, unauthenticated outputs."""
    sleeps = []
    states = iter(["PENDING", "THROTTLED", "RUNNING", "SUCCEEDED"])

    async def sleep(delay):
        sleeps.append(delay)

    monkeypatch.setattr("gevanni.core.runner.asyncio.sleep", sleep)

    def respond(request):
        path = request.url.path
        if path == "/gateway/v1/text_to_image":
            provider_request(request)
            assert request.method == "POST"
            assert json.loads(request.content) == PARAMETERS | {"model": "gen4_image"}
            assert "Idempotency-Key" not in request.headers
            return httpx.Response(200, json={"id": "task", "estimatedCost": {"credits": 5}})
        if path == "/gateway/v1/tasks/task":
            provider_request(request)
            status = next(states)
            if status != "SUCCEEDED":
                return httpx.Response(200, json={"status": status})
            return httpx.Response(
                200,
                json={
                    "status": status,
                    "cost": {"credits": 5},
                    "layers": [{"name": "layer"}],
                    "output": [BASE + "/first.glb", "https://cdn.test/second.svg"],
                },
            )
        uncredentialed_request(request)
        return httpx.Response(200, content=Path(path).name.encode())

    async def run():
        async with Session(
            "runway", poll_interval=override, transport=httpx.MockTransport(respond)
        ) as session:
            result = await session.run(Job(app_id=IMAGE, parameters=PARAMETERS))
            content = []
            for artifact in result.artifacts:
                async with artifact.open() as chunks:
                    content.append(b"".join([chunk async for chunk in chunks]))
        assert result.request_id == "task"
        assert result.status == "completed"
        assert result.provider_status == "SUCCEEDED"
        assert result.metadata["estimatedCost"] == {"credits": 5}
        assert result.metadata["cost"] == {"credits": 5}
        assert result.metadata["layers"] == [{"name": "layer"}]
        assert result.reference.can_cancel
        assert [a.mime_type for a in result.artifacts] == ["model/gltf-binary", "image/svg+xml"]
        assert content == [b"first.glb", b"second.svg"]

    asyncio.run(run())
    assert sleeps == [expected_interval] * 4


@pytest.mark.req("SP-GEVANNI-216")
@pytest.mark.parametrize(
    ("status", "code", "expected"),
    [
        ("FAILED", "SAFETY.TEXT", "rejected"),
        ("FAILED", "INPUT_PREPROCESSING.SAFETY.TEXT", "rejected"),
        ("FAILED", "INPUT_PREPROCESSING.INVALID_FILE", "failed"),
        ("CANCELLED", None, "cancelled"),
    ],
)
def test_runway_terminal_status(status, code, expected):
    """Retain the provider's status, failure code, and cost for a terminal task."""

    def respond(request):
        assert request.url.path == "/gateway/v1/tasks/task"
        return httpx.Response(
            200,
            json={
                "status": status,
                "failureCode": code,
                "failure": "provider detail",
                "cost": {"credits": 0},
            },
        )

    async def run():
        async with Session("runway", transport=httpx.MockTransport(respond)) as session:
            return await session.fetch("task")

    result = asyncio.run(run())
    assert (result.status, result.provider_status) == (expected, status)
    assert result.metadata["failureCode"] == code
    assert result.metadata["failure"] == "provider detail"
    assert result.metadata["cost"] == {"credits": 0}


@pytest.mark.req("SP-GEVANNI-217")
@pytest.mark.parametrize("upload_status", [204, 503])
def test_runway_ephemeral_upload(tmp_path, upload_status):
    """Upload a local image once, passing signed form fields but excluding API headers."""
    image = tmp_path / "input.png"
    image.write_bytes(b"example image")
    requests = []

    def respond(request):
        requests.append(request.url.path)
        if request.url.path.endswith("/uploads"):
            provider_request(request)
            assert json.loads(request.content) == {"type": "ephemeral", "filename": "input.png"}
            return httpx.Response(
                200,
                json={
                    "uploadUrl": BASE + "/form",
                    "fields": {"key": "opaque-key"},
                    "runwayUri": URI,
                },
            )
        if request.url.path.endswith("/form"):
            uncredentialed_request(request)
            assert b'name="key"\r\n\r\nopaque-key' in request.content
            assert b'name="file"; filename="input.png"' in request.content
            assert b"example image" in request.content
            return httpx.Response(upload_status)
        if request.method == "POST":
            provider_request(request)
            assert json.loads(request.content) == {
                "model": "gen4_turbo",
                "ratio": "1280:720",
                "promptImage": [{"position": "first", "uri": URI}],
            }
            return httpx.Response(200, json={"id": "task"})
        return httpx.Response(200, json={"status": "FAILED"})

    async def run():
        async with Session("runway", transport=httpx.MockTransport(respond)) as session:
            job = Job(
                app_id=EDIT,
                parameters={
                    "promptImage": [{"position": "first", "uri": image}],
                    "ratio": "1280:720",
                },
            )
            if upload_status == 204:
                result = await session.run(job)
                assert URI not in repr(result)
            else:
                with pytest.raises(APIError) as caught:
                    await session.run(job)
                assert caught.value.retryable

    asyncio.run(run())
    assert requests == ["/gateway/v1/uploads", "/gateway/form"] + (
        ["/gateway/v1/image_to_video", "/gateway/v1/tasks/task"] if upload_status == 204 else []
    )


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-215")
@pytest.mark.req("SP-GEVANNI-217")
@pytest.mark.parametrize(
    ("uri", "hint"),
    [
        ("https:///noserver.jpg", "domain"),
        ("https://192.0.2.1/a.png", "domain"),
        ("https://[2001:db8::1]/a.png", "domain"),
        ("https://bad..test/a.png", "domain"),
        ("data:image/png,AAAA", "base64"),
        ("data:image/gif;base64,R0lGODlh", "image"),
        ("data:audio/mpeg;base64,AAAA", "image"),
        ("https://Assets.test:8443/Image%2B1.png?key=A%2Fb", None),
        ("data:image/png;base64,QQ==", None),
        (URI, None),
    ],
)
def test_runway_reference_uri_submission(uri, hint):
    """Submit valid URIs unchanged and reject invalid image references before HTTP.

    https://docs.dev.runwayml.com/assets/inputs/ sections "Inputs using URLs",
    "Inputs using Data URIs (base64 encoded)", "Type-specific requirements" (Images)
    and "Inputs using ephemeral uploads".
    """
    job = Job(app_id=IMAGE, parameters=PARAMETERS | {"referenceImages": [{"uri": uri}]})
    requests = []

    def respond(request):
        requests.append(request)
        if request.method == "POST":
            return httpx.Response(200, json={"id": "task"})
        return httpx.Response(
            200, json={"status": "SUCCEEDED", "output": ["https://cdn.test/result.png"]}
        )

    async def run():
        async with Session("runway", transport=httpx.MockTransport(respond)) as session:
            try:
                result = await session.run(job)
            except JobValidationError as error:
                return error.issues
            assert result.status == "completed"
            return ()

    issues = asyncio.run(run())
    if hint is None:
        assert not issues
        (creation,) = [request for request in requests if request.method == "POST"]
        assert creation.url.path == "/gateway/v1/text_to_image"
        assert json.loads(creation.content)["referenceImages"] == [{"uri": uri}]
    else:
        assert not requests
        (issue,) = issues
        assert issue.location == ("referenceImages", 0, "uri")
        assert "referenceImages[0].uri" in issue.message
        assert hint in issue.message


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-187")
@pytest.mark.parametrize("unreadable", [False, True], ids=["missing", "unreadable"])
@pytest.mark.parametrize(
    ("app_id", "location", "label"),
    [
        (EDIT, ("promptImage",), "promptImage"),
        (EDIT, ("promptImage", 0, "uri"), "promptImage[0].uri"),
        (IMAGE, ("referenceImages", 0, "uri"), "referenceImages[0].uri"),
    ],
)
def test_runway_local_input_error(
    tmp_path, remove_read_permission, app_id, location, label, unreadable
):
    """Identify just the missing or unreadable file and explain how to fix its job field."""
    source = tmp_path / "input.png"
    if unreadable:
        source.touch()
        remove_read_permission(source)
    if len(location) == 1:
        value = source.name
    elif app_id == EDIT:
        value = [{"position": "first", "uri": source.name}]
    else:
        value = [{"uri": source}]
    job = Job.from_mapping(
        {"app_id": app_id, "parameters": PARAMETERS | {location[0]: value}}, base_dir=tmp_path
    )
    with pytest.raises(JobValidationError) as caught:
        Session("runway").validate(job)
    (issue,) = caught.value.issues
    assert issue.location == location
    assert label in issue.message
    if unreadable:
        assert "read permission" in issue.message and "readable file" in issue.message
    else:
        assert "existing" in issue.message and "path" in issue.message


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-215")
def test_runway_visual_prompt_length_error():
    """Name the prompt field and its UTF-16 limit when a character uses two code units."""
    job = Job(app_id=IMAGE, parameters=PARAMETERS | {"promptText": "🚤" * 501})
    with pytest.raises(JobValidationError) as caught:
        Session("runway").validate(job)
    (issue,) = caught.value.issues
    assert issue.location == ("promptText",)
    assert "promptText" in issue.message and "1000 UTF-16" in issue.message


@pytest.mark.req("SP-GEVANNI-217")
@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("filename", "mime"), [("input.mp3", "audio/mpeg"), ("input.mp4", "video/mp4")]
)
@pytest.mark.parametrize(("app_id", "field"), [(EDIT, "promptImage"), (IMAGE, "referenceImages")])
def test_runway_image_fields_reject_local_audio_and_video(tmp_path, filename, mime, app_id, field):
    """Reject a local file of the wrong media kind before an upload or generation."""
    source = tmp_path / filename
    source.write_bytes(b"wrong media kind")
    picture = {"uri": source}
    if app_id == EDIT:
        picture["position"] = "first"
    job = Job(app_id=app_id, parameters=PARAMETERS | {field: [picture]})

    def respond(request):
        pytest.fail(f"Validation should stop before sending {request.method} {request.url.path}")

    async def run():
        async with Session("runway", transport=httpx.MockTransport(respond)) as session:
            with pytest.raises(JobValidationError) as caught:
                await session.run(job)
        return caught.value.issues

    (issue,) = asyncio.run(run())
    assert issue.location == (field, 0, "uri")
    assert f"{field}[0].uri" in issue.message
    assert mime in issue.message
    assert "image" in issue.message and "HTTPS" in issue.message


@pytest.mark.req("SP-GEVANNI-217")
def test_runway_rejects_mime_at_nested_location(tmp_path):
    """Identify the invalid media field before starting an upload."""
    gif = tmp_path / "input.gif"
    gif.touch()
    with pytest.raises(JobValidationError) as caught:
        Session("runway").validate(
            Job(
                app_id=EDIT,
                parameters={
                    "promptImage": [{"position": "first", "uri": gif}],
                    "ratio": "1280:720",
                },
            )
        )
    (issue,) = caught.value.issues
    assert issue.location == ("promptImage", 0, "uri")
    assert "image/gif" in issue.message
    assert "promptImage[0].uri" in issue.message
    assert "HTTPS" in issue.message


@pytest.mark.req("SP-GEVANNI-217")
def test_runway_local_videos_use_the_formats_in_the_input_guide(tmp_path):
    """Accept Matroska and Flash Video files, and still reject a format the guide omits.

    https://docs.dev.runwayml.com/assets/inputs/ section "Videos", read on 2026-12-25.
    """
    session = Session("runway")

    def job(filename):
        source = tmp_path / filename
        source.touch()
        parameters = {"videoUri": source, "targetFramerate": "24"}
        return Job(app_id="video_upscale/enhance_frame_rate", parameters=parameters)

    for filename in ("input.mkv", "input.flv"):
        assert session.validate(job(filename)).status == "valid"
    with pytest.raises(JobValidationError) as caught:
        session.validate(job("input.wmv"))
    (issue,) = caught.value.issues
    assert issue.location == ("videoUri",)
    assert "videoUri" in issue.message and "video/x-ms-wmv" in issue.message
    assert "Supply a supported video file" in issue.message


@pytest.mark.req("SP-GEVANNI-217")
def test_runway_audio_and_video_inputs_validate_their_own_media(tmp_path):
    """Distinguish the supported audio and video containers for each declared URI."""
    from gevanni.core.providers._runway_models import AudioURI, VideoURI

    class AudioAndVideo(RunwayModel):
        endpoint = "recipes/sample"
        model_name = None
        audio: AudioURI
        video: VideoURI

    class ExampleProvider(RunwayProvider):
        models = {AudioAndVideo.app_id: AudioAndVideo}

    audio = tmp_path / "audio.m4a"
    video = tmp_path / "video.mp4"
    audio.touch()
    video.touch()
    session = Session(ExampleProvider)
    valid = Job(app_id=AudioAndVideo.app_id, parameters={"audio": audio, "video": video})
    assert session.validate(valid).status == "valid"
    for name, file, mime in [("audio", video, "video/mp4"), ("video", audio, "audio/mp4")]:
        with pytest.raises(JobValidationError) as caught:
            session.validate(Job(app_id=valid.app_id, parameters=valid.parameters | {name: file}))
        (issue,) = caught.value.issues
        assert issue.location == (name,)
        assert mime in issue.message


@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.req("SP-GEVANNI-216")
def test_runway_settings_and_creation_error(monkeypatch):
    """Resolve settings independently and surface a transient creation failure without resending."""
    from gevanni.core import RunwayConfig

    monkeypatch.setenv("RUNWAYML_BASE_URL", "runway.test/prefix/")
    assert RunwayConfig().resolved().base_url == "https://runway.test/prefix/"
    assert credentials_configured("runway")
    monkeypatch.setenv("RUNWAYML_BASE_URL", "ftp://invalid")
    assert not credentials_configured("runway")
    calls = []

    def respond(request):
        calls.append(request)
        assert str(request.url) == BASE + "/v1/text_to_image"
        provider_request(request)
        return httpx.Response(
            503,
            headers={"X-Request-ID": "failure-id", "Retry-After": "0"},
            json={"error": "Try later", "reasonCode": "TEMPORARY"},
        )

    async def run():
        async with Session(
            "runway", config=RunwayConfig(base_url=BASE), transport=httpx.MockTransport(respond)
        ) as session:
            with pytest.raises(APIError) as caught:
                await session.run(Job(app_id=IMAGE, parameters=PARAMETERS))
        assert caught.value.retryable
        assert caught.value.code == "TEMPORARY"
        assert caught.value.message == "Try later"
        assert caught.value.request_id == "failure-id"

    asyncio.run(run())
    assert len(calls) == 1


def schema_contract(schema, defs):
    if "$ref" in schema:
        reference = defs[schema["$ref"].rsplit("/", 1)[-1]]
        schema = {**reference, **{key: value for key, value in schema.items() if key != "$ref"}}
    keys = {
        "type",
        "minimum",
        "exclusiveMinimum",
        "maximum",
        "minLength",
        "maxLength",
        "minItems",
        "maxItems",
        "pattern",
        "required",
        "enum",
        "const",
        "default",
        "additionalProperties",
        "format",
        "discriminator",
    }
    result = {key: value for key, value in schema.items() if key in keys}
    if result.get("additionalProperties") is True:
        del result["additionalProperties"]
    if "required" in result:
        result["required"] = sorted(result["required"])
    if "discriminator" in result:
        result["discriminator"] = {"propertyName": result["discriminator"]["propertyName"]}
    for key in ("anyOf", "oneOf"):
        if key in schema:
            branches = [
                schema_contract(child, defs)
                for child in schema[key]
                if child.get("format") != "path"
                and child.get("properties", {}).keys() != {"digest", "filename", "mime_type"}
            ]
            if key == "anyOf":
                branches = [
                    variant for child in branches for variant in child.get("anyOf", [child])
                ]
            result[key] = sorted(branches, key=lambda branch: json.dumps(branch, sort_keys=True))
    if "items" in schema:
        result["items"] = schema_contract(schema["items"], defs)
    if "properties" in schema:
        result["properties"] = {
            key: schema_contract(field, defs) for key, field in schema["properties"].items()
        }
    for key in ("if", "then"):
        if key in schema:
            result[key] = schema_contract(schema[key], defs)
    return result


def project_unspecified_video_items(actual, expected):
    """The public request shape leaves some video array items open.

    Keep explicit array constraints in the comparison. The CLI needs the
    documented item shape in order to find local inputs under those arrays.
    """
    for field, documented in expected["properties"].items():
        if documented.get("items") == {}:
            assert actual["properties"][field]["items"]["type"] == "object"
            actual["properties"][field]["items"] = {}
        if any(branch.get("items") == {} for branch in documented.get("anyOf", ())):
            branches = actual["properties"][field]["anyOf"]
            (array,) = (branch for branch in branches if branch.get("type") == "array")
            assert array["items"]["type"] == "object"
            array["items"] = {}


@pytest.mark.req("SP-GEVANNI-215")
def test_runway_representative_schemas_match_public_openapi():
    """Compare fields, types, ranges, enums, defaults, and required fields with Runway."""
    for name, expected in documented_models().items():
        actual = provider_type("runway").model_for(name).parameter_schema()
        contract = schema_contract(actual, actual.get("$defs", {}))
        if name.startswith(("image_to_video/", "text_to_video/", "video_to_video/")):
            project_unspecified_video_items(contract, expected)
        assert contract == schema_contract(expected, {}), name


@pytest.mark.req("SP-GEVANNI-215")
def test_runway_recipe_declaration_uses_its_endpoint_without_sending_a_model(monkeypatch):
    """A recipe is registered by path and sends only its request fields."""

    class ExampleRecipe(RunwayModel):
        endpoint = "recipes/example"
        model_name = None
        promptText: str

    class ExampleProvider(RunwayProvider):
        models = {ExampleRecipe.app_id: ExampleRecipe}

    async def sleep(delay):
        pass

    monkeypatch.setattr("gevanni.core.runner.asyncio.sleep", sleep)
    assert set(ExampleProvider.models) == {"recipes/example"}

    def respond(request):
        if request.method == "POST":
            assert request.url.path == "/gateway/v1/recipes/example"
            assert json.loads(request.content) == {"promptText": "A paper boat"}
            return httpx.Response(200, json={"id": "recipe-task"})
        assert request.url.path == "/gateway/v1/tasks/recipe-task"
        return httpx.Response(
            200, json={"status": "SUCCEEDED", "output": ["https://cdn.test/recipe.png"]}
        )

    async def run():
        async with Session(ExampleProvider, transport=httpx.MockTransport(respond)) as session:
            return await session.run(
                Job(app_id="recipes/example", parameters={"promptText": "A paper boat"})
            )

    result = asyncio.run(run())
    assert (result.request_id, result.status) == ("recipe-task", "completed")


MUSIC = "text_to_music/eleven_music_v2_5"
ACE = "text_to_music/ace_music_v1"
AUDIO_URL = "https://cdn.test/reference.wav"
FISH = "text_to_speech/fish_s2_1_pro"
GEMINI_TTS = "text_to_speech/gemini_3.8_flash_tts"
GEMINI_LITE_TTS = "text_to_speech/gemini_3.8_flash_lite_tts"
SFX = "sound_effect/seed_audio"
COMPOSITION = {"chunks": [{"text": "", "durationMs": 3000, "positiveStyles": ["piano"]}]}


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    "parameters",
    [{}, {"promptText": "Piano", "compositionPlan": COMPOSITION}],
    ids=["missing-mode", "both-modes"],
)
def test_runway_music_requires_one_input_mode(parameters):
    """Identify both input modes when a job supplies neither or both."""
    with pytest.raises(JobValidationError) as caught:
        Session("runway").validate(Job(app_id=MUSIC, parameters=parameters))
    issues = caught.value.issues
    assert len(issues) == 2
    assert {issue.location for issue in issues} == {("promptText",), ("compositionPlan",)}


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    "fields",
    [
        {"duration": 3},
        {"instrumental": False},
        {"duration": 3, "instrumental": False},
        {"promptText": "Piano", "duration": 3, "instrumental": False},
    ],
    ids=["duration", "instrumental", "both-overrides", "prompt-and-overrides"],
)
def test_runway_music_identifies_all_plan_conflicts_and_two_valid_repairs(fields):
    """Report every conflicting field and guide users to either valid input mode."""
    session = Session("runway")
    invalid = {"compositionPlan": COMPOSITION, **fields}
    with pytest.raises(JobValidationError) as caught:
        session.validate(Job(app_id=MUSIC, parameters=invalid))

    issues = caught.value.issues
    assert len(issues) == len(invalid)
    assert {issue.location for issue in issues} == {(field,) for field in invalid}
    (message,) = {issue.message for issue in issues}
    names = " and ".join(fields)
    assert f"compositionPlan cannot be combined with {names}" in message
    assert f"To use compositionPlan, leave {names} empty" in message
    assert "leave compositionPlan empty and provide promptText" in message

    keep_plan = {field: value for field, value in invalid.items() if field not in fields}
    keep_fields = {"promptText": "Piano", **fields}
    assert session.validate(Job(app_id=MUSIC, parameters=keep_plan)).status == "valid"
    assert session.validate(Job(app_id=MUSIC, parameters=keep_fields)).status == "valid"


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("chunks", "location", "fix"),
    [
        (
            COMPOSITION["chunks"] * 5
            + [{"text": "", "durationMs": 120000, "positiveStyles": []}] * 5,
            ("compositionPlan", "chunks"),
            "600000",
        ),
        (
            [{"text": "\n".join(["line"] * 31), "durationMs": 3000, "positiveStyles": []}],
            ("compositionPlan", "chunks", 0, "text"),
            "30 lines",
        ),
        (
            [{"text": "x" * 201, "durationMs": 3000, "positiveStyles": []}],
            ("compositionPlan", "chunks", 0, "text"),
            "200 characters",
        ),
    ],
    ids=["total-duration", "line-count", "line-length"],
)
def test_runway_music_validates_composition_duration_and_lyric_lines(chunks, location, fix):
    """Reject an excessive total length or lyrics that exceed the per-chunk line limits."""
    with pytest.raises(JobValidationError) as caught:
        Session("runway").validate(
            Job(app_id=MUSIC, parameters={"compositionPlan": {"chunks": chunks}})
        )
    (issue,) = caught.value.issues
    assert issue.location == location
    assert fix in issue.message


@pytest.mark.req("SP-GEVANNI-165")
def test_runway_ace_music_accepts_lyrics_only_when_the_track_can_have_vocals():
    """Identify lyrics and the instrumental flag when they conflict."""
    session = Session("runway")
    parameters = {"promptText": "Piano", "lyrics": "A quiet night"}
    with pytest.raises(JobValidationError) as caught:
        session.validate(Job(app_id=ACE, parameters={**parameters, "instrumental": True}))
    assert {issue.location for issue in caught.value.issues} == {("lyrics",), ("instrumental",)}
    assert all(
        "lyrics" in issue.message and "instrumental" in issue.message
        for issue in caught.value.issues
    )
    assert session.validate(Job(app_id=ACE, parameters={**parameters, "instrumental": False}))


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    "prompt",
    [
        "Use @Audio1",
        "Start with @Audio2 and end with @Audio1",
        "Blend @Audio1, @Audio2 and @Audio3",
    ],
    ids=["missing-reference", "wrong-order", "nonexistent-reference"],
)
def test_runway_seed_sound_prompt_names_its_ordered_reference_audio(prompt):
    """Require the prompt tags to identify the supplied audio references in order."""
    session = Session("runway")
    fields = {"referenceAudios": [AUDIO_URL, AUDIO_URL]}
    with pytest.raises(JobValidationError) as caught:
        session.validate(Job(app_id=SFX, parameters={**fields, "promptText": prompt}))
    assert {issue.location for issue in caught.value.issues} == {
        ("promptText",),
        ("referenceAudios",),
    }
    assert all(
        "@Audio1" in issue.message and "@Audio2" in issue.message for issue in caught.value.issues
    )
    assert session.validate(
        Job(app_id=SFX, parameters={**fields, "promptText": "Blend @Audio1 and @Audio2."})
    )


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("app_id", "voice_ids", "turns", "locations"),
    [
        (
            GEMINI_TTS,
            ["Kore"],
            [{"text": "Hello", "speaker": 1}],
            {("voiceIds",), ("turns", 0, "speaker")},
        ),
        (
            GEMINI_TTS,
            ["Kore"],
            [{"text": "Hello"}, {"text": "Goodbye"}],
            {("turns",), ("voiceIds",)},
        ),
        (
            GEMINI_LITE_TTS,
            ["Kore", "Puck"],
            [{"text": "Hello"}, {"text": "Goodbye", "speaker": 0}],
            {("turns", 0, "speaker"), ("turns", 1, "speaker")},
        ),
    ],
    ids=["missing-voice", "single-voice-multiple-turns", "dialogue-repeats-speaker"],
)
def test_runway_gemini_speech_uses_configured_voices_and_alternates_dialogue(
    app_id, voice_ids, turns, locations
):
    """Reject turns for a missing voice and repeated speakers in a dialogue."""
    session = Session("runway")
    with pytest.raises(JobValidationError) as caught:
        session.validate(Job(app_id=app_id, parameters={"voiceIds": voice_ids, "turns": turns}))
    assert {issue.location for issue in caught.value.issues} == locations
    assert all("Use" in issue.message or "Set" in issue.message for issue in caught.value.issues)
    assert session.validate(
        Job(
            app_id=app_id,
            parameters={
                "voiceIds": ["Kore", "Puck"],
                "turns": [{"text": "Hello"}, {"text": "Goodbye", "speaker": 1}],
            },
        )
    )


@pytest.mark.req("SP-GEVANNI-165")
def test_runway_eleven_multilingual_speech_caps_the_prompt_in_utf16_units():
    """Count astral characters as two UTF-16 code units in multilingual speech."""
    session = Session("runway")
    app_id = "text_to_speech/eleven_multilingual_v2"
    voice = {"type": "runway-preset", "presetId": "Maya"}
    assert session.validate(
        Job(app_id=app_id, parameters={"promptText": "🎵" * 500, "voice": voice})
    )
    with pytest.raises(JobValidationError) as caught:
        session.validate(Job(app_id=app_id, parameters={"promptText": "🎵" * 501, "voice": voice}))
    (issue,) = caught.value.issues
    assert issue.location == ("promptText",)
    assert "1000 UTF-16" in issue.message


@pytest.mark.req("SP-GEVANNI-217")
def test_runway_speech_conversion_checks_the_file_against_its_declared_media_type(tmp_path):
    """Use the selected media type to reject the other type of local file at media.uri."""
    video = tmp_path / "source.mp4"
    video.touch()
    session = Session("runway")
    app_id = "speech_to_speech/eleven_multilingual_sts_v2"
    voice = {"type": "runway-preset", "presetId": "Maya"}
    assert session.validate(
        Job(
            app_id=app_id,
            parameters={
                "media": {"type": "video", "uri": video},
                "voice": voice,
            },
        )
    )
    with pytest.raises(JobValidationError) as caught:
        session.validate(
            Job(
                app_id=app_id,
                parameters={
                    "media": {"type": "audio", "uri": video},
                    "voice": voice,
                },
            )
        )
    (issue,) = caught.value.issues
    assert issue.location == ("media", "uri")
    assert "video/mp4" in issue.message and "audio" in issue.message


@pytest.mark.req("SP-GEVANNI-215")
@pytest.mark.req("SP-GEVANNI-216")
def test_runway_audio_generation_routes_and_downloads_the_ordered_audio(monkeypatch):
    """Send the selected audio model using its Runway names and download the resulting audio."""

    async def sleep(delay):
        pass

    monkeypatch.setattr("gevanni.core.runner.asyncio.sleep", sleep)

    def respond(request):
        if request.method == "POST":
            provider_request(request)
            assert request.url.path == "/gateway/v1/text_to_speech"
            assert json.loads(request.content) == {
                "model": "fish_s2_1_pro",
                "promptText": "Good morning",
                "format": "wav",
            }
            return httpx.Response(200, json={"id": "audio-task"})
        if request.url.host == "runway.test":
            assert request.url.path == "/gateway/v1/tasks/audio-task"
            return httpx.Response(
                200,
                json={
                    "status": "SUCCEEDED",
                    "output": ["https://cdn.test/first.wav", "https://cdn.test/second.wav"],
                },
            )
        uncredentialed_request(request)
        return httpx.Response(200, content=request.url.path.encode())

    async def run():
        async with Session("runway", transport=httpx.MockTransport(respond)) as session:
            result = await session.run(
                Job(
                    app_id=FISH,
                    parameters={
                        "promptText": "Good morning",
                        "format": "wav",
                    },
                )
            )
            assert result.status == "completed"
            content = []
            for artifact in result.artifacts:
                async with artifact.open() as chunks:
                    content.append(b"".join([chunk async for chunk in chunks]))
            assert content == [b"/first.wav", b"/second.wav"]

    asyncio.run(run())
