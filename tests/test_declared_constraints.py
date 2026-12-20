"""Constraints gevanni already declares or rules, each refused by a job that breaks it.

A description, fal's OpenAPI or fal's model page states each constraint. One field's
range, length or choices is declared, so the field's own validation refuses it; a
constraint over several fields is a rule that names each field it concerns.
"""

import pytest
from pydantic import ValidationError

from gevanni.core import Job, ValidationIssue, default_registry, validation_error

FAL = {provider.name: provider for provider in default_registry().all()}["fal"]
URL = "https://example.com/media"


def _issues(app_id: str, parameters: dict) -> tuple[ValidationIssue, ...]:
    with pytest.raises(ValidationError) as caught:
        FAL.validate(Job(app_id=app_id, parameters=parameters))
    return validation_error(caught.value).issues


def _locations(app_id: str, parameters: dict) -> list:
    return [issue.location for issue in _issues(app_id, parameters)]


def _accepts(app_id: str, parameters: dict) -> None:
    FAL.validate(Job(app_id=app_id, parameters=parameters))


LUMA = {
    "luma/agent/ray/v3.2/text-to-video": {"prompt": "A calm sea."},
    "luma/agent/ray/v3.2/image-to-video": {"prompt": "A calm sea.", "image_url": f"{URL}/a.png"},
    "luma/agent/ray/v3.2/video-to-video": {"prompt": "A calm sea.", "video_url": f"{URL}/v.mp4"},
    "luma/agent/ray/v3.2/reframe": {
        "prompt": "A calm sea.",
        "video_url": f"{URL}/v.mp4",
        "aspect_ratio": "1:1",
    },
}


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    "app_id",
    [
        "luma/agent/ray/v3.2/text-to-video",
        "luma/agent/ray/v3.2/image-to-video",
        "luma/agent/ray/v3.2/video-to-video",
    ],
)
def test_luma_duration_is_5s_or_10s(app_id):
    """Ray 3.2 refuses a duration other than 5s or 10s at duration."""
    assert _locations(app_id, LUMA[app_id] | {"duration": "7s"}) == [("duration",)]
    _accepts(app_id, LUMA[app_id] | {"duration": "5s"})


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("app_id", list(LUMA))
def test_luma_resolution_is_540p_720p_or_1080p(app_id):
    """Ray 3.2 refuses a resolution other than 540p, 720p or 1080p at resolution."""
    assert _locations(app_id, LUMA[app_id] | {"resolution": "4k"}) == [("resolution",)]
    _accepts(app_id, LUMA[app_id] | {"resolution": "1080p"})


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    "app_id", ["luma/agent/ray/v3.2/text-to-video", "luma/agent/ray/v3.2/image-to-video"]
)
def test_luma_aspect_ratio_is_one_of_six(app_id):
    """Ray 3.2 refuses an aspect ratio outside the six its description lists."""
    assert _locations(app_id, LUMA[app_id] | {"aspect_ratio": "2:1"}) == [("aspect_ratio",)]
    _accepts(app_id, LUMA[app_id] | {"aspect_ratio": "21:9"})


@pytest.mark.req("SP-GEVANNI-165")
def test_luma_video_to_video_keyframes_hold_1_to_64():
    """Ray 3.2 video-to-video refuses no keyframes or more than 64 at keyframes."""
    app_id = "luma/agent/ray/v3.2/video-to-video"
    for count in (0, 65):
        job = LUMA[app_id] | {
            "keyframes": [f"{URL}/k.png"] * count,
            "keyframe_indexes": list(range(count)),
        }
        assert ("keyframes",) in _locations(app_id, job)
    _accepts(
        app_id,
        LUMA[app_id] | {"keyframes": [f"{URL}/k.png"] * 64, "keyframe_indexes": list(range(64))},
    )


@pytest.mark.req("SP-GEVANNI-165")
def test_luma_video_to_video_edit_strength_choices():
    """Ray 3.2 video-to-video refuses an edit_strength outside its nine choices."""
    app_id = "luma/agent/ray/v3.2/video-to-video"
    assert _locations(app_id, LUMA[app_id] | {"edit_strength": "strong"}) == [("edit_strength",)]
    _accepts(app_id, LUMA[app_id] | {"edit_strength": "reimagine_3"})


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("change", "locations"),
    [
        ({"exr_export": True}, [("exr_export",), ("hdr",)]),
        ({"hdr": True}, [("hdr",), ("resolution",)]),
        ({"hdr": True, "loop": True, "resolution": "720p"}, [("loop",), ("hdr",)]),
    ],
)
def test_luma_image_to_video_hdr_rules_name_both_fields(change, locations):
    """EXR export needs HDR, HDR needs 720p or 1080p, and HDR cannot loop."""
    app_id = "luma/agent/ray/v3.2/image-to-video"
    assert _locations(app_id, LUMA[app_id] | change) == locations
    _accepts(app_id, LUMA[app_id] | {"hdr": True, "exr_export": True, "resolution": "720p"})


@pytest.mark.req("SP-GEVANNI-165")
def test_luma_text_to_video_hdr_cannot_use_10s():
    """Ray 3.2 text-to-video names hdr and duration when HDR asks for 10s."""
    app_id = "luma/agent/ray/v3.2/text-to-video"
    job = LUMA[app_id] | {"hdr": True, "resolution": "720p"}
    assert _locations(app_id, job | {"duration": "10s"}) == [("hdr",), ("duration",)]
    _accepts(app_id, job | {"duration": "5s"})


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("app_id", "base"),
    [
        ("google/nano-banana-lite", {"prompt": "A red apple."}),
        (
            "google/nano-banana-lite/edit",
            {"prompt": "Make it red.", "image_urls": [f"{URL}/a.png"]},
        ),
    ],
)
def test_nano_banana_lite_thinking_level_is_minimal_or_high(app_id, base):
    """Nano Banana Lite refuses a thinking level other than minimal or high."""
    assert _locations(app_id, base | {"thinking_level": "low"}) == [("thinking_level",)]
    _accepts(app_id, base | {"thinking_level": "high"})


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("app_id", ["fal-ai/gemini-25-flash-image/edit", "fal-ai/nano-banana/edit"])
def test_nano_banana_edit_aspect_ratio_choices(app_id):
    """Nano Banana edit refuses an aspect ratio outside its listed choices."""
    base = {"prompt": "Make it red.", "image_urls": [f"{URL}/a.png"]}
    assert _locations(app_id, base | {"aspect_ratio": "4:1"}) == [("aspect_ratio",)]
    _accepts(app_id, base | {"aspect_ratio": "21:9"})


KLING_O3_4K = {
    "fal-ai/kling-video/o3/4k/image-to-video": {"image_url": f"{URL}/a.png"},
    "fal-ai/kling-video/o3/4k/reference-to-video": {"image_urls": [f"{URL}/a.png"]},
}


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("app_id", list(KLING_O3_4K))
@pytest.mark.parametrize(
    ("change", "location"),
    [
        ({"prompt": "A dancer.", "duration": "2"}, ("duration",)),
        ({"prompt": "A dancer.", "duration": "16"}, ("duration",)),
        ({"prompt": "A dancer.", "shot_type": "auto"}, ("shot_type",)),
        (
            {"multi_prompt": [{"prompt": "A dancer.", "duration": "16"}]},
            ("multi_prompt", 0, "duration"),
        ),
    ],
)
def test_kling_o3_4k_durations_and_shot_type_are_choices(app_id, change, location):
    """Kling O3 4K refuses durations off '3'-'15', shots off '1'-'15', unknown shot types."""
    assert location in _locations(app_id, KLING_O3_4K[app_id] | change)
    _accepts(app_id, KLING_O3_4K[app_id] | {"prompt": "A dancer.", "duration": "15"})


@pytest.mark.req("SP-GEVANNI-165")
def test_kling_o3_4k_reference_to_video_aspect_ratio_choices():
    """Kling O3 4K reference-to-video refuses an aspect ratio other than 16:9, 9:16 or 1:1."""
    app_id = "fal-ai/kling-video/o3/4k/reference-to-video"
    job = KLING_O3_4K[app_id] | {"prompt": "A dancer."}
    assert _locations(app_id, job | {"aspect_ratio": "4:3"}) == [("aspect_ratio",)]
    _accepts(app_id, job | {"aspect_ratio": "1:1"})


@pytest.mark.req("SP-GEVANNI-165")
def test_h3_max_camera_keyframe_time_is_between_0_and_1():
    """A camera keyframe time past 1 is refused at that keyframe's time."""
    keyframes = [
        {"time": 0, "azimuth": 0, "elevation": 0, "distance": 1},
        {"time": 1.5, "azimuth": 90, "elevation": 0, "distance": 1},
    ]
    job = {
        "prompt_expansion_mode": "balanced",
        "image_url": f"{URL}/a.png",
        "camera_trajectory": keyframes,
    }
    app_id = "minimax/h3-max/camera-controls"
    assert ("camera_trajectory", 1, "time") in _locations(app_id, job)
    keyframes[1]["time"] = 1
    _accepts(app_id, job)


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("app_id", "base"),
    [
        (
            "fal-ai/vidu/q3/reference-to-video/mix",
            {"prompt": "A dancer.", "reference_image_urls": [f"{URL}/a.png"]},
        ),
        ("fal-ai/vidu/q3/text-to-video/turbo", {"prompt": "A dancer."}),
    ],
)
def test_vidu_q3_resolution_choices(app_id, base):
    """Vidu Q3 refuses a resolution other than 360p, 540p, 720p or 1080p."""
    assert _locations(app_id, base | {"resolution": "4k"}) == [("resolution",)]
    _accepts(app_id, base | {"resolution": "360p"})


H3_AUDIO = {
    "minimax/h3-max-turbo/image-to-video": {"image_url": f"{URL}/a.png"},
    "minimax/h3-max-turbo/reference-to-video": {"reference_image_urls": [f"{URL}/r.png"]},
    "minimax/h3-max-turbo/text-to-video": {},
    "minimax/h3-max/image-to-video": {"image_url": f"{URL}/a.png"},
    "minimax/h3-max/reference-to-video": {"reference_image_urls": [f"{URL}/r.png"]},
    "minimax/h3-max/text-to-video": {},
    "minimax/h3/image-to-video": {"image_url": f"{URL}/a.png"},
    "minimax/h3/image-to-video/lora": {"image_url": f"{URL}/a.png"},
    "minimax/h3/reference-to-video": {"reference_image_urls": [f"{URL}/r.png"]},
    "minimax/h3/reference-to-video/lora": {"reference_image_urls": [f"{URL}/r.png"]},
    "minimax/h3/text-to-video": {},
    "minimax/h3/text-to-video/lora": {},
}


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("app_id", list(H3_AUDIO))
def test_minimax_target_audio_url_is_not_empty(app_id):
    """MiniMax H3 declares a non-empty target_audio_url and refuses an empty one at that field."""
    prop = FAL.model_for(app_id).model_json_schema()["properties"]["target_audio_url"]
    assert {member.get("minLength") for member in prop.get("anyOf", [prop])} >= {1}
    base = {"prompt": "A dancer.", "prompt_expansion_mode": "balanced"} | H3_AUDIO[app_id]
    if app_id.endswith("/lora"):
        base["loras"] = [{"path": f"{URL}/lora.safetensors"}]
    assert ("target_audio_url",) in _locations(app_id, base | {"target_audio_url": ""})
    _accepts(app_id, base)


@pytest.mark.req("SP-GEVANNI-165")
def test_pixverse_v6_transition_thinking_type_choices():
    """PixVerse V6 transition refuses a thinking type other than enabled, disabled or auto."""
    app_id = "fal-ai/pixverse/v6/transition"
    base = {
        "prompt": "A flower opens.",
        "first_image_url": f"{URL}/a.png",
        "end_image_url": f"{URL}/b.png",
    }
    assert _locations(app_id, base | {"thinking_type": "on"}) == [("thinking_type",)]
    _accepts(app_id, base | {"thinking_type": "auto"})


GPT_TEXT = [
    "openai/gpt-image-2.5/flare/text-to-image",
    "openai/gpt-image-2.5/sunburst/text-to-image",
    "openai/gpt-image-2.6/flare/text-to-image",
    "openai/gpt-image-2.6/sunburst/text-to-image",
]


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("app_id", GPT_TEXT)
@pytest.mark.parametrize(
    ("size", "stated"),
    [
        ({"width": 512, "height": 512}, "between 655360 and 8294400 pixels"),
        ({"width": 3840, "height": 1024}, "within 1:3 and 3:1"),
    ],
)
def test_gpt_image_text_sizes_keep_the_stated_area_and_ratio(app_id, size, stated):
    """GPT Image 2.5 and 2.6 name width and height for a size outside the stated area or ratio."""
    issues = _issues(app_id, {"prompt": "A red apple.", "image_size": size})
    assert [issue.location for issue in issues] == [
        ("image_size", "width"),
        ("image_size", "height"),
    ]
    assert stated in issues[0].message
    _accepts(app_id, {"prompt": "A red apple.", "image_size": {"width": 1024, "height": 1024}})


@pytest.mark.req("SP-GEVANNI-165")
def test_mureka_track_end_must_follow_start():
    """A track whose generate_end is not after generate_start names both fields."""
    app_id = "mureka/v8/generate/track"
    base = {"prompt": "Warm strings.", "generate_type": "Strings", "song_id": "song-1"}
    issues = _issues(app_id, base | {"generate_start": 10, "generate_end": 10})
    assert [issue.location for issue in issues] == [("generate_start",), ("generate_end",)]
    assert issues[0].message.startswith("generate_end must be greater than generate_start")
    _accepts(app_id, base | {"generate_start": 10, "generate_end": 11})


@pytest.mark.req("SP-GEVANNI-165")
def test_mureka_track_missing_start_explains_how_to_fix_a_zero_end():
    """A zero end needs to increase before any nonnegative start can be used."""
    app_id = "mureka/v8/generate/track"
    base = {"prompt": "Warm strings.", "generate_type": "Strings", "song_id": "song-1"}
    issues = _issues(app_id, base | {"generate_end": 0})

    assert [issue.location for issue in issues] == [("generate_end",), ("generate_start",)]
    (message,) = {issue.message for issue in issues}
    assert "nonnegative generate_start below generate_end" in message
    assert "raise generate_end if it is zero" in message
    assert "leave generate_end empty" in message
    _accepts(app_id, base | {"generate_start": 0, "generate_end": 1})
    _accepts(app_id, base)
