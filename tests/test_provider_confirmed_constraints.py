"""Constraints and job parameters checked directly against provider APIs.

The fal cases reproduce HTTP 422 responses from 2026-12-10. Each test docstring records
the provider response and verification date. gevanni refuses invalid inputs before sending: a
constraint one field's JSON Schema can state is declared, and a constraint over several fields
is a rule reported on every field it concerns with the fix.
"""

import pytest
from pydantic import ValidationError

from gevanni.core import Job, Session, ValidationIssue, default_registry, validation_error

FAL = {provider.name: provider for provider in default_registry().all()}["fal"]
HIGGS = {provider.name: provider for provider in default_registry().all()}["higgs"]
URL = "https://example.com/media"
H3 = [
    "minimax/h3/image-to-video",
    "minimax/h3/image-to-video/lora",
    "minimax/h3/reference-to-video",
    "minimax/h3/reference-to-video/lora",
    "minimax/h3/text-to-video",
    "minimax/h3/text-to-video/lora",
]
H3_MAX = [
    "minimax/h3-max/camera-controls",
    "minimax/h3-max/image-to-video",
    "minimax/h3-max/reference-to-video",
    "minimax/h3-max/text-to-video",
    "minimax/h3-max-turbo/image-to-video",
    "minimax/h3-max-turbo/reference-to-video",
    "minimax/h3-max-turbo/text-to-video",
]


def _issues(app_id: str, parameters: dict) -> tuple[ValidationIssue, ...]:
    with pytest.raises(ValidationError) as caught:
        FAL.validate(Job(app_id=app_id, parameters=parameters))
    return validation_error(caught.value).issues


def _modes(app_id: str) -> list:
    schema = FAL.model_for(app_id).model_json_schema()["properties"]["prompt_expansion_mode"]
    members = schema.get("anyOf", [schema])
    return sorted(value for member in members for value in member.get("enum", []))


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("app_id", H3)
def test_h3_declares_the_prompt_expansion_modes_the_backend_accepts(app_id):
    """MiniMax H3 declares the four modes fal's backend listed in its 422 on 2026-12-10."""
    assert _modes(app_id) == ["balanced", "disabled", "fast", "quality"]


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("app_id", H3_MAX)
def test_h3_max_declares_the_prompt_expansion_modes_the_backend_accepts(app_id):
    """MiniMax H3 Max declares the five modes fal's backend listed in its 422 on 2026-12-10."""
    assert _modes(app_id) == ["balanced", "disabled", "fast", "perl", "quality"]


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    "app_id",
    [
        "openai/gpt-image-2.6/flare/text-to-image",
        "openai/gpt-image-2.6/sunburst/text-to-image",
        "openai/gpt-image-2.6/flare/edit",
        "openai/gpt-image-2.6/sunburst/edit",
    ],
)
def test_gpt_image_26_compression_needs_jpeg_or_webp(app_id):
    """GPT Image 2.6 names both fields for a compressed PNG, as fal's 422 did (2026-12-10)."""
    parameters = {"prompt": "A red apple.", "output_compression": 80}
    if app_id.endswith("/edit"):
        parameters["image_urls"] = [f"{URL}/a.png"]
    issues = _issues(app_id, parameters)
    assert [issue.location for issue in issues] == [("output_compression",), ("output_format",)]
    FAL.validate(Job(app_id=app_id, parameters=parameters | {"output_format": "jpeg"}))


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("end_image_url", f"{URL}/end.png"),
        ("keyframes", [{"image_url": f"{URL}/k.png", "timestamp": 0.5}]),
    ],
)
def test_grok_lite_refuses_the_anchors_only_grok_15_supports(field, value):
    """Grok 1.5 Lite refuses end_image_url and keyframes, as fal's 422 did for each.

    Called directly on 2026-12-10: end_image_url alone was refused (probe 3), and keyframes
    alone was refused with "`keyframes` is only supported by Grok Imagine Video 1.5." (probe 27).
    """
    parameters = {"prompt": "The scene changes.", "image_url": f"{URL}/a.png", field: value}
    (issue,) = _issues("xai/grok-imagine-video/v1.5/lite/image-to-video", parameters)
    assert issue.location == (field,)
    assert issue.message == (
        f"{field} is not supported by Grok Imagine Video 1.5 Lite. Leave {field} empty, "
        "or use xai/grok-imagine-video/v1.5/image-to-video."
    )
    FAL.validate(Job(app_id="xai/grok-imagine-video/v1.5/image-to-video", parameters=parameters))


R2V = "minimax/h3-max/reference-to-video"
R2V_BASE = {"prompt": "The scene changes.", "prompt_expansion_mode": "balanced"}


@pytest.mark.req("SP-GEVANNI-165")
def test_h3_max_reference_to_video_needs_a_reference():
    """H3 Max reference-to-video names the four reference fields when none has a value.

    fal's backend refused such a job with a 422 on 2026-12-10, also when image_url and
    middle_image_url had values.
    """
    issues = _issues(R2V, R2V_BASE | {"image_url": f"{URL}/a.png"})
    assert [issue.location for issue in issues] == [
        ("reference_image_urls",),
        ("reference_video_urls",),
        ("reference_audio_urls",),
        ("reference_conditions",),
    ]
    FAL.validate(Job(app_id=R2V, parameters=R2V_BASE | {"reference_image_urls": [f"{URL}/r.png"]}))


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(("time", "accepted"), [(7, False), (5, False), (4.9, True), (0.01, False)])
def test_h3_max_middle_frame_time_must_round_inside_the_duration(time, accepted):
    """The middle time rounds to a 24 fps frame strictly inside duration (fal's 422, 2026-12-10)."""
    parameters = R2V_BASE | {
        "reference_image_urls": [f"{URL}/r.png"],
        "image_url": f"{URL}/a.png",
        "end_image_url": f"{URL}/b.png",
        "middle_image_url": f"{URL}/c.png",
        "duration": 5,
        "middle_frame_time": time,
    }
    if accepted:
        FAL.validate(Job(app_id=R2V, parameters=parameters))
        return
    issues = _issues(R2V, parameters)
    assert [issue.location for issue in issues] == [("middle_frame_time",), ("duration",)]
    assert issues[0].message.startswith(f"middle_frame_time {time:g} rounds to frame")


def _size_schema(app_id: str, name: str) -> dict:
    return FAL.model_for(app_id).model_json_schema()["$defs"][name]["properties"]


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("app_id", ["ideogram/v4.6", "ideogram/v4.6/edit"])
def test_ideogram_46_declares_the_sizes_the_backend_accepts(app_id):
    """Ideogram 4.6 declares sides of 256-4096 px in steps of 32, as fal's 422 said (2026-12-10)."""
    for side in ("width", "height"):
        prop = _size_schema(app_id, "IdeogramV46ImageSize")[side]
        assert (prop["minimum"], prop["maximum"], prop["multipleOf"]) == (256, 4096, 32)


@pytest.mark.req("SP-GEVANNI-165")
def test_ideogram_46_refuses_an_aspect_ratio_past_6_to_1():
    """Ideogram 4.6 names width and height for a ratio past 6:1, as fal's 422 did (2026-12-10)."""
    issues = _issues(
        "ideogram/v4.6", {"prompt": "A tall poster.", "image_size": {"width": 256, "height": 1600}}
    )
    assert [issue.location for issue in issues] == [
        ("image_size", "width"),
        ("image_size", "height"),
    ]
    assert issues[0].message.startswith(
        "image_size.width and image_size.height give an aspect ratio of 4:25"
    )
    FAL.validate(
        Job(
            app_id="ideogram/v4.6",
            parameters={"prompt": "A poster.", "image_size": {"width": 256, "height": 1536}},
        )
    )


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    "app_id",
    [
        "microsoft/mai-image-2.7/text-to-image",
        "microsoft/mai-image-2.7/flash/text-to-image",
        "microsoft/mai-image-2.7/edit",
        "microsoft/mai-image-2.7/flash/edit",
    ],
)
def test_mai_declares_sides_of_at_least_768(app_id):
    """MAI 2.7 declares each side at least 768 px, as fal's 422 said (2026-12-10)."""
    for side in ("width", "height"):
        prop = _size_schema(app_id, "MaiImage27ImageSize")[side]
        assert prop["minimum"] == 768
        assert prop["default"] >= 768


BOX = {"x_min": 0.1, "y_min": 0.1, "x_max": 0.5, "y_max": 0.5}


@pytest.mark.req("SP-GEVANNI-165")
def test_meshy_v6_lite_retexture_declares_only_2k_textures():
    """Meshy 6 Lite retexture takes only 2k textures; fal's 422 refused 4k (2026-12-10)."""
    schema = FAL.model_for("meshy/v6-lite/retexture").model_json_schema()["properties"]
    assert schema["texture_resolution"].get(
        "enum", [schema["texture_resolution"].get("const")]
    ) == ["2k"]


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    "app_id", ["blackforestlabs/flux-3/edit-image", "blackforestlabs/flux-3/klein/edit-image"]
)
def test_flux_layout_box_refuses_the_reference_fields(app_id):
    """A layout box with source_box names both fields, as fal's 422 did (2026-12-10)."""
    layout = {"description": "fox", "box": BOX, "source_box": BOX, "source_image_index": 0}
    issues = _issues(
        app_id, {"prompt": "Move it.", "image_urls": [f"{URL}/a.png"], "bounding_boxes": [layout]}
    )
    assert [issue.location for issue in issues] == [
        ("bounding_boxes", 0, "box"),
        ("bounding_boxes", 0, "source_image_index"),
    ]


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    "app_id", ["fal-ai/nano-banana-2/edit", "fal-ai/gemini-3.1-flash-image-preview/edit"]
)
def test_nano_banana_2_edit_declares_at_most_14_images(app_id):
    """Nano Banana 2 edit takes at most 14 image URLs; fal's 422 refused 15 (2026-12-10)."""
    schema = FAL.model_for(app_id).model_json_schema()["properties"]["image_urls"]
    assert schema["maxItems"] == 14


@pytest.mark.req("SP-GEVANNI-165")
def test_hyper3d_lowpoly_needs_one_label_per_image():
    """Hyper3D lowpoly names both lists for a label count that differs (fal's 422, 2026-12-10)."""
    issues = _issues(
        "hyper3d/lowpoly/image-to-3d",
        {"image_urls": [f"{URL}/a.png", f"{URL}/b.png"], "image_labels": ["F"]},
    )
    assert [issue.location for issue in issues] == [("image_labels",), ("image_urls",)]


ACCEPTED = [
    # Jobs fal's backend accepted on 2026-12-10, though a clue suggested otherwise.
    (
        "minimax/h3-max/reference-to-video",
        R2V_BASE
        | {
            "reference_image_urls": [f"{URL}/r.png"],
            "image_url": f"{URL}/a.png",
            "end_image_url": f"{URL}/b.png",
            "middle_image_url": f"{URL}/c.png",
            "duration": 14.6,
            "middle_frame_time": 14.2,
        },
    ),
    (
        "bytedance/seedream/v5/lite/text-to-image",
        {"prompt": "A red apple.", "image_size": {"width": 1024, "height": 1024}},
    ),
    (
        "fal-ai/gemini-tts",
        {
            "prompt": "Hello there.",
            "speakers": [
                {"speaker_id": "Zed", "voice": "Achernar"},
                {"speaker_id": "Amy", "voice": "Achird"},
            ],
        },
    ),
    (
        "topaz/upscale/image/precision",
        {"image_url": f"{URL}/a.png", "model": "CGI", "fix_compression": 0.5},
    ),
    (
        "krea/v3/text-to-image",
        {"prompt": "A red apple.", "image_size": {"width": 1000, "height": 1000}},
    ),
    (
        "minimax/h3-max/insert-video",
        {
            "prompt": "A bird.",
            "video_url": f"{URL}/v.mp4",
            "start_time": 1.625,
            "resume_time": 2.0,
            "resolution": "480p",
        },
    ),
]


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(("app_id", "parameters"), ACCEPTED)
def test_jobs_the_backend_accepted_stay_accepted(app_id, parameters):
    """gevanni accepts what fal's backend accepted when called directly (2026-12-10)."""
    FAL.validate(Job(app_id=app_id, parameters=parameters))


@pytest.mark.req("SP-GEVANNI-165")
def test_idol_takes_the_splat_glb_switch_fal_openapi_publishes():
    """Idol takes enable_splat_glb, which fal's OpenAPI publishes (taken 2026-12-10)."""
    prop = FAL.model_for("speridlabs/idol").model_json_schema()["properties"]["enable_splat_glb"]
    assert (prop["type"], prop["default"]) == ("boolean", False)
    FAL.validate(
        Job(
            app_id="speridlabs/idol",
            parameters={"image_url": f"{URL}/a.png", "enable_splat_glb": True},
        )
    )


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("preset", "size"),
    [("square", "512x512"), ("portrait_16_9", "576x1024"), ("landscape_16_9", "1024x576")],
)
def test_h3_image_refuses_presets_below_its_area(preset, size):
    """Presets below the area are refused; fal's 422 said "Got <size>" for each (2026-12-10)."""
    issues = _issues(
        "minimax/h3-image/text-to-image", {"prompt": "A red apple.", "image_size": preset}
    )
    assert [issue.location for issue in issues] == [("image_size",)]
    assert issues[0].message.startswith(f'image_size "{preset}" is {size} pixels')


@pytest.mark.req("SP-GEVANNI-165")
def test_h3_image_accepts_the_square_hd_preset():
    """fal's backend accepted square_hd and returned a 1024x1024 image (2026-12-10)."""
    FAL.validate(
        Job(
            app_id="minimax/h3-image/text-to-image",
            parameters={"prompt": "A red apple.", "image_size": "square_hd"},
        )
    )


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    "app_id", ["fal-ai/nano-banana-2/edit", "fal-ai/gemini-3.1-flash-image-preview/edit"]
)
def test_nano_banana_2_edit_counts_context_images_toward_14(app_id):
    """14 image URLs and a context image are refused; fal's 422 allowed 14 in all (2026-12-10)."""
    parameters = {
        "prompt": "Combine these.",
        "image_urls": [f"{URL}/a.png"] * 14,
        "context": [{"type": "image", "image_url": f"{URL}/b.png"}],
    }
    issues = _issues(app_id, parameters)
    assert [issue.location for issue in issues] == [("image_urls",), ("context",), ("history",)]
    assert "15 images" in issues[0].message and "at most 14" in issues[0].message
    FAL.validate(Job(app_id=app_id, parameters=parameters | {"image_urls": [f"{URL}/a.png"] * 13}))


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    "app_id",
    [
        "fal-ai/kling-video/v3/standard/text-to-video",
        "fal-ai/kling-video/v3/pro/text-to-video",
        "fal-ai/kling-video/v3/4k/text-to-video",
    ],
)
def test_kling_v3_text_to_video_refuses_prompt_with_multi_prompt(app_id):
    """prompt and multi_prompt together name both fields, as fal's backend refused the pair.

    Called directly on 2026-12-10 (probe 30, v3 standard): HTTP 422 "'prompt' and
    'multi_prompt' cannot both be provided. Choose one." The OpenAPI line that multi_prompt
    "overrides the single prompt" does not describe the backend.
    """
    shots = [{"prompt": "A cat walks across a room.", "duration": "3"}]
    issues = _issues(app_id, {"prompt": "A cat.", "multi_prompt": shots, "duration": "3"})
    assert [issue.location for issue in issues] == [("prompt",), ("multi_prompt",)]


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("app_id", "lowest"), [("fal-ai/sam-3-1/video", 0.1), ("fal-ai/sam-3-1/video-rle", 0.01)]
)
def test_sam_31_video_threshold_keeps_the_schema_lower_bound(app_id, lowest):
    """detection_threshold below the schema's bound is refused, though a description says 0.0.

    Called directly on 2026-12-10 (probes 31 and 32): detection_threshold 0.0 was refused with
    HTTP 422 "Input should be greater than or equal to 0.1" (video) and "... 0.01" (video-rle).
    """
    base = {"video_url": f"{URL}/v.mp4", "prompt": "person"}
    issues = _issues(app_id, base | {"detection_threshold": 0.0})
    assert [issue.location for issue in issues] == [("detection_threshold",)]
    FAL.validate(Job(app_id=app_id, parameters=base | {"detection_threshold": lowest}))


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("app_id", ["fal-ai/motion-to-code/glsl", "fal-ai/motion-to-code/gsap"])
def test_motion_to_code_takes_one_reference_and_something_to_build(app_id):
    """A video with an image, or no prompt, video or image, is refused as fal's backend did.

    Called directly on 2026-12-10 (probes 40 and 41, glsl): HTTP 422 "Give a video or an
    image, not both." at image_url, and "Give a prompt, a video or an image." at prompt.
    gsap shares the input schema and descriptions, so it was not sent.
    """
    both = {"video_url": f"{URL}/v.mp4", "image_url": f"{URL}/a.png"}
    assert [issue.location for issue in _issues(app_id, both)] == [("video_url",), ("image_url",)]
    none = [issue.location for issue in _issues(app_id, {"refine_rounds": 0})]
    assert none == [("prompt",), ("video_url",), ("image_url",)]


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("app_id", "parameters", "locations"),
    [
        (
            "fal-ai/kling-video/o3/standard/reference-to-video",
            {"prompt": "@Image2 walks.", "image_urls": [f"{URL}/a.png"]},
            [("prompt",), ("image_urls",)],
        ),
        (
            "fal-ai/kling-video/o3/4k/reference-to-video",
            {"prompt": "@Image2 walks.", "image_urls": [f"{URL}/a.png"]},
            [("prompt",), ("image_urls",)],
        ),
        (
            "fal-ai/kling-video/o3/standard/reference-to-video",
            {
                "prompt": "@Element1 waves at @Image1.",
                "elements": [{"frontal_image_url": f"{URL}/f.png"}],
            },
            [("prompt",), ("image_urls",)],
        ),
        (
            "fal-ai/kling-video/o3/standard/video-to-video/edit",
            {
                "prompt": "Make @Image2 red.",
                "video_url": f"{URL}/v.mp4",
                "image_urls": [f"{URL}/a.png"],
            },
            [("prompt",), ("image_urls",)],
        ),
        (
            "fal-ai/kling-video/v3/standard/image-to-video",
            {
                "prompt": "@Element2 waves.",
                "start_image_url": f"{URL}/s.png",
                "elements": [{"frontal_image_url": f"{URL}/f.png"}],
            },
            [("prompt",), ("elements",)],
        ),
    ],
)
def test_kling_prompt_references_past_the_given_entries_are_refused(app_id, parameters, locations):
    """A prompt tag past the entries given names the prompt and the list, as fal's backend did.

    Called directly on 2026-12-10: HTTP 422 "Invalid reference index 2 for image. Only 1
    images provided." (probes 42, o3 reference-to-video, and 44, o3 video-to-video edit),
    "Invalid reference index 1 for image. Only 0 images provided." (probe 59) and "Invalid
    reference index 2 for element. Only 1 elements provided." (probe 58, v3 image-to-video).
    """
    issues = _issues(app_id, parameters)
    assert [issue.location for issue in issues] == locations


@pytest.mark.req("SP-GEVANNI-165")
def test_kling_v3_image_to_video_accepts_element_tags_without_elements():
    """Kling V3 takes @Element1 when no elements are given, as fal's backend did.

    Called directly on 2026-12-10 (probe 43): a job with prompt "@Element1 waves." and no
    elements returned HTTP 200 with a video.
    """
    FAL.validate(
        Job(
            app_id="fal-ai/kling-video/v3/standard/image-to-video",
            parameters={"prompt": "@Element1 waves.", "start_image_url": f"{URL}/s.png"},
        )
    )


@pytest.mark.req("SP-GEVANNI-165")
def test_topaz_video_softness_needs_starlight_precise_26():
    """softness with another model names softness and model, as fal's backend refused it.

    Called directly on 2026-12-10 (probe 36): model "Starlight Fast 2" with softness 2 was
    refused with HTTP 422 "softness is only supported by Starlight Precise 2.6."
    """
    base = {"video_url": f"{URL}/v.mp4", "softness": 2}
    issues = _issues("topaz/upscale/video/generative", base | {"model": "Starlight Fast 2"})
    assert [issue.location for issue in issues] == [("softness",), ("model",)]
    assert issues[0].message == (
        'softness works only when model is "Starlight Precise 2.6". '
        'Leave softness empty, or set model to "Starlight Precise 2.6".'
    )
    FAL.validate(Job(app_id="topaz/upscale/video/generative", parameters=base))


GPT_EDITS = [
    "openai/gpt-image-2/edit",
    "openai/gpt-image-2.5/flare/edit",
    "openai/gpt-image-2.5/sunburst/edit",
    "openai/gpt-image-2.6/flare/edit",
    "openai/gpt-image-2.6/sunburst/edit",
]


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("app_id", GPT_EDITS)
def test_gpt_image_edit_refuses_only_a_ratio_past_3_to_1(app_id):
    """An edit size past 3:1 names width and height; other sizes fal's backend took pass.

    Called directly on 2026-12-10: 6008x1500 was refused with HTTP 422 "Requested image_size
    aspect ratio 4.01:1 exceeds the maximum supported 3:1." (probes 37-39), while 3856x2000,
    1000x1000, 3072x3072 and 512x512 each returned HTTP 200 with an image on GPT Image 2,
    2.5 Flare and 2.6 Flare edit (probes 46-57). Sunburst shares Flare's input schema.
    """
    base = {"prompt": "Make the sky blue.", "image_urls": [f"{URL}/a.png"]}
    issues = _issues(app_id, base | {"image_size": {"width": 6008, "height": 1500}})
    assert [issue.location for issue in issues] == [
        ("image_size", "width"),
        ("image_size", "height"),
    ]
    assert "within 1:3 and 3:1" in issues[0].message
    for width, height in ((3856, 2000), (1000, 1000), (3072, 3072), (512, 512)):
        size = {"width": width, "height": height}
        FAL.validate(Job(app_id=app_id, parameters=base | {"image_size": size}))


ACCEPTED_LATER = [
    # Jobs fal's backend accepted when called directly on 2026-12-10, though a clue said otherwise.
    (
        # Probe 28: the page gives regions[].x and y a maximum of 0; 0.5 returned an image.
        "krea/v3/edit",
        {
            "image_urls": [f"{URL}/a.png"],
            "reasoning_level": "high",
            "regions": [
                {"image_idx": 0, "x": 0.5, "y": 0.5, "width": 0.25, "height": 0.25, "note": "Red."}
            ],
        },
    ),
    (
        # Probe 45: the page gives placement.x and y a maximum of 0; 0.5 returned a video.
        "lightricks/ltx-2.5/reframe",
        {"video_url": f"{URL}/v.mp4", "placement": {"x": 0.5, "y": 0.5, "width": 0.25}},
    ),
    (
        # Probe 33: "Applies to Bloom 2 only" fields with model Bloom returned an image.
        "topaz/upscale/image/creative",
        {
            "image_url": f"{URL}/a.png",
            "model": "Bloom",
            "autoprompt": True,
            "creativity": 3,
            "color_preservation": True,
        },
    ),
    (
        # Probe 34: fields that apply to Redefine, Recovery V2, Wonder 3 or Wonder 3.5 only,
        # sent with model Standard MAX, returned an image.
        "topaz/upscale/image/generative",
        {
            "image_url": f"{URL}/a.png",
            "model": "Standard MAX",
            "autoprompt": True,
            "creativity": 3,
            "texture": 3,
            "prompt": "A sharp photo.",
            "sharpen": 0.5,
            "denoise": 0.5,
            "detail": 0.5,
            "enhancement_strength": "low",
            "subject_detection": "Foreground",
        },
    ),
    (
        # Probe 35: strength, which "Applies to Text Refine model only", with model Standard V2
        # returned an image.
        "topaz/upscale/image/precision",
        {"image_url": f"{URL}/a.png", "model": "Standard V2", "strength": 0.5},
    ),
]


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(("app_id", "parameters"), ACCEPTED_LATER)
def test_later_jobs_the_backend_accepted_stay_accepted(app_id, parameters):
    """gevanni accepts what fal's backend accepted when called directly on 2026-12-10.

    Each case returned HTTP 200: an image for Krea 3 edit regions at x and y 0.5, though the
    page gives them a maximum of 0 (probe 28); a video for an LTX reframe placement at x and y
    0.5, though the page gives a maximum of 0 (probe 45); an image for the Topaz fields that
    "apply to" one model only, sent with another model (probes 33, 34 and 35).
    """
    FAL.validate(Job(app_id=app_id, parameters=parameters))


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    "app_id", ["fal-ai/nano-banana-2/edit", "fal-ai/gemini-3.1-flash-image-preview/edit"]
)
def test_nano_banana_2_edit_counts_history_images_toward_14(app_id):
    """14 image URLs and a history image are refused, as fal's backend counted history.

    Called directly on 2026-12-10 (probe 62, nano-banana-2/edit): HTTP 422 at history[0].parts[0]
    "At most 14 total image references are allowed across history, context and image_urls."
    """
    history = [{"role": "user", "parts": [{"type": "image", "image_url": f"{URL}/h.png"}]}]
    parameters = {
        "prompt": "Combine these.",
        "image_urls": [f"{URL}/a.png"] * 14,
        "history": history,
    }
    issues = _issues(app_id, parameters)
    assert [issue.location for issue in issues] == [("image_urls",), ("context",), ("history",)]
    assert "15 images" in issues[0].message
    FAL.validate(Job(app_id=app_id, parameters=parameters | {"image_urls": [f"{URL}/a.png"] * 13}))


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-207")
@pytest.mark.parametrize("family", ("wan-3.0", "wan-3.0-prime"))
def test_higgsfield_wan_3_reference_accepts_prompt_extension(family):
    """On 2026-12-18, both endpoints queued prompt_extend=true with HTTP 200."""
    session = Session("higgs")
    app_id = f"alibaba/{family}/reference-to-video"
    parameters = {"prompt": "A paper boat drifts slowly across a still blue pond."}
    session.validate(Job(app_id=app_id, parameters=parameters | {"prompt_extend": True}))
    schema = session.provider_type.models[app_id].parameter_schema()
    assert schema["properties"]["prompt_extend"]["type"] == "boolean"
    assert schema["properties"]["prompt_extend"]["default"] is False


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("family", ("wan-3.0", "wan-3.0-prime"))
def test_higgsfield_wan_3_reference_accepts_both_document_and_page(family):
    """On 2026-12-18, both reference endpoints returned HTTP 200 and queued with both URLs."""
    Session("higgs").validate(
        Job(
            app_id=f"alibaba/{family}/reference-to-video",
            parameters={
                "prompt": "A paper boat drifts slowly across a still blue pond.",
                "file_url": "https://raw.githubusercontent.com/github/docs/main/README.md",
                "link_url": "https://example.com/",
            },
        )
    )


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("ratio", ["3:1", "1:3"])
def test_higgsfield_ads_rejects_aspect_ratios_outside_the_live_enum(ratio):
    """On 2026-12-18, Ads Studio replied HTTP 400 for both ratios, listing 12 choices."""
    job = Job(
        app_id="higgsfield/ads-studio/v1.0", parameters={"prompt": "Tea ad.", "aspect_ratio": ratio}
    )
    with pytest.raises(ValidationError) as caught:
        HIGGS.validate(job)
    assert [issue.location for issue in validation_error(caught.value).issues] == [
        ("aspect_ratio",)
    ]


@pytest.mark.req("SP-GEVANNI-165")
def test_higgsfield_soul_standard_accepts_reference_fields_and_null_seed():
    """On 2026-12-18, 01a2883c-636e-7b65-a2d2-48dead2b10c7 completed with these input fields."""
    HIGGS.validate(
        Job(
            app_id="higgsfield-ai/soul/standard",
            parameters={
                "prompt": "An editorial still life.",
                "seed": None,
                "custom_reference_id": None,
                "custom_reference_strength": 0.5,
                "image_reference_url": f"{URL}/teapot.png",
            },
        )
    )


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-207")
@pytest.mark.parametrize(
    ("mode", "media"),
    [
        ("text-to-video", {}),
        ("image-to-video", {"image_url": URL}),
        ("reference-to-video", {"image_urls": [URL]}),
        ("video-edit", {"video_url": URL}),
        ("video-extend", {"video_url": URL}),
    ],
)
def test_higgsfield_seedance_25_accepts_draft_and_4k_independently(mode, media):
    """On 2026-12-18 Higgsfield accepted each option separately with HTTP 200.

    All ten jobs below reached completed and each returned a video.

    Mode                  draft request ID                      4k request ID
    text-to-video         01a28840-8ecc-7cc6-b4fd-ec6b2c34a07f  01a2883c-b993-76f3-ada5-2c72e1c2cf00
    image-to-video        01a2883c-b97f-77c5-b371-1e4f22fe7251  01a2883c-bb2f-7466-ae92-f2c9c3896bdb
    reference-to-video    01a2883d-a627-7de0-b45e-3747bbb29d1d  01a2883e-7270-76a2-9b31-786f23b305d6
    video-edit            01a2883e-b3c4-71d8-a435-d6720edbb54e  01a2883e-f504-7fcf-9afe-728012272aad
    video-extend          01a2883f-a2dc-763c-b508-d6d8e8866ed1  01a28840-91bc-736d-ab65-e8256345ec25
    """
    provider = {provider.name: provider for provider in default_registry().all()}["higgs"]
    app_id = f"bytedance/seedance-2.5/{mode}"
    base = {"prompt": "A white square moves.", **media}
    fields = provider.model_for(app_id).parameter_schema()["properties"]
    assert fields["draft"]["type"] == "boolean"
    assert fields["draft"]["default"] is False
    assert fields["resolution"]["enum"] == ["480p", "720p", "1080p", "4k"]
    assert fields["resolution"]["default"] == "720p"
    for option in ({"draft": True}, {"resolution": "4k"}):
        parameters = provider.validate(Job(app_id=app_id, parameters=base | option))
        assert parameters.model_dump(exclude_unset=True) == base | option


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    "field,app_id",
    [
        ("seed", "higgsfield-ai/soul/v2/standard"),
        ("style_id", "higgsfield-ai/soul/standard"),
    ],
)
def test_higgsfield_soul_rejects_live_non_nullable_fields(field, app_id):
    """On 2026-12-18, Soul V2 null seed returned HTTP 400 with an integer type error.

    Soul Standard null style_id returned HTTP 422 with a uuid_type error.
    """
    job = Job(app_id=app_id, parameters={"prompt": "A studio photo.", field: None})
    with pytest.raises(ValidationError) as caught:
        HIGGS.validate(job)
    assert [issue.location for issue in validation_error(caught.value).issues] == [(field,)]


@pytest.mark.req("SP-GEVANNI-165")
def test_higgsfield_soul_v2_accepts_style_strength_and_defaults_to_four_by_three():
    """On 2026-12-18, SOUL V2 produced 1536×1152 with style strength set and aspect ratio omitted.

    The request with style_strength=0.75 was 01a2883c-7a42-7a40-8bdb-2097179312ee.
    """
    app_id = "higgsfield-ai/soul/v2/standard"
    HIGGS.validate(
        Job(
            app_id=app_id,
            parameters={
                "prompt": "An editorial still life.",
                "custom_reference_id": None,
                "style_strength": 0.75,
            },
        )
    )
    assert (
        HIGGS.model_for(app_id).parameter_schema()["properties"]["aspect_ratio"]["default"] == "4:3"
    )


@pytest.mark.req("SP-GEVANNI-165")
def test_higgsfield_z_image_enforces_the_generation_prompt_limit():
    """On 2026-12-18, 800 characters completed; 801 and 2500 were queued and then failed."""
    model = "z-image/turbo"
    HIGGS.validate(Job(app_id=model, parameters={"prompt": "x" * 800}))
    with pytest.raises(ValidationError) as caught:
        HIGGS.validate(Job(app_id=model, parameters={"prompt": "x" * 801}))
    assert [issue.location for issue in validation_error(caught.value).issues] == [("prompt",)]
    assert HIGGS.model_for(model).parameter_schema()["properties"]["prompt"]["maxLength"] == 800


@pytest.mark.req("SP-GEVANNI-98")
def test_higgsfield_soul_standard_defaults_to_no_prompt_enhancement():
    """On 2026-12-18, omission matched false at a fixed seed and true changed the pixels."""
    schema = HIGGS.model_for("higgsfield-ai/soul/standard").parameter_schema()
    assert schema["properties"]["enhance_prompt"]["default"] is False


@pytest.mark.req("SP-GEVANNI-98")
def test_higgsfield_soul_v2_defaults_to_prompt_enhancement():
    """On 2026-12-18, omission differed from both identical false controls at a fixed seed.

    The omitted and true requests both differed from the false controls.
    """
    schema = HIGGS.model_for("higgsfield-ai/soul/v2/standard").parameter_schema()
    assert schema["properties"]["enhance_prompt"]["default"] is True


@pytest.mark.req("SP-GEVANNI-98")
@pytest.mark.parametrize(
    ("app_id", "style_id"),
    [
        ("higgsfield-ai/soul/standard", "464ea177-8d40-4940-8d9d-b438bab269c7"),
        ("higgsfield-ai/soul/v2/standard", "3db34ab5-3439-4317-9e03-08dc30852e69"),
    ],
)
def test_higgsfield_soul_style_defaults_match_the_explicit_documented_styles(app_id, style_id):
    """On 2026-12-18, omitting style_id matched the explicit UUID at a fixed seed."""
    schema = HIGGS.model_for(app_id).parameter_schema()
    assert schema["properties"]["style_id"]["default"] == style_id
