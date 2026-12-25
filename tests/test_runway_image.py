"""Runway image, mesh and recipe jobs through the core session."""

import asyncio
import json

import httpx
import pytest

from gevanni.core import Job, JobValidationError, RunwayConfig, Session

URI = "https://cdn.test/reference.png"
REFERENCES = [{"uri": URI}]
MASK = "https://cdn.test/mask.png"
PROMPT = {"promptText": "A folded paper boat"}
SHOTS = [{"prompt": "A wide shot", "duration": seconds} for seconds in (3, 3, 4)]


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("model", "parameters", "locations", "correction"),
    [
        (
            "grok_imagine_image_2",
            {"ratio": "1024:1024", "edit": True},
            ("edit", "referenceImages"),
            "referenceImages",
        ),
        (
            "bria_fibo_edit_1_5",
            {"ratio": "1024:1024", "referenceImages": REFERENCES},
            ("ratio", "referenceImages"),
            "two",
        ),
        (
            "ideogram_4_5",
            {"quality": "very_low"},
            ("quality", "referenceImages"),
            "referenceImages",
        ),
        (
            "ideogram_4_5",
            {"quality": "very_low", "preciseEdit": True, "referenceImages": REFERENCES},
            ("quality", "preciseEdit"),
            "quality",
        ),
        (
            "ideogram_4_5",
            {"ratio": "1280:720", "referenceImages": REFERENCES},
            ("ratio", "referenceImages"),
            "1024:576",
        ),
        ("ideogram_4_5", {"ratio": "1024:576"}, ("ratio", "referenceImages"), "1280:720"),
        (
            "ideogram_4_5",
            {"preciseEdit": True},
            ("preciseEdit", "referenceImages"),
            "referenceImages",
        ),
        ("ideogram_4_5", {"maskUri": MASK}, ("maskUri", "referenceImages"), "referenceImages"),
        (
            "ideogram_4_5",
            {"maskUri": MASK, "referenceImages": REFERENCES * 5},
            ("maskUri", "referenceImages"),
            "four",
        ),
        (
            "ideogram_4_5",
            {"maskUri": MASK, "ratio": "1280:720", "referenceImages": REFERENCES},
            ("ratio", "maskUri"),
            "empty",
        ),
        (
            "ideogram_4_5",
            {"contextWindow": "auto", "preciseEdit": True, "referenceImages": REFERENCES},
            ("contextWindow", "maskUri"),
            "maskUri",
        ),
        (
            "ideogram_4_6",
            {"contextWindow": "1,4,1,3", "preciseEdit": True, "referenceImages": REFERENCES},
            ("contextWindow",),
            "top,left,bottom,right",
        ),
        (
            "ideogram_4_6",
            {"magicPrompt": "off", "referenceImages": REFERENCES},
            ("magicPrompt", "referenceImages"),
            "auto",
        ),
        (
            "ideogram_4_6",
            {"maskUri": MASK, "background": "transparent", "referenceImages": REFERENCES},
            ("background", "maskUri"),
            "empty",
        ),
        ("ideogram_4_6", {"quality": "very_low", "ratio": "4096:4096"}, ("quality", "ratio"), "2K"),
        (
            "gpt_image_2_6_sunburst",
            {"outputFormat": "gif", "ratio": "1920:1920"},
            ("outputFormat", "ratio"),
            "auto",
        ),
        (
            "gpt_image_2_6_flare",
            {"outputFormat": "svg", "ratio": "auto", "referenceImages": REFERENCES},
            ("outputFormat", "referenceImages"),
            "empty",
        ),
        (
            "gpt_image_2_6_flare",
            {"outputFormat": "jpeg", "ratio": "auto", "background": "transparent"},
            ("outputFormat", "background"),
            "opaque",
        ),
        (
            "gpt_image_2_6_flare",
            {"ratio": "auto", "frameCount": 2, "frameDurationMs": 20},
            ("frameCount", "frameDurationMs", "outputFormat"),
            "gif",
        ),
        (
            "seedream5.5",
            {"ratio": "auto_1k", "outputFormat": "jpeg", "background": "transparent"},
            ("outputFormat", "background"),
            "png",
        ),
        ("nano_banana_3", {}, ("ratio", "maskUri"), "ratio"),
        (
            "nano_banana_3",
            {"maskUri": MASK, "referenceImages": REFERENCES * 2},
            ("maskUri", "referenceImages"),
            "one",
        ),
        (
            "nano_banana_3",
            {"outputFormat": "svg", "maskUri": MASK, "referenceImages": REFERENCES},
            ("outputFormat", "maskUri"),
            "empty",
        ),
        (
            "nano_banana_3",
            {"outputFormat": "svg", "ratio": "4096:4096"},
            ("outputFormat", "ratio"),
            "1K or 2K",
        ),
        (
            "nano_banana_3",
            {"outputFormat": "svg", "ratio": "1024:1024", "outputCount": 2},
            ("outputFormat", "outputCount"),
            "1",
        ),
    ],
)
def test_runway_image_rules_report_the_fields_and_a_correction(
    model, parameters, locations, correction
):
    """Report each conflicting or missing JSON field and how to make the image request valid."""
    session = Session("runway")
    with pytest.raises(JobValidationError) as caught:
        session.validate(Job(app_id=f"text_to_image/{model}", parameters=PROMPT | parameters))

    assert {issue.location for issue in caught.value.issues} == {(field,) for field in locations}
    (message,) = {issue.message for issue in caught.value.issues}
    assert not message.startswith("Value error, ")
    assert all(field in message for field in locations)
    assert correction in message


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("model", "parameters", "locations", "correction"),
    [
        (
            "text_to_mesh/hunyuan_3d_3_1_pro",
            PROMPT | {"generateType": "Geometry", "enablePbr": True},
            {("generateType",), ("enablePbr",)},
            "Normal",
        ),
        (
            "image_to_mesh/hunyuan_3d_3_1_pro",
            {"referenceImages": [{"uri": URI, "type": "left"}]},
            {("referenceImages",)},
            "front",
        ),
        (
            "image_to_mesh/hunyuan_3d_3_1_pro",
            {"referenceImages": REFERENCES * 2},
            {("referenceImages", 0, "type"), ("referenceImages", 1, "type")},
            "only once",
        ),
        (
            "image_to_mesh/tripo3d_h3_1",
            {"referenceImages": REFERENCES * 2},
            {("referenceImages", 0, "type"), ("referenceImages", 1, "type")},
            "front",
        ),
        (
            "image_to_mesh/tripo3d_h3_1",
            {"referenceImages": [{"uri": URI, "type": side} for side in ("front", "back")]},
            {("referenceImages", 0, "type"), ("referenceImages", 1, "type")},
            "left",
        ),
        (
            "image_to_mesh/tripo3d_h3_5",
            {"referenceImages": [{"uri": URI, "type": side} for side in ("front", "back")]},
            {("referenceImages", 0, "type"), ("referenceImages", 1, "type")},
            "left",
        ),
        (
            "image_to_mesh/seed3d_3_0",
            {"referenceImages": REFERENCES * 2},
            {("referenceImages", 0, "type"), ("referenceImages", 1, "type")},
            "only once",
        ),
        (
            "image_to_mesh/seed3d_3_0",
            {"referenceImages": [{"uri": URI, "type": "top"}]},
            {("referenceImages",)},
            "front",
        ),
        (
            "image_to_mesh/seed3d_3_0",
            {"referenceImages": REFERENCES, "texture": False, "textureResolution": "8k"},
            {("texture",), ("textureResolution",)},
            "true",
        ),
    ],
)
def test_runway_mesh_rules_report_view_positions_and_option_conflicts(
    model, parameters, locations, correction
):
    """Identify invalid mesh options and the indices of incompatible image views."""
    with pytest.raises(JobValidationError) as caught:
        Session("runway").validate(Job(app_id=model, parameters=parameters))

    assert {issue.location for issue in caught.value.issues} == locations
    (message,) = {issue.message for issue in caught.value.issues}
    assert not message.startswith("Value error, ")
    assert correction in message


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-215")
@pytest.mark.parametrize(
    ("model", "inputs", "standard", "detailed"),
    [
        ("text_to_mesh/tripo3d_h3_1", PROMPT, 1500000, 2000000),
        ("image_to_mesh/tripo3d_h3_1", {"referenceImages": REFERENCES}, 1500000, 2000000),
        ("text_to_mesh/tripo3d_h3_5", PROMPT, 2000000, 5000000),
        ("image_to_mesh/tripo3d_h3_5", {"referenceImages": REFERENCES}, 2000000, 5000000),
    ],
)
def test_runway_tripo_face_limit_depends_on_the_geometry_quality(model, inputs, standard, detailed):
    """Standard geometry, also the default, allows fewer faces than detailed geometry.

    https://docs.dev.runwayml.com/openapi.json, description of faceLimit, read on 2026-12-25.
    """
    session = Session("runway")

    def job(faces, **quality):
        return Job(app_id=model, parameters=inputs | {"faceLimit": faces} | quality)

    for valid in (
        job(standard),
        job(standard, geometryQuality="standard"),
        job(detailed, geometryQuality="detailed"),
    ):
        assert session.validate(valid).status == "valid"
    for invalid in (job(standard + 1), job(standard + 1, geometryQuality="standard")):
        with pytest.raises(JobValidationError) as caught:
            session.validate(invalid)
        locations = [issue.location for issue in caught.value.issues]
        assert locations == [("faceLimit",), ("geometryQuality",)]
        (message,) = {issue.message for issue in caught.value.issues}
        assert f"Lower faceLimit to {standard} or less" in message
        assert "set geometryQuality to detailed" in message


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-215")
def test_runway_muse_image_reference_tags_are_unique():
    """Muse Image 2 allows omitted and distinct tags, but one tag cannot name two images.

    https://docs.dev.runwayml.com/assets/inputs/ section "Muse Image 2 inputs",
    read on 2026-12-25.
    """
    session = Session("runway")

    def job(*tags):
        images = [{"uri": URI} | ({"tag": tag} if tag else {}) for tag in tags]
        parameters = PROMPT | {"ratio": "auto", "referenceImages": images}
        return Job(app_id="text_to_image/muse_image_2", parameters=parameters)

    assert session.validate(job("hero", None, "boat", None)).status == "valid"
    with pytest.raises(JobValidationError) as caught:
        session.validate(job("hero", None, "boat", "hero"))
    locations = [issue.location for issue in caught.value.issues]
    assert locations == [("referenceImages", 0, "tag"), ("referenceImages", 3, "tag")]
    (message,) = {issue.message for issue in caught.value.issues}
    assert '"hero"' in message and "only once" in message
    assert "Change referenceImages[3].tag" in message


@pytest.mark.req("SP-GEVANNI-165")
def test_runway_multi_shot_durations_match_the_total():
    """Apply the 10-second default when omitted and identify each duration when the sum differs."""
    session = Session("runway")
    parameters = {"mode": "custom", "version": "2026-06", "shots": SHOTS}
    model = "recipes/multi_shot_video"
    assert session.validate(Job(app_id=model, parameters=parameters)).status == "valid"
    with pytest.raises(JobValidationError) as caught:
        session.validate(Job(app_id=model, parameters=parameters | {"duration": 5}))

    assert {issue.location for issue in caught.value.issues} == {
        ("duration",),
        *(("shots", index, "duration") for index in range(3)),
    }
    (message,) = {issue.message for issue in caught.value.issues}
    assert "sum" in message and "5 seconds" in message
    assert "shots[0].duration" in message and "shots[2].duration" in message


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-217")
@pytest.mark.parametrize(
    ("mode", "mode_fields"), [("auto", {"prompt": "A boat"}), ("custom", {"shots": SHOTS})]
)
def test_runway_multi_shot_rejects_a_local_audio_first_frame(tmp_path, mode, mode_fields):
    """Report the JSON image field for an MP3 before the recipe is sent."""
    frame = tmp_path / "frame.mp3"
    frame.touch()
    parameters = {"version": "2026-06", "mode": mode, "firstFrame": {"uri": frame}}
    job = Job(app_id="recipes/multi_shot_video", parameters=parameters | mode_fields)

    with pytest.raises(JobValidationError) as caught:
        Session("runway").validate(job)

    (issue,) = caught.value.issues
    assert issue.location == ("firstFrame", "uri")
    assert "firstFrame.uri" in issue.message
    assert "audio/mpeg" in issue.message and "image" in issue.message


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-217")
def test_runway_seedream_layers_identifies_an_unsupported_local_image(tmp_path):
    """Accept PNG inputs and show where to replace a WebP before requesting an upload."""
    png = tmp_path / "layers.png"
    webp = tmp_path / "layers.webp"
    png.touch()
    webp.touch()
    session = Session("runway")
    model = "text_to_image/seedream5.5_layers"
    valid = Job(app_id=model, parameters={"referenceImages": [{"uri": png}]})
    assert session.validate(valid).status == "valid"

    invalid = Job(app_id=model, parameters={"referenceImages": [{"uri": webp}]})
    with pytest.raises(JobValidationError) as caught:
        session.validate(invalid)
    (issue,) = caught.value.issues
    assert issue.location == ("referenceImages", 0, "uri")
    assert "referenceImages[0].uri" in issue.message
    assert "PNG or JPEG" in issue.message


@pytest.mark.req("SP-GEVANNI-215")
def test_runway_number_enum_rejects_a_boolean():
    """Treat output counts as numbers even though true compares equal to 1 in Python."""
    session = Session("runway")
    job = Job(
        app_id="text_to_image/gemini_image3.1_flash",
        parameters=PROMPT | {"ratio": "1024:1024", "outputCount": True},
    )
    with pytest.raises(JobValidationError) as caught:
        session.validate(job)
    (issue,) = caught.value.issues
    assert issue.location == ("outputCount",)
    assert "number" in issue.message


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("model", ["tripo3d_h3_1", "tripo3d_h3_5"])
def test_runway_mesh_prompt_must_contain_text(model):
    """Reject whitespace-only mesh descriptions as described by the Runway input guide."""
    job = Job(app_id=f"text_to_mesh/{model}", parameters={"promptText": " \t "})
    with pytest.raises(JobValidationError) as caught:
        Session("runway").validate(job)
    (issue,) = caught.value.issues
    assert issue.location == ("promptText",)
    assert "nonblank" in issue.message


@pytest.mark.req("SP-GEVANNI-215")
@pytest.mark.parametrize("mode", ["auto", "custom"])
def test_runway_multi_shot_sends_the_selected_recipe_body(monkeypatch, mode):
    """Send either recipe branch's original JSON fields to the same path without adding a model."""
    parameters = {"mode": mode, "version": "2026-06", "firstFrame": {"uri": URI}}
    parameters |= {"prompt": "Follow a paper boat."} if mode == "auto" else {"shots": SHOTS}
    _assert_runway_job(monkeypatch, "recipes/multi_shot_video", parameters, "video.mp4")


@pytest.mark.req("SP-GEVANNI-51")
@pytest.mark.parametrize(
    ("model", "parameters", "filename"),
    [
        ("text_to_mesh/tripo3d_h3_1", PROMPT, "mesh.glb"),
        ("image_to_vector/ideogram_vector", {"imageUri": URI}, "outline.svg"),
    ],
)
def test_runway_mesh_and_vector_artifacts_keep_the_filename_extension(
    monkeypatch, model, parameters, filename
):
    """Preserve the output URL suffix when the download server reports a generic MIME type."""
    result = _assert_runway_job(monkeypatch, model, parameters, filename)
    (artifact,) = result.artifacts
    assert artifact.extension_hint == "." + filename.rsplit(".", 1)[1]


def _assert_runway_job(monkeypatch, model, parameters, filename):
    async def sleep(delay):
        pass

    monkeypatch.setattr("gevanni.core.runner.asyncio.sleep", sleep)
    endpoint = model if model.startswith("recipes/") else model.rsplit("/", 1)[0]
    expected = parameters if endpoint == model else parameters | {"model": model.rsplit("/", 1)[1]}
    creation = []

    def respond(request):
        if request.method == "POST":
            assert request.url.path == f"/v1/{endpoint}"
            assert json.loads(request.content) == expected
            creation.append(request.url.path)
            return httpx.Response(200, json={"id": "task"})
        if request.url.path == "/v1/tasks/task":
            return httpx.Response(
                200, json={"status": "SUCCEEDED", "output": [f"https://cdn.test/{filename}"]}
            )
        assert request.url.path == f"/{filename}"
        return httpx.Response(
            200, content=b"artifact", headers={"Content-Type": "application/octet-stream"}
        )

    async def run():
        async with Session(
            "runway",
            config=RunwayConfig(api_key="synthetic-runway-key", base_url="https://runway.test"),
            transport=httpx.MockTransport(respond),
        ) as session:
            result = await session.run(Job(app_id=model, parameters=parameters))
            (artifact,) = result.artifacts
            async with artifact.open() as chunks:
                assert b"".join([chunk async for chunk in chunks]) == b"artifact"
            return result

    result = asyncio.run(run())
    assert result.status == "completed"
    assert creation == [f"/v1/{endpoint}"]
    return result


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("model", "parameters", "fields", "repair", "guidance"),
    [
        (
            "ideogram_4_5",
            {"maskUri": MASK, "preciseEdit": True, "contextWindow": "auto"},
            ("maskUri", "referenceImages"),
            {
                "maskUri": MASK,
                "preciseEdit": True,
                "contextWindow": "auto",
                "referenceImages": REFERENCES,
            },
            "Add one to four images to referenceImages",
        ),
        (
            "ideogram_4_6",
            {
                "preciseEdit": True,
                "magicPrompt": "on",
                "background": "opaque",
                "ratio": "2048:2048",
            },
            ("preciseEdit", "referenceImages", "ratio", "magicPrompt", "background"),
            {"referenceImages": REFERENCES, "preciseEdit": True},
            "Leave ratio, magicPrompt, background empty",
        ),
    ],
)
def test_runway_precise_edit_without_references_explains_a_working_edit(
    model, parameters, fields, repair, guidance
):
    """Preserve combined edit settings by adding references and clearing incompatible fields."""
    app_id = f"text_to_image/{model}"
    session = Session("runway")
    with pytest.raises(JobValidationError) as caught:
        session.validate(Job(app_id=app_id, parameters=PROMPT | parameters))

    assert tuple(issue.location for issue in caught.value.issues) == tuple((f,) for f in fields)
    (message,) = {issue.message for issue in caught.value.issues}
    assert all(field in message for field in fields)
    assert guidance in message
    assert f"leave {fields[0]} empty" not in message
    assert session.validate(Job(app_id=app_id, parameters=PROMPT | repair)).status == "valid"


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    "parameters",
    [
        {},
        {"referenceImages": REFERENCES, "ratio": "1024:1024"},
        {"referenceImages": REFERENCES * 5},
    ],
)
def test_runway_automatic_context_window_guidance_when_a_mask_alone_cannot_work(parameters):
    """Omit contextWindow when adding just a mask would create another validation error."""
    app_id = "text_to_image/ideogram_4_5"
    session = Session("runway")
    with pytest.raises(JobValidationError) as caught:
        session.validate(
            Job(app_id=app_id, parameters=PROMPT | parameters | {"contextWindow": "auto"})
        )

    assert [issue.location for issue in caught.value.issues] == [("contextWindow",), ("maskUri",)]
    (message,) = {issue.message for issue in caught.value.issues}
    assert "contextWindow" in message and "maskUri" in message
    assert "Leave contextWindow empty" in message
    assert "Write a value in maskUri" not in message
    assert session.validate(Job(app_id=app_id, parameters=PROMPT | parameters)).status == "valid"


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("wide_ratio", ["1280:720", "1024:576"])
def test_runway_very_low_quality_with_widescreen_requires_the_ratio_to_change(wide_ratio):
    """Omit the wide ratio to allow either adding references or leaving quality empty."""
    app_id = "text_to_image/ideogram_4_5"
    session = Session("runway")
    with pytest.raises(JobValidationError) as caught:
        session.validate(
            Job(app_id=app_id, parameters=PROMPT | {"quality": "very_low", "ratio": wide_ratio})
        )

    assert [issue.location for issue in caught.value.issues] == [
        ("quality",),
        ("referenceImages",),
        ("ratio",),
    ]
    (message,) = {issue.message for issue in caught.value.issues}
    assert "Add an image to referenceImages or leave quality empty" in message
    assert "omit ratio" in message
    for repair in (PROMPT | {"quality": "very_low", "referenceImages": REFERENCES}, PROMPT):
        assert session.validate(Job(app_id=app_id, parameters=repair)).status == "valid"


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("mode", "missing", "other"),
    [("auto", "prompt", "shots"), ("custom", "shots", "prompt")],
)
@pytest.mark.parametrize("has_other", [False, True])
def test_runway_multi_shot_missing_mode_input_offers_two_working_modes(
    mode, missing, other, has_other
):
    """Fill the field for the current mode or choose the other mode with its field."""
    session = Session("runway")
    app_id = "recipes/multi_shot_video"
    inputs = {"version": "2026-06"}
    values = {"prompt": "Follow a paper boat.", "shots": SHOTS}
    parameters = inputs | {"mode": mode}
    if has_other:
        parameters[other] = values[other]
    with pytest.raises(JobValidationError) as caught:
        session.validate(Job(app_id=app_id, parameters=parameters))

    assert {issue.location for issue in caught.value.issues} == {
        ("mode",),
        (missing,),
        (other,),
        ("duration",),
    }
    (message,) = {issue.message for issue in caught.value.issues}
    assert f'{mode}" requires {missing}' in message
    assert 'set mode to "auto"' in message and "omit shots" in message
    assert 'set mode to "custom"' in message and "omit prompt" in message
    assert "10 seconds" in message and "duration" in message
    for repair in (
        inputs | {"mode": "auto", "prompt": values["prompt"]},
        inputs | {"mode": "custom", "shots": values["shots"]},
    ):
        assert session.validate(Job(app_id=app_id, parameters=repair)).status == "valid"
