"""Runway video schemas and validation through the core job entry point."""

import pytest
from runway_openapi_support import documented_models

from gevanni.core import Job, JobValidationError, Session
from gevanni.core.providers.runway import RunwayProvider

VIDEO_ENDPOINTS = {
    "image_to_video": 35,
    "text_to_video": 35,
    "video_to_video": 21,
    "video_upscale": 2,
    "video_to_hdr": 1,
    "character_performance": 1,
    "avatar_videos": 1,
}
IMAGE = "https://assets.test/input.png"
VIDEO = "https://assets.test/input.mp4"
AUDIO = "https://assets.test/input.mp3"
PROMPT = "A paper boat on quiet water."
KLING_O3_MODELS = ("klingO3_standard", "klingO3_pro", "klingO3_4k")


@pytest.mark.req("SP-GEVANNI-215")
def test_runway_registers_every_video_model():
    """Expose exactly the documented video model IDs under each supported path."""
    expected = documented_models()

    for path, count in VIDEO_ENDPOINTS.items():
        prefix = f"{path}/"
        documented = {name for name in expected if name.startswith(prefix)}
        registered = {name for name in RunwayProvider.models if name.startswith(prefix)}
        assert len(documented) == count
        assert registered == documented


@pytest.mark.req("SP-GEVANNI-161")
@pytest.mark.req("SP-GEVANNI-162")
@pytest.mark.req("SP-GEVANNI-167")
def test_runway_video_schemas_describe_controls():
    """Mark the primary inputs, long text controls, and seed on each video model."""
    for name, model in RunwayProvider.models.items():
        if name.split("/", 1)[0] not in VIDEO_ENDPOINTS:
            continue
        schema = model.parameter_schema()
        properties = schema["properties"]
        assert any(field.get("ui", {}).get("important") for field in properties.values()), name
        for field in ("promptText", "negativePrompt"):
            if field in properties:
                assert properties[field].get("ui", {}).get("field") == "textarea", (name, field)
        seeded = {field for field, value in properties.items() if value.get("ui", {}).get("seed")}
        assert seeded == ({"seed"} if "seed" in properties else set()), name


FIRST = {"position": "first", "uri": IMAGE}
MIDDLE = {"position": "middle", "uri": IMAGE}
LAST = {"position": "last", "uri": IMAGE}
STILL = {"uri": IMAGE}
CLIP = {"type": "video", "uri": VIDEO}
SOUND = {"type": "audio", "uri": AUDIO}
DRAFT_ID = "11111111-1111-4111-8111-111111111111"


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("model", "parameters", "locations"),
    [
        pytest.param(
            "video_to_video/kling_4_flash",
            {
                "videoUri": VIDEO,
                "promptText": PROMPT,
                "referenceVideos": [STILL | {"uri": VIDEO}] * 5,
            },
            [("videoUri",), ("referenceVideos",)],
            id="kling-flash-video-reference-count",
        ),
        pytest.param(
            "text_to_video/gen4.5",
            {
                "promptText": PROMPT,
                "ratio": "1280:720",
                "duration": 4,
                "outputFormat": "hdr_prores",
                "proresProfile": "422 LT",
            },
            [("proresProfile",), ("outputFormat",)],
            id="gen4-hdr-prores-profile",
        ),
        pytest.param(
            "image_to_video/gemini_omni_flash_1.1",
            {"promptImage": [LAST], "promptText": PROMPT},
            [("promptImage",)],
            id="gemini-11-requires-first-frame",
        ),
        pytest.param(
            "image_to_video/wan3",
            {"promptImage": IMAGE, "ratio": "1280:720", "promptText": PROMPT},
            [("promptImage",), ("ratio",)],
            id="wan-keyframes-automatic-ratio",
        ),
        pytest.param(
            "image_to_video/hailuo3",
            {"promptImage": IMAGE, "referenceAudio": [SOUND], "promptText": PROMPT},
            [("promptImage",), ("referenceAudio",)],
            id="hailuo-audio-needs-unpositioned-refs",
        ),
        pytest.param(
            "video_to_video/aleph2",
            {
                "videoUri": VIDEO,
                "keyframes": [
                    {"uri": IMAGE, "seconds": 3, "range": {"start_seconds": 3, "end_seconds": 2}},
                ],
            },
            [("keyframes", 0, "range", "end_seconds"), ("keyframes", 0, "range", "start_seconds")],
            id="aleph-window-chronology",
        ),
        pytest.param(
            "image_to_video/veo3.1",
            {"promptImage": [LAST], "ratio": "1280:720"},
            [("promptImage",)],
            id="veo-requires-first-frame",
        ),
        pytest.param(
            "image_to_video/gen4.5",
            {
                "promptImage": IMAGE,
                "promptText": PROMPT,
                "ratio": "1280:720",
                "duration": 4,
                "proresProfile": "422",
            },
            [("proresProfile",), ("outputFormat",)],
            id="gen4-prores-format",
        ),
        pytest.param(
            "text_to_video/kling3.0_pro",
            {
                "ratio": "1920:1080",
                "providerSettings": {"shotType": "intelligence"},
            },
            [("providerSettings", "shotType"), ("promptText",)],
            id="kling-intelligence-prompt",
        ),
        pytest.param(
            "text_to_video/kling3.0_pro",
            {
                "ratio": "1920:1080",
                "providerSettings": {
                    "multiPrompt": [{"prompt": PROMPT, "duration": 8}] * 2,
                },
            },
            [("providerSettings", "multiPrompt")],
            id="kling-shot-total",
        ),
        pytest.param(
            "image_to_video/klingO3_pro",
            {
                "promptImage": [FIRST, LAST],
                "providerSettings": {
                    "multiPrompt": [{"prompt": PROMPT, "duration": 3}],
                },
            },
            [("promptImage", 1, "position"), ("providerSettings", "multiPrompt")],
            id="kling-o3-last-frame-and-multishot",
        ),
        pytest.param(
            "image_to_video/klingO3_pro",
            {
                "promptImage": IMAGE,
                "references": [STILL, LAST],
            },
            [("references",)],
            id="kling-o3-mixed-refs",
        ),
        pytest.param(
            "image_to_video/klingO3_pro",
            {
                "promptImage": IMAGE,
                "references": [STILL] * 8,
            },
            [("promptImage",), ("references",)],
            id="kling-o3-image-references",
        ),
        pytest.param(
            "image_to_video/kling_4",
            {"promptImage": [LAST]},
            [("promptImage",)],
            id="kling-4-first-frame",
        ),
        pytest.param(
            "image_to_video/kling_4",
            {
                "promptImage": [FIRST] + [MIDDLE] * 9,
            },
            [("promptImage",)],
            id="kling-4-middle-limit",
        ),
        pytest.param(
            "image_to_video/kling_4",
            {
                "promptImage": [FIRST, LAST],
                "references": [STILL] * 9,
                "promptText": PROMPT,
            },
            [("promptImage",), ("references",)],
            id="kling-4-frame-reference-total",
        ),
        pytest.param(
            "image_to_video/kling_4_flash",
            {
                "promptImage": IMAGE,
                "references": [STILL],
            },
            [("references",), ("promptText",)],
            id="kling-flash-references-prompt",
        ),
        pytest.param(
            "text_to_video/kling_4",
            {
                "ratio": "1280:720",
                "promptText": PROMPT,
                "hdr": True,
            },
            [("hdr",), ("ratio",)],
            id="kling-hdr-resolution",
        ),
        pytest.param(
            "text_to_video/kling_4_5",
            {"draftTaskId": DRAFT_ID, "promptText": PROMPT},
            [("draftTaskId",), ("promptText",)],
            id="kling-45-enhance-only",
        ),
        pytest.param(
            "image_to_video/seedance2_5",
            {
                "promptImage": [FIRST, STILL],
            },
            [("promptImage",)],
            id="seedance-mixed-image-modes",
        ),
        pytest.param(
            "video_to_video/seedance2_5",
            {
                "promptVideo": VIDEO,
                "mode": "extend",
            },
            [("mode",), ("promptText",)],
            id="seedance-extend-prompt",
        ),
        pytest.param(
            "video_to_video/seedance2_5_flash",
            {
                "promptVideo": VIDEO,
                "mode": "edit",
                "promptText": PROMPT,
                "duration": 4,
            },
            [("mode",), ("duration",)],
            id="seedance-edit-duration",
        ),
        pytest.param(
            "video_to_video/seedance2_6",
            {
                "promptVideo": VIDEO,
                "mode": "extend",
                "promptText": PROMPT,
                "ratio": "1280:720",
            },
            [("mode",), ("ratio",)],
            id="seedance-mode-ratio",
        ),
        pytest.param(
            "text_to_video/seedance2_5",
            {
                "promptText": PROMPT,
                "draft": True,
                "outputFormat": "mov",
            },
            [("draft",), ("outputFormat",)],
            id="seedance-preview-mp4",
        ),
        pytest.param(
            "text_to_video/seedance2_5",
            {"draftTaskId": DRAFT_ID, "ratio": "1280:720"},
            [("draftTaskId",), ("ratio",)],
            id="seedance-enhance-fields",
        ),
        pytest.param(
            "text_to_video/seedance2_5",
            {"promptText": PROMPT, "enhanceResolution": "4k"},
            [("enhanceResolution",), ("draftTaskId",)],
            id="seedance-enhance-id",
        ),
        pytest.param(
            "video_to_video/gemini_omni_flash_1.2",
            {
                "videoUri": VIDEO,
                "promptText": PROMPT,
                "resolution": "4k",
            },
            [("mode",), ("resolution",)],
            id="gemini-reference-ratio",
        ),
        pytest.param(
            "video_to_video/gemini_omni_flash_1.2",
            {
                "videoUri": VIDEO,
                "promptText": PROMPT,
                "mode": "extend",
                "ratio": "1280:720",
            },
            [("mode",), ("ratio",)],
            id="gemini-extend-resolution",
        ),
        pytest.param(
            "video_to_video/gemini_omni_flash_1.2",
            {
                "videoUri": VIDEO,
                "promptText": PROMPT,
                "mode": "extend",
                "references": [STILL],
            },
            [("mode",), ("references",)],
            id="gemini-extend-no-references",
        ),
        pytest.param(
            "video_to_video/gemini_omni_flash_1.2",
            {
                "videoUri": VIDEO,
                "promptText": PROMPT,
                "mode": "edit",
                "duration": 5,
            },
            [("mode",), ("duration",)],
            id="gemini-edit-duration",
        ),
        pytest.param(
            "text_to_video/grok_imagine_1_5",
            {"promptText": PROMPT, "referenceAudio": [SOUND]},
            [("referenceAudio",), ("references",)],
            id="grok-audio-needs-image",
        ),
        pytest.param(
            "text_to_video/grok_imagine_1_5",
            {
                "promptText": PROMPT,
                "references": [STILL],
                "resolution": "1080p",
            },
            [("references",), ("resolution",)],
            id="grok-image-resolution",
        ),
        pytest.param(
            "image_to_video/happywan",
            {
                "promptText": PROMPT,
                "promptImage": IMAGE,
                "referenceAudio": [SOUND],
            },
            [("promptImage",), ("referenceAudio",)],
            id="happywan-keyframe-reference-audio",
        ),
        pytest.param(
            "image_to_video/wan3_prime",
            {
                "promptText": PROMPT,
                "promptImage": [FIRST],
                "referenceVideos": [CLIP],
            },
            [("promptImage",), ("referenceVideos",)],
            id="wan-keyframes-reference-video",
        ),
        pytest.param(
            "video_to_video/happywan",
            {
                "promptText": PROMPT,
                "promptVideo": VIDEO,
                "mode": "edit",
                "duration": 5,
            },
            [("mode",), ("duration",)],
            id="happywan-edit-length",
        ),
        pytest.param(
            "video_to_video/happywan_prime",
            {
                "promptText": PROMPT,
                "promptVideo": VIDEO,
                "mode": "extend",
                "ratio": "3840:2160",
            },
            [("mode",), ("ratio",)],
            id="happywan-edit-automatic-ratio",
        ),
        pytest.param(
            "video_to_video/happywan",
            {
                "promptText": PROMPT,
                "promptVideo": VIDEO,
                "mode": "edit",
                "referenceVideos": [CLIP],
            },
            [("mode",), ("referenceVideos",)],
            id="happywan-edit-video-reference",
        ),
        pytest.param(
            "video_to_video/happywan",
            {
                "promptText": PROMPT,
                "promptVideo": VIDEO,
                "mode": "extend",
                "referenceAudio": [SOUND],
            },
            [("mode",), ("referenceAudio",)],
            id="happywan-extend-audio-reference",
        ),
        pytest.param(
            "text_to_video/happywan_prime",
            {"promptText": PROMPT, "dynamicRange": "hdr"},
            [("dynamicRange",), ("ratio",)],
            id="happywan-prime-hdr",
        ),
        pytest.param(
            "image_to_video/happywan_prime",
            {
                "promptText": PROMPT,
                "promptImage": IMAGE,
                "ratio": "4096:2160",
            },
            [("promptImage",), ("ratio",)],
            id="happywan-prime-keyframe-ratio",
        ),
        pytest.param(
            "text_to_video/hailuo3",
            {"promptText": PROMPT, "ratio": "adaptive"},
            [("ratio",), ("references",), ("referenceVideos",)],
            id="hailuo-adaptive-media",
        ),
        pytest.param(
            "text_to_video/pixverse_v7",
            {"promptText": PROMPT, "ratio": "auto"},
            [("ratio",), ("references",), ("referenceVideos",)],
            id="pixverse-auto-media",
        ),
        pytest.param(
            "text_to_video/pixverse_v7",
            {"promptText": PROMPT, "referenceAudio": [SOUND]},
            [("referenceAudio",), ("references",), ("referenceVideos",)],
            id="pixverse-audio-needs-visual",
        ),
        pytest.param(
            "video_to_video/aleph2",
            {
                "videoUri": VIDEO,
                "keyframes": [
                    {"uri": IMAGE, "seconds": 3, "range": {"start_seconds": 1, "end_seconds": 4}},
                    {"uri": IMAGE, "seconds": 4},
                ],
            },
            [("keyframes", 0, "range"), ("keyframes", 1, "range")],
            id="aleph-consistent-ranges",
        ),
        pytest.param(
            "video_to_video/aleph2",
            {
                "videoUri": VIDEO,
                "keyframes": [
                    {"uri": IMAGE, "seconds": 4, "range": {"start_seconds": 1, "end_seconds": 4}},
                ],
            },
            [("keyframes", 0, "seconds"), ("keyframes", 0, "range")],
            id="aleph-time-in-range",
        ),
        pytest.param(
            "video_to_video/aleph2",
            {
                "videoUri": VIDEO,
                "proresProfile": "422",
            },
            [("proresProfile",), ("outputFormat",)],
            id="aleph-prores-format",
        ),
        pytest.param(
            "video_to_hdr/ruby",
            {
                "videoUri": VIDEO,
                "proresProfile": "422",
            },
            [("proresProfile",), ("outputFormat",)],
            id="ruby-prores-format",
        ),
        pytest.param(
            "text_to_video/happyhorse_1_0",
            {"promptText": "🐎" * 1251},
            [("promptText",)],
            id="happyhorse-utf16",
        ),
        pytest.param(
            "text_to_video/pixverse_v7",
            {"promptText": "森" * 700},
            [("promptText",)],
            id="pixverse-utf8",
        ),
    ],
)
def test_runway_video_rejects_documented_invalid_inputs(model, parameters, locations):
    """Return a correction with the JSON locations required by the provider's constraint."""
    with pytest.raises(JobValidationError) as caught:
        Session("runway").validate(Job(app_id=model, parameters=parameters))

    issues = caught.value.issues
    assert [issue.location for issue in issues] == locations
    assert len({issue.message for issue in issues}) == 1
    assert not issues[0].message.startswith(("Value error, ", "Assertion failed, "))


def _check_video_correction(app_id, valid, invalid, locations, *hints):
    session = Session("runway")
    assert session.validate(Job(app_id=app_id, parameters=valid)).status == "valid"
    with pytest.raises(JobValidationError) as caught:
        session.validate(Job(app_id=app_id, parameters=invalid))

    issues = caught.value.issues
    assert [issue.location for issue in issues] == locations
    assert len({issue.message for issue in issues}) == 1
    message = issues[0].message
    for location in locations:
        assert location[0] in message
    for hint in hints:
        assert hint.lower() in message.lower()


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("model", "field", "reference"),
    [
        ("happywan", "references", STILL),
        ("happywan_prime", "references", STILL),
        ("happywan", "referenceVideos", CLIP),
    ],
)
def test_runway_happywan_extend_references(model, field, reference):
    """HappyWan accepts extra images and clips in reference mode but not when extending."""
    inputs = {"promptText": PROMPT, "promptVideo": VIDEO, field: [reference]}
    _check_video_correction(
        f"video_to_video/{model}",
        inputs | {"mode": "reference"},
        inputs | {"mode": "extend"},
        [("mode",), (field,)],
        "Leave",
        "empty",
    )


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("model", "ratio", "hint"),
    [
        ("seedance2_5", "1280:720", "empty"),
        ("gemini_omni_flash_1.2", "1280:720", "Remove"),
        ("happywan", "1280:720", "auto_"),
        ("happywan_prime", "3840:2160", "auto_"),
        ("happywan_prime", "4096:2160", "auto_"),
        ("happywan_prime", "3336:2502", "auto_"),
        ("happywan_prime", "2880:2880", "auto_"),
        ("happywan_prime", "2502:3336", "auto_"),
        ("happywan_prime", "2160:3840", "auto_"),
        ("happywan_prime", "4410:1890", "auto_"),
    ],
)
def test_runway_video_edit_fixed_ratio(model, ratio, hint):
    """Fixed dimensions valid for a reference video cannot override an edit's framing."""
    inputs = {"promptText": PROMPT, "ratio": ratio}
    if model == "gemini_omni_flash_1.2":
        inputs["videoUri"] = VIDEO
    else:
        inputs["promptVideo"] = VIDEO
    if model in ("seedance2_5", "gemini_omni_flash_1.2"):
        inputs["duration"] = "auto"
    _check_video_correction(
        f"video_to_video/{model}",
        inputs | {"mode": "reference"},
        inputs | {"mode": "edit"},
        [("mode",), ("ratio",)],
        hint,
    )


@pytest.mark.req("SP-GEVANNI-165")
def test_runway_seedance_edit_prompt():
    """Editing a Seedance clip requires instructions even with automatic duration."""
    inputs = {"promptVideo": VIDEO, "duration": "auto", "mode": "edit"}
    _check_video_correction(
        "video_to_video/seedance2_5",
        inputs | {"promptText": PROMPT},
        inputs,
        [("mode",), ("promptText",)],
        "Write",
    )


@pytest.mark.req("SP-GEVANNI-165")
def test_runway_happywan_prime_uhd_keyframe():
    """HappyWan Prime accepts UHD with an unpositioned reference but not a first frame."""
    inputs = {"promptText": PROMPT, "ratio": "3840:2160"}
    _check_video_correction(
        "image_to_video/happywan_prime",
        inputs | {"promptImage": [STILL]},
        inputs | {"promptImage": [FIRST]},
        [("promptImage",), ("ratio",)],
        "another ratio",
        "unpositioned",
    )


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("model", ["happywan_prime", "hailuo3"])
def test_runway_keyframes_exclude_unpositioned_images(model):
    """A first frame can accompany a last frame but excludes unpositioned images."""
    inputs = {"promptText": PROMPT}
    _check_video_correction(
        f"image_to_video/{model}",
        inputs | {"promptImage": [FIRST, LAST]},
        inputs | {"promptImage": [FIRST, STILL]},
        [("promptImage",)],
        "either",
        "unpositioned",
    )


@pytest.mark.req("SP-GEVANNI-165")
def test_runway_kling_video_reference_prompt():
    """A reference clip alone makes the prompt mandatory for Kling image generation."""
    inputs = {"promptImage": IMAGE, "referenceVideos": [{"uri": VIDEO}]}
    _check_video_correction(
        "image_to_video/kling_4",
        inputs | {"promptText": PROMPT},
        inputs,
        [("referenceVideos",), ("promptText",)],
        "Write",
    )


@pytest.mark.req("SP-GEVANNI-165")
def test_runway_kling_o3_last_reference():
    """Kling O3 multi-shot generation excludes a last frame in references too."""
    inputs = {
        "promptImage": IMAGE,
        "providerSettings": {"multiPrompt": [{"prompt": PROMPT, "duration": 3}]},
    }
    _check_video_correction(
        "image_to_video/klingO3_pro",
        inputs | {"references": [FIRST]},
        inputs | {"references": [LAST]},
        [("references", 0, "position"), ("providerSettings", "multiPrompt")],
        "references[0].position",
        "providerSettings.multiPrompt",
        "Remove",
    )


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("model", "field", "value"),
    [
        ("kling_4_5", "ratio", "1920:1080"),
        ("kling_4_5", "duration", 4),
        ("kling_4_5", "draft", True),
        ("seedance2_5", "promptText", PROMPT),
        ("seedance2_5", "duration", 4),
        ("seedance2_5", "seed", 42),
        ("seedance2_5", "audio", False),
        ("seedance2_5", "references", [STILL]),
        ("seedance2_5", "referenceVideos", [CLIP]),
        ("seedance2_5", "referenceAudio", [SOUND]),
        ("seedance2_5", "draft", True),
    ],
)
def test_runway_draft_task_conflicts(model, field, value):
    """Enhancing an existing draft excludes each original generation setting."""
    draft = {"draftTaskId": DRAFT_ID}
    _check_video_correction(
        f"text_to_video/{model}",
        draft,
        draft | {field: value},
        [("draftTaskId",), (field,)],
        "Leave",
        "empty",
    )


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("field", "supported", "unsupported", "formats"),
    [
        ("promptVideo", "video/mp4", "video/webm", "MP4 or MOV"),
        ("referenceVideos", "video/mp4", "video/webm", "MP4 or MOV"),
        ("referenceAudio", "audio/mpeg", "audio/flac", "MP3, M4A or WAV"),
    ],
)
def test_runway_pixverse_edit_formats(field, supported, unsupported, formats):
    """PixVerse checks the main clip and each reference against its allowed formats."""

    def inputs(mime):
        uri = f"data:{mime};base64,YWJj"
        if field == "promptVideo":
            return {"promptText": "waves", "promptVideo": uri}
        reference = {"type": mime.split("/")[0], "uri": uri}
        return {"promptText": "waves", "promptVideo": VIDEO, field: [reference]}

    location = (field,) if field == "promptVideo" else (field, 0, "uri")
    _check_video_correction(
        "video_to_video/pixverse_v7",
        inputs(supported),
        inputs(unsupported),
        [location],
        "Supply",
        formats,
    )


@pytest.mark.req("SP-GEVANNI-165")
def test_runway_kling_single_frame_format():
    """A single Kling 4.5 image URI must also specify a JPEG or PNG input."""
    _check_video_correction(
        "image_to_video/kling_4_5",
        {"promptImage": "data:image/png;base64,YWJj"},
        {"promptImage": "data:image/webp;base64,YWJj"},
        [("promptImage",)],
        "Supply",
        "JPEG or PNG",
    )


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(("model", "limit"), [("seedance2_5_flash", 10), ("seedance2_6", 30)])
def test_runway_seedance_unpositioned_image_limit(model, limit):
    """Seedance accepts the maximum number of reference images and rejects one more."""
    session = Session("runway")
    app_id = f"image_to_video/{model}"
    images = [{"uri": f"https://assets.test/{i}.png"} for i in range(limit + 1)]
    valid = Job(app_id=app_id, parameters={"promptImage": images[:limit]})
    assert session.validate(valid).status == "valid"
    with pytest.raises(JobValidationError) as caught:
        session.validate(Job(app_id=app_id, parameters={"promptImage": images}))

    (issue,) = caught.value.issues
    assert issue.location == ("promptImage",)
    assert "promptImage" in issue.message and str(limit) in issue.message


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("app_id", "inputs", "limit"),
    [
        ("text_to_video/kling_4", {}, 11000),
        ("image_to_video/kling_4", {"promptImage": IMAGE}, 11000),
        ("video_to_video/kling_4", {"videoUri": VIDEO}, 11000),
        ("text_to_video/kling_4_flash", {}, 11000),
        ("image_to_video/kling_4_flash", {"promptImage": IMAGE}, 11000),
        ("video_to_video/kling_4_flash", {"videoUri": VIDEO}, 11000),
        ("text_to_video/kling_4_5", {}, 22000),
        ("image_to_video/kling_4_5", {"promptImage": IMAGE}, 22000),
    ],
)
def test_runway_kling_non_english_prompt_limit(app_id, inputs, limit):
    """Kling counts non-English characters even across spaces, newlines and English words."""
    session = Session("runway")
    prompt = "あ" * limit
    for text in (prompt, "a" * (limit + 1), prompt + " sea\n"):
        job = Job(app_id=app_id, parameters=inputs | {"promptText": text})
        assert session.validate(job).status == "valid"
    for text in (prompt + "森", prompt + " 森", prompt + "\n森", prompt + "森sea"):
        with pytest.raises(JobValidationError) as caught:
            session.validate(Job(app_id=app_id, parameters=inputs | {"promptText": text}))

        (issue,) = caught.value.issues
        assert issue.location == ("promptText",)
        assert "promptText" in issue.message and f"{limit} non-English" in issue.message


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-215")
def test_runway_muse_video_limits_reference_videos_and_audio():
    """Muse Video 2 combines image, video and audio references, with five clips of each kind.

    https://docs.dev.runwayml.com/guides/models/ section "Muse Video 2 references",
    read on 2026-12-25.
    """
    session = Session("runway")
    app_id = "text_to_video/muse_video_2"
    base = {"promptText": "@Image1 follows @Video1 to @Audio1.", "references": [STILL]}
    clips = {"referenceVideos": [CLIP] * 5, "referenceAudio": [SOUND] * 5}
    assert session.validate(Job(app_id=app_id, parameters=base | clips)).status == "valid"

    for field, clip in (("referenceVideos", CLIP), ("referenceAudio", SOUND)):
        for value, location in (
            ([clip] * 6, (field,)),
            ([{"uri": clip["uri"]}], (field, 0, "type")),
        ):
            with pytest.raises(JobValidationError) as caught:
                session.validate(Job(app_id=app_id, parameters=base | clips | {field: value}))
            assert [issue.location for issue in caught.value.issues] == [location]


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("supported", "unsupported"), [("audio/mpeg", "audio/flac"), ("audio/wav", "audio/mp4")]
)
def test_runway_muse_video_reference_audio_formats(supported, unsupported):
    """Muse Video 2 takes MP3 or WAV references, not every audio format Runway accepts."""

    def inputs(mime):
        sounds = [SOUND, {"type": "audio", "uri": f"data:{mime};base64,YWJj"}]
        return {"promptText": PROMPT, "referenceAudio": sounds}

    _check_video_correction(
        "text_to_video/muse_video_2",
        inputs(supported),
        inputs(unsupported),
        [("referenceAudio", 1, "uri")],
        "Supply",
        "MP3 or WAV",
    )


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("endpoint", "inputs"),
    [("text_to_video", {}), ("video_to_video", {"promptVideo": VIDEO})],
)
def test_runway_pixverse_unique_image_tags(endpoint, inputs):
    """Allow omitted tags and report every occurrence of each repeated image tag."""
    session = Session("runway")
    app_id = f"{endpoint}/pixverse_v7"
    references = [{"uri": f"https://assets.test/{i}.png"} for i in range(7)]
    references[0]["tag"] = "hero"
    references[2]["tag"] = "boat"
    references[3]["tag"] = "dock"
    parameters = inputs | {"promptText": "@hero sails", "references": references}
    assert session.validate(Job(app_id=app_id, parameters=parameters)).status == "valid"

    references[4]["tag"] = "boat"
    references[5]["tag"] = references[6]["tag"] = "hero"
    with pytest.raises(JobValidationError) as caught:
        session.validate(Job(app_id=app_id, parameters=parameters))

    issues = caught.value.issues
    indices = (0, 2, 4, 5, 6)
    assert [issue.location for issue in issues] == [("references", i, "tag") for i in indices]
    assert len({issue.message for issue in issues}) == 1
    assert "unique" in issues[0].message and "omit" in issues[0].message
    assert all(f"references[{i}].tag" in issues[0].message for i in indices)


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("frames", "invalid_window", "locations"),
    [
        pytest.param([({"at": 0}, 0, 2)], (1, 2), [(0, "at"), (0, "range")], id="start-of-video"),
        pytest.param(
            [({"at": 0.5}, 0, 2)], (0, 1), [(0, "at"), (0, "range")], id="minimum-duration"
        ),
        pytest.param(
            [({"at": 0.1}, 3, 4)], (4, 5), [(0, "at"), (0, "range")], id="maximum-duration"
        ),
        pytest.param(
            [({"at": 0.25}, 4, 5), ({"at": 0}, 0, 1), ({"at": 0.5}, 8, 9)],
            (5, 6),
            [(0, "at"), (0, "range"), (2, "at"), (2, "range")],
            id="disjoint-durations",
        ),
        pytest.param(
            [({"at": 0.3}, 2, 3), ({"at": 0.7}, 6, 7)],
            (7, 8),
            [(0, "at"), (0, "range"), (1, "at"), (1, "range")],
            id="exclusive-end",
        ),
        pytest.param(
            [({"seconds": 8}, 8, 9), ({"at": 0.5}, 4, 5)],
            (3, 4),
            [(0, "seconds"), (1, "at"), (1, "range")],
            id="absolute-time-needs-longer-video",
        ),
    ],
)
def test_runway_aleph_relative_keyframe_windows(frames, invalid_window, locations):
    """All timestamps must fit their half-open windows for one possible input duration."""
    session = Session("runway")
    keyframes = [
        {
            "uri": IMAGE,
            **timestamp,
            "range": {"start_seconds": start, "end_seconds": end},
        }
        for timestamp, start, end in frames
    ]
    parameters = {"videoUri": VIDEO, "keyframes": keyframes}
    app_id = "video_to_video/aleph2"
    assert session.validate(Job(app_id=app_id, parameters=parameters)).status == "valid"
    start, end = invalid_window
    keyframes[-1]["range"] = {"start_seconds": start, "end_seconds": end}
    with pytest.raises(JobValidationError) as caught:
        session.validate(Job(app_id=app_id, parameters=parameters))

    issues = caught.value.issues
    assert [issue.location for issue in issues] == [("keyframes", i, key) for i, key in locations]
    assert len({issue.message for issue in issues}) == 1
    assert all(f"keyframes[{i}].{key}" in issues[0].message for i, key in locations)
    assert "duration" in issues[0].message and "Adjust" in issues[0].message


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-215")
@pytest.mark.parametrize(
    ("model", "inputs"),
    [
        pytest.param("hailuo3", {}, id="omitted"),
        pytest.param("hailuo3", {"references": [], "referenceVideos": []}, id="empty"),
        pytest.param("hailuo3", {"ratio": "adaptive", "references": []}, id="adaptive"),
        pytest.param("hailuo3_highspeed", {"ratio": "adaptive"}, id="highspeed-adaptive"),
    ],
)
def test_runway_hailuo_text_only_ratio(model, inputs):
    """Text alone needs a concrete ratio on Hailuo 3 and disallows adaptive on both variants."""
    session = Session("runway")
    app_id = f"text_to_video/{model}"
    parameters = {"promptText": PROMPT} | inputs
    if "ratio" not in inputs:
        highspeed = Job(app_id="text_to_video/hailuo3_highspeed", parameters=parameters)
        assert session.validate(highspeed).status == "valid"
    for correction in ({"references": [STILL]}, {"referenceVideos": [CLIP]}):
        job = Job(app_id=app_id, parameters=parameters | correction)
        assert session.validate(job).status == "valid"

    _check_video_correction(
        app_id,
        parameters | {"ratio": "16:9"},
        parameters,
        [("ratio",), ("references",), ("referenceVideos",)],
        "concrete ratio",
        "add",
    )


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("endpoint", "inputs"),
    [("text_to_video", {"ratio": "16:9"}), ("video_to_video", {"promptVideo": VIDEO})],
)
def test_runway_hailuo_audio_requires_reference_images(endpoint, inputs):
    """MiniMax H3 needs a reference image for audio even when a video is present."""
    session = Session("runway")
    app_id = f"{endpoint}/hailuo3"
    parameters = inputs | {"promptText": PROMPT, "referenceAudio": [SOUND]}
    valid = Job(app_id=app_id, parameters=parameters | {"references": [STILL]})
    assert session.validate(valid).status == "valid"
    with pytest.raises(JobValidationError) as caught:
        session.validate(Job(app_id=app_id, parameters=parameters))

    audio, images = caught.value.issues
    assert audio.location == ("referenceAudio",)
    assert images.location == ("references",)
    assert audio.message == images.message
    assert "referenceAudio" in audio.message and "references" in audio.message


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("app_id", "field", "inputs", "frames", "indices"),
    [
        ("image_to_video/h3_max", "promptImage", {"promptText": PROMPT}, [FIRST, LAST], (0, 1)),
        ("image_to_video/klingO3_pro", "references", {"promptImage": IMAGE}, [LAST, FIRST], (0, 1)),
        ("image_to_video/kling_4", "promptImage", {}, [FIRST, MIDDLE, MIDDLE, LAST], (0, 3)),
        pytest.param(
            "image_to_video/kling_4",
            "promptImage",
            {},
            [FIRST, MIDDLE, LAST],
            (2, 1),
            id="kling-last-limit",
        ),
    ],
)
def test_runway_duplicate_frame_positions(app_id, field, inputs, frames, indices):
    """Report both duplicate positions while allowing repeated middle frames."""
    session = Session("runway")
    valid = Job(app_id=app_id, parameters=inputs | {field: frames})
    assert session.validate(valid).status == "valid"
    source, repeat = indices
    duplicate = frames.copy()
    duplicate[repeat] = frames[source] | {"uri": "https://assets.test/another.png"}
    with pytest.raises(JobValidationError) as caught:
        session.validate(Job(app_id=app_id, parameters=inputs | {field: duplicate}))

    issues = caught.value.issues
    assert [issue.location for issue in issues] == [(field, i, "position") for i in sorted(indices)]
    assert issues[0].message == issues[1].message
    assert "at most one" in issues[0].message
    assert f"{field}[{source}].position" in issues[0].message
    assert f"{field}[{repeat}].position" in issues[0].message


@pytest.mark.req("SP-GEVANNI-165")
def test_runway_kling_flash_image_total():
    """Kling 4.0 Flash counts the first frame towards the limit of ten images."""
    session = Session("runway")
    app_id = "image_to_video/kling_4_flash"
    inputs = {"promptImage": IMAGE, "promptText": PROMPT, "references": [STILL] * 9}
    assert session.validate(Job(app_id=app_id, parameters=inputs)).status == "valid"
    inputs["references"] = [STILL] * 10
    with pytest.raises(JobValidationError) as caught:
        session.validate(Job(app_id=app_id, parameters=inputs))

    frame, images = caught.value.issues
    assert frame.location == ("promptImage",)
    assert images.location == ("references",)
    assert frame.message == images.message
    assert "promptImage" in frame.message and "references" in frame.message
    assert "ten images" in frame.message


@pytest.mark.req("SP-GEVANNI-165")
def test_runway_seedance_accepts_draft_enhancement_with_4k_and_mov():
    """Runway accepted both options on 2026-12-21 and returned a 3840×2160 MOV."""
    result = Session("runway").validate(
        Job(
            app_id="text_to_video/seedance2_5",
            parameters={"draftTaskId": DRAFT_ID, "enhanceResolution": "4k", "outputFormat": "mov"},
        )
    )
    assert result.status == "valid"


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("model", ["klingO3_standard", "klingO3_pro", "klingO3_4k"])
def test_runway_kling_o3_edits_reject_multi_prompt(model):
    """Runway returned HTTP 400 for multiPrompt on 2026-12-21, before issuing a task.

    The error was "multiPrompt is not supported for video-to-video." Runway
    returned neither estimatedCost nor cost.
    """
    with pytest.raises(JobValidationError) as caught:
        Session("runway").validate(
            Job(
                app_id=f"video_to_video/{model}",
                parameters={
                    "promptVideo": VIDEO,
                    "promptText": PROMPT,
                    "providerSettings": {
                        "shotType": "customize",
                        "multiPrompt": [{"prompt": PROMPT, "duration": 4}],
                    },
                },
            )
        )

    (issue,) = caught.value.issues
    assert issue.location == ("providerSettings", "multiPrompt")
    assert "remove" in issue.message.lower()


@pytest.mark.req("SP-GEVANNI-165")
def test_runway_kling_4_edit_accepts_duration():
    """Runway returned SUCCEEDED with cost 66 on 2026-12-21 for a three-second edit.

    Runway estimated 66 credits. The 4.000-second source produced a 3.042-second
    output with duration set to 3.
    """
    result = Session("runway").validate(
        Job(
            app_id="video_to_video/kling_4",
            parameters={
                "videoUri": VIDEO,
                "promptText": PROMPT,
                "ratio": "auto_720p",
                "duration": 3,
            },
        )
    )
    assert result.status == "valid"


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-217")
@pytest.mark.parametrize(
    ("model", "filename", "parameters", "location"),
    [
        (
            "image_to_video/kling_4_5",
            "frame.webp",
            lambda path: {"promptImage": [{"uri": path, "position": "first"}]},
            ("promptImage", 0, "uri"),
        ),
        (
            "text_to_video/pixverse_v7",
            "ref.webm",
            lambda path: {
                "promptText": PROMPT,
                "referenceVideos": [{"type": "video", "uri": path}],
            },
            ("referenceVideos", 0, "uri"),
        ),
        (
            "text_to_video/pixverse_v7",
            "ref.flac",
            lambda path: {
                "promptText": PROMPT,
                "references": [STILL],
                "referenceAudio": [{"type": "audio", "uri": path}],
            },
            ("referenceAudio", 0, "uri"),
        ),
        (
            "video_to_video/hailuo3_highspeed",
            "source.webm",
            lambda path: {"promptText": PROMPT, "promptVideo": path},
            ("promptVideo",),
        ),
    ],
)
def test_runway_video_enforces_model_specific_input_formats(
    tmp_path, model, filename, parameters, location
):
    """Reject the unsupported format at the media field before uploading."""
    path = tmp_path / filename
    path.touch()
    with pytest.raises(JobValidationError) as caught:
        Session("runway").validate(Job(app_id=model, parameters=parameters(path)))

    (issue,) = caught.value.issues
    assert issue.location == location
    assert "Supply" in issue.message


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("endpoint", ("image_to_video", "text_to_video"))
@pytest.mark.parametrize("model", ("veo3.1", "veo3.1_fast"))
def test_runway_veo_prompt_counts_utf16_units(endpoint, model):
    """Veo accepts 1,000 UTF-16 code units and rejects a prompt with 1,002."""
    session = Session("runway")
    parameters = {"ratio": "1280:720"}
    if endpoint == "image_to_video":
        parameters["promptImage"] = IMAGE

    app_id = f"{endpoint}/{model}"
    valid = Job(app_id=app_id, parameters=parameters | {"promptText": "🌿" * 500})
    assert session.validate(valid).status == "valid"
    invalid = Job(app_id=app_id, parameters=parameters | {"promptText": "🌿" * 501})
    with pytest.raises(JobValidationError) as caught:
        session.validate(invalid)

    (issue,) = caught.value.issues
    assert issue.location == ("promptText",)
    assert "1000 UTF-16 code units" in issue.message


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-215")
@pytest.mark.req("SP-GEVANNI-217")
@pytest.mark.parametrize("model", KLING_O3_MODELS)
@pytest.mark.parametrize(
    ("endpoint", "inputs"),
    [
        ("image_to_video", {"promptImage": IMAGE}),
        ("video_to_video", {"promptVideo": VIDEO, "promptText": PROMPT}),
    ],
)
@pytest.mark.parametrize("source", ("https", "local"))
def test_runway_kling_o3_accepts_single_reference_image(tmp_path, model, endpoint, inputs, source):
    """Kling O3 accepts a single HTTPS image or local PNG in references."""
    reference = IMAGE
    if source == "local":
        from PIL import Image

        path = tmp_path / "reference.png"
        Image.new("RGB", (1, 1)).save(path)
        reference = str(path)

    job = Job(app_id=f"{endpoint}/{model}", parameters=inputs | {"references": reference})
    assert Session("runway").validate(job).status == "valid"


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("model", KLING_O3_MODELS)
@pytest.mark.parametrize(("frames", "reference_count"), ((IMAGE, 6), ([FIRST, LAST], 5)))
def test_runway_kling_o3_counts_frames_with_reference_images(model, frames, reference_count):
    """Kling O3 allows seven images across both fields and rejects eight."""
    session = Session("runway")
    app_id = f"image_to_video/{model}"
    inputs = {"promptImage": frames, "references": [STILL] * reference_count}
    assert session.validate(Job(app_id=app_id, parameters=inputs)).status == "valid"
    inputs["references"] = [STILL] * (reference_count + 1)
    with pytest.raises(JobValidationError) as caught:
        session.validate(Job(app_id=app_id, parameters=inputs))

    assert [issue.location for issue in caught.value.issues] == [
        ("promptImage",),
        ("references",),
    ]
    assert len({issue.message for issue in caught.value.issues}) == 1


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("model", KLING_O3_MODELS)
def test_runway_kling_o3_edit_reference_limit(model):
    """Kling O3 video edits accept four reference images and reject five."""
    session = Session("runway")
    app_id = f"video_to_video/{model}"
    inputs = {"promptVideo": VIDEO, "promptText": PROMPT, "references": [STILL] * 4}
    assert session.validate(Job(app_id=app_id, parameters=inputs)).status == "valid"
    inputs["references"] = [STILL] * 5
    with pytest.raises(JobValidationError) as caught:
        session.validate(Job(app_id=app_id, parameters=inputs))

    (issue,) = caught.value.issues
    assert issue.location == ("references",)


@pytest.mark.req("SP-GEVANNI-165")
def test_runway_kling_45_requires_prompt_for_last_frame():
    """Runway returned HTTP 400 on 2026-12-21.

    The response said "Add a prompt to use a last frame."
    """
    session = Session("runway")
    app_id = "image_to_video/kling_4_5"
    parameters = {"promptImage": [LAST], "ratio": "auto_480p", "draft": True, "duration": 3}
    with pytest.raises(JobValidationError) as caught:
        session.validate(Job(app_id=app_id, parameters=parameters))

    assert [issue.location for issue in caught.value.issues] == [
        ("promptImage", 0, "position"),
        ("promptText",),
    ]
    result = session.validate(Job(app_id=app_id, parameters=parameters | {"promptText": PROMPT}))
    assert result.status == "valid"


@pytest.mark.req("SP-GEVANNI-165")
def test_runway_kling_4_accepts_4k_hdr():
    """Runway accepted 3840:2160 with HDR on 2026-12-21 (HTTP 200, estimate 189).

    DELETE returned 204 and the next GET returned 404 without a final cost.
    """
    job = Job(
        app_id="text_to_video/kling_4",
        parameters={"promptText": PROMPT, "ratio": "3840:2160", "hdr": True, "duration": 3},
    )
    assert Session("runway").validate(job).status == "valid"


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("ratio", ("4398:1886", "3326:2494", "2880:2880", "2494:3326"))
def test_runway_seedance_25_accepts_additional_4k_ratios(ratio):
    """Runway accepted 4398:1886 on 2026-12-21 (HTTP 200, estimate 440).

    DELETE returned 204 and the next GET returned 404 without a final cost.
    The other three ratios come from the same public OpenAPI enumeration.
    """
    job = Job(
        app_id="text_to_video/seedance2_5",
        parameters={"promptText": PROMPT, "duration": 4, "ratio": ratio, "audio": False},
    )
    assert Session("runway").validate(job).status == "valid"


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("ratio", [{}, {"ratio": "adaptive"}])
def test_runway_hailuo_text_audio_guidance_accounts_for_the_ratio(ratio):
    """Choose a concrete ratio when dropping the only supplied references."""
    session = Session("runway")
    app_id = "text_to_video/hailuo3"
    base = {"promptText": PROMPT} | ratio
    with pytest.raises(JobValidationError) as caught:
        session.validate(Job(app_id=app_id, parameters=base | {"referenceAudio": [SOUND]}))

    assert [issue.location for issue in caught.value.issues] == [
        ("referenceAudio",),
        ("references",),
        ("ratio",),
    ]
    (message,) = {issue.message for issue in caught.value.issues}
    assert "Add an image to references" in message
    assert "leave referenceAudio empty and choose a concrete ratio such as 16:9" in message
    for repair in (
        base | {"referenceAudio": [SOUND], "references": [STILL]},
        base | {"ratio": "16:9"},
    ):
        assert session.validate(Job(app_id=app_id, parameters=repair)).status == "valid"


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("model", ["kling_4", "kling_4_flash"])
def test_runway_kling_guidance_names_both_kinds_of_references_to_clear(model):
    """Dropping the prompt requirement needs both the image and video references removed."""
    session = Session("runway")
    app_id = f"image_to_video/{model}"
    base = {"promptImage": IMAGE}
    parameters = base | {"references": [STILL], "referenceVideos": [{"uri": VIDEO}]}
    with pytest.raises(JobValidationError) as caught:
        session.validate(Job(app_id=app_id, parameters=parameters))

    assert [issue.location for issue in caught.value.issues] == [
        ("references",),
        ("promptText",),
        ("referenceVideos",),
    ]
    (message,) = {issue.message for issue in caught.value.issues}
    assert "Write a value in promptText" in message
    assert "leave both references and referenceVideos empty" in message
    for repair in (parameters | {"promptText": PROMPT}, base):
        assert session.validate(Job(app_id=app_id, parameters=repair)).status == "valid"


@pytest.mark.req("SP-GEVANNI-165")
def test_runway_seedance_draft_enhancement_guidance_uses_a_separate_job():
    """Use the ID and enhancement resolution together without new generation fields."""
    session = Session("runway")
    app_id = "text_to_video/seedance2_5"
    with pytest.raises(JobValidationError) as caught:
        session.validate(
            Job(app_id=app_id, parameters={"promptText": PROMPT, "enhanceResolution": "4k"})
        )

    assert [issue.location for issue in caught.value.issues] == [
        ("enhanceResolution",),
        ("draftTaskId",),
    ]
    (message,) = {issue.message for issue in caught.value.issues}
    assert "separate job with only enhanceResolution and draftTaskId" in message
    assert "leave enhanceResolution empty" in message
    for repair in ({"draftTaskId": DRAFT_ID, "enhanceResolution": "4k"}, {"promptText": PROMPT}):
        assert session.validate(Job(app_id=app_id, parameters=repair)).status == "valid"


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("model", "parameters", "fields", "hint", "keep_mode"),
    [
        (
            "seedance2_5_flash",
            {"mode": "edit"},
            ("mode", "promptText", "duration"),
            'set duration to "auto"',
            {"mode": "edit", "duration": "auto"},
        ),
        (
            "seedance2_6",
            {"mode": "extend", "ratio": "1280:720"},
            ("mode", "promptText", "ratio"),
            "omit ratio",
            {"mode": "extend"},
        ),
    ],
)
def test_runway_seedance_missing_prompt_guidance_keeps_edit_or_extend_valid(
    model, parameters, fields, hint, keep_mode
):
    """Give the companion edits needed to keep the selected mode or switch to reference."""
    session = Session("runway")
    app_id = f"video_to_video/{model}"
    base = {"promptVideo": VIDEO}
    with pytest.raises(JobValidationError) as caught:
        session.validate(Job(app_id=app_id, parameters=base | parameters))

    assert tuple(issue.location for issue in caught.value.issues) == tuple((f,) for f in fields)
    (message,) = {issue.message for issue in caught.value.issues}
    assert all(field in message for field in fields)
    assert hint in message and 'set mode to "reference"' in message
    for repair in (
        base | keep_mode | {"promptText": PROMPT},
        base | parameters | {"mode": "reference"},
    ):
        assert session.validate(Job(app_id=app_id, parameters=repair)).status == "valid"


@pytest.mark.req("SP-GEVANNI-165")
def test_runway_grok_1080p_audio_guidance_lowers_resolution_if_images_are_added():
    """Keep audio at a supported resolution with images, or clear audio at 1080p."""
    session = Session("runway")
    app_id = "text_to_video/grok_imagine_1_5"
    base = {"promptText": PROMPT, "resolution": "1080p"}
    parameters = base | {"referenceAudio": [SOUND]}
    with pytest.raises(JobValidationError) as caught:
        session.validate(Job(app_id=app_id, parameters=parameters))

    assert [issue.location for issue in caught.value.issues] == [
        ("referenceAudio",),
        ("references",),
        ("resolution",),
    ]
    (message,) = {issue.message for issue in caught.value.issues}
    assert "leave referenceAudio empty" in message
    assert 'set resolution to "480p" or "720p"' in message
    for repair in (base, parameters | {"references": [STILL], "resolution": "720p"}):
        assert session.validate(Job(app_id=app_id, parameters=repair)).status == "valid"
