"""Constraints that model descriptions state are refused before a job is sent.

Each case is a job that breaks one stated constraint. A constraint over several
fields, or one that JSON Schema cannot state, is a rule reported on every field
it concerns with the fix; a constraint one field's JSON Schema can state is
declared, so the field's own validation refuses it.
"""

import pytest
from pydantic import ValidationError

from gevanni.core import Job, ValidationIssue, default_registry, validation_error

PROVIDERS = {provider.name: provider for provider in default_registry().all()}
URL = "https://example.com/media"


def _issues(app_id: str, parameters: dict, provider: str = "fal") -> tuple[ValidationIssue, ...]:
    with pytest.raises(ValidationError) as caught:
        PROVIDERS[provider].validate(Job(app_id=app_id, parameters=parameters))
    return validation_error(caught.value).issues


def _accepts(app_id: str, parameters: dict, provider: str = "fal") -> None:
    PROVIDERS[provider].validate(Job(app_id=app_id, parameters=parameters))


def _rule(issues: tuple[ValidationIssue, ...], *locations: tuple[str | int, ...]) -> str:
    """The rule reports each location once, with one message for all of them."""
    assert [issue.location for issue in issues] == list(locations)
    messages = {issue.message for issue in issues}
    assert len(messages) == 1, messages
    return messages.pop()


def _camera_controls(*azimuths: float) -> dict:
    keyframes = [
        {"time": index / (len(azimuths) - 1), "azimuth": azimuth, "elevation": 0, "distance": 1}
        for index, azimuth in enumerate(azimuths)
    ]
    return {"image_url": f"{URL}/a.png", "camera_trajectory": keyframes}


@pytest.mark.req("SP-GEVANNI-165")
def test_minimax_camera_travel_beyond_32_turns_is_reported_on_the_trajectory():
    """Camera keyframes whose azimuth travels more than 32 turns name camera_trajectory."""
    app_id = "minimax/h3-max/camera-controls"
    base = {"prompt_expansion_mode": "balanced"}
    message = _rule(_issues(app_id, base | _camera_controls(0, 7200, 0)), ("camera_trajectory",))
    assert message.startswith("The azimuth in camera_trajectory travels 40 turns")
    assert "at most 32" in message
    _accepts(app_id, base | _camera_controls(0, 5760, 0))
    _accepts(app_id, base | _camera_controls(0, -5760, 0))


@pytest.mark.req("SP-GEVANNI-165")
def test_marigold_image_size_declares_multiples_of_16():
    """Marigold's custom width and height are declared as multiples of 16."""
    schema = PROVIDERS["fal"].model_for("fal-ai/marigold-v2").model_json_schema()
    size = schema["$defs"]["MarigoldV2ImageSize"]["properties"]
    for name in ("width", "height"):
        assert size[name]["multipleOf"] == 16
    for size in ({"width": 520, "height": 512}, {"width": 512, "height": 2056}):
        with pytest.raises(ValidationError):
            _accepts("fal-ai/marigold-v2", {"image_url": f"{URL}/a.png", "image_size": size})


@pytest.mark.req("SP-GEVANNI-165")
def test_marigold_image_size_beyond_sixteen_to_one_is_reported_on_width_and_height():
    """A Marigold size wider or taller than 16:1 names width and height and the bound."""
    parameters = {"image_url": f"{URL}/a.png", "image_size": {"width": 2048, "height": 112}}
    message = _rule(
        _issues("fal-ai/marigold-v2", parameters),
        ("image_size", "width"),
        ("image_size", "height"),
    )
    assert "128:7" in message and "between 1:16 and 16:1" in message
    _accepts("fal-ai/marigold-v2", parameters | {"image_size": {"width": 2048, "height": 128}})


_MESHY_V75 = {
    "meshy/v7.5/image-to-3d": {"image_url": f"{URL}/a.png"},
    "meshy/v7.5/text-to-3d": {"prompt": "A chair."},
    "meshy/v7.5/multi-image-to-3d": {"image_urls": [f"{URL}/a.png"]},
}


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("app_id", list(_MESHY_V75))
@pytest.mark.parametrize(
    ("changes", "locations", "fix"),
    [
        (
            {"enable_animation": True},
            [("enable_animation",), ("enable_rigging",)],
            "Set enable_rigging to true",
        ),
        (
            {"enable_rigging": True, "enable_animation": True, "animation_action_id": 697},
            [("animation_action_id",), ("enable_animation",)],
            "Choose an animation_action_id from 0 to 696",
        ),
    ],
)
def test_meshy_v75_animation_needs_rigging_and_a_library_id(app_id, changes, locations, fix):
    """Meshy 7.5 animation names enable_rigging or the action ID outside 0 to 696, with the fix."""
    message = _rule(_issues(app_id, _MESHY_V75[app_id] | changes), *locations)
    assert fix in message


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("app_id", list(_MESHY_V75))
@pytest.mark.parametrize(
    ("changes", "locations"),
    [
        ({"texture_prompt": "Oak."}, [("texture_model",), ("texture_prompt",)]),
        ({"enable_pbr": True}, [("texture_model",), ("enable_pbr",)]),
        (
            {"topology": "quad", "should_remesh": True},
            [("texture_model",), ("topology",), ("should_remesh",)],
        ),
    ],
)
def test_meshy_v75_n1_texture_model_refuses_its_unsupported_options(app_id, changes, locations):
    """Meshy 7.5 with the meshy-n1 texture model names the option it refuses and the fix."""
    parameters = _MESHY_V75[app_id] | {"texture_model": "meshy-n1"} | changes
    message = _rule(_issues(app_id, parameters), *locations)
    assert message.startswith('texture_model "meshy-n1" cannot use')
    _accepts(
        app_id, parameters | {"texture_prompt": None, "enable_pbr": False, "topology": "triangle"}
    )


@pytest.mark.req("SP-GEVANNI-165")
def test_meshy_v75_text_to_3d_takes_one_texture_source():
    """Meshy 7.5 text-to-3D accepts an implicit texture image in full mode."""
    app_id = "meshy/v7.5/text-to-3d"
    _accepts(app_id, {"prompt": "A chair.", "texture_model": "meshy-n1"})
    _rule(
        _issues(
            app_id,
            {"prompt": "A chair.", "texture_prompt": "Oak.", "texture_image_url": f"{URL}/a.png"},
        ),
        ("texture_prompt",),
        ("texture_image_url",),
    )
    _accepts(app_id, {"prompt": "A chair.", "mode": "preview", "texture_model": "meshy-n1"})


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("app_id", ["ideogram/v4/tiling", "ideogram/v4/tiling/lora"])
def test_ideogram_tiling_mask_requires_the_image(app_id):
    """An Ideogram tiling mask without its source image names mask_url and image_url."""
    parameters = {"prompt": "Tiles.", "mask_url": f"{URL}/mask.png"}
    if app_id.endswith("/lora"):
        parameters["loras"] = [{"path": f"{URL}/weights.safetensors"}]
    message = _rule(_issues(app_id, parameters), ("mask_url",), ("image_url",))
    assert message == (
        "mask_url requires image_url. Write a value in image_url, or leave mask_url empty."
    )


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    "app_id",
    [
        "blackforestlabs/flux-3/edit-image",
        "blackforestlabs/flux-3/klein/edit-image",
        "blackforestlabs/flux-3.1/edit-image",
    ],
)
def test_flux_layout_reference_index_beyond_the_images_is_reported_on_both_fields(app_id):
    """A layout box taken from a reference that image_urls lacks names the index and image_urls."""
    box = {"x_min": 0, "y_min": 0, "x_max": 0.5, "y_max": 0.5}
    parameters = {
        "prompt": "Move the fox.",
        "image_urls": [f"{URL}/a.png", f"{URL}/b.png"],
        "bounding_boxes": [
            {"description": "tree", "box": box},
            {"description": "fox", "source_image_index": 2, "source_box": box},
        ],
    }
    message = _rule(
        _issues(app_id, parameters),
        ("bounding_boxes", 1, "source_image_index"),
        ("image_urls",),
    )
    assert message.startswith(
        "bounding_boxes[1].source_image_index is 2, but image_urls holds 2 images"
    )
    parameters["bounding_boxes"][1]["source_image_index"] = 1
    _accepts(app_id, parameters)


@pytest.mark.req("SP-GEVANNI-165")
def test_seedream_lite_references_and_outputs_over_15_are_reported_on_both_fields():
    """Seedream 5 Lite edit names image_urls and max_images when they exceed 15 together."""
    app_id = "fal-ai/bytedance/seedream/v5/lite/edit"
    parameters = {
        "prompt": "Restyle.",
        "image_urls": [f"{URL}/{index}.png" for index in range(10)],
        "max_images": 6,
    }
    message = _rule(_issues(app_id, parameters), ("image_urls",), ("max_images",))
    assert message.startswith("The 10 references in image_urls and the 6 outputs in max_images")
    assert "at most 15" in message
    _accepts(app_id, parameters | {"max_images": 5})
    _accepts(app_id, parameters | {"sequential_image_generation": "disabled"})
    _accepts(
        app_id,
        parameters | {"image_urls": [f"{URL}/{index}.png" for index in range(14)], "max_images": 5},
    )


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    "app_id", ["sonilo/v1.1/video-to-sound-effects", "sonilo/v1.1/video-to-video-sound-effects"]
)
def test_sonilo_segments_must_start_at_0_and_meet_without_gaps(app_id):
    """Sonilo names the first start when it is not 0, and both edges of a gap or overlap."""
    base = {"video_url": f"{URL}/clip.mp4"}
    late = [{"start": 1, "end": 4, "prompt": "rain"}]
    message = _rule(_issues(app_id, base | {"segments": late}), ("segments", 0, "start"))
    assert message.startswith("segments[0].start is 1, but the first segment must start at 0.")
    gap = [{"start": 0, "end": 2, "prompt": "rain"}, {"start": 3, "end": 5, "prompt": "wind"}]
    message = _rule(
        _issues(app_id, base | {"segments": gap}),
        ("segments", 0, "end"),
        ("segments", 1, "start"),
    )
    assert message.startswith("segments[0].end is 2 and segments[1].start is 3")
    gap[1]["start"] = 2
    _accepts(app_id, base | {"segments": gap})


@pytest.mark.req("SP-GEVANNI-165")
def test_hyper3d_bone_parent_beyond_the_hierarchy_is_reported_on_the_bone():
    """A bone whose parent index names no node of hierarchy names that bone's parent."""
    app_id = "hyper3d/rigging"
    hierarchy = [{"name": "root", "parent": -1}, {"name": "spine", "parent": 2}]
    parameters = {
        "model_url": f"{URL}/body.glb",
        "bone_template": "custom",
        "hierarchy": hierarchy,
    }
    message = _rule(_issues(app_id, parameters), ("hierarchy", 1, "parent"))
    assert message.startswith("hierarchy[1].parent is 2, but hierarchy holds 2 bones")
    hierarchy[1]["parent"] = 0
    _accepts(app_id, parameters)


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    "app_id",
    ["openai/gpt-image-2", "openai/gpt-image-2/edit"],
)
def test_gpt_image_compression_with_png_is_reported_on_both_fields(app_id):
    """GPT Image 2 names output_compression and output_format when PNG is compressed."""
    parameters = {"prompt": "A lighthouse.", "output_compression": 80}
    if app_id.endswith("/edit"):
        parameters["image_urls"] = [f"{URL}/a.png"]
    message = _rule(_issues(app_id, parameters), ("output_compression",), ("output_format",))
    assert message.startswith(
        'output_compression works only when output_format is "jpeg" or "webp", but it is "png".'
    )
    _accepts(app_id, parameters | {"output_format": "webp"})
    _accepts(app_id, parameters | {"output_compression": None})


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    "app_id", ["alibaba/wan-3.0/reference-to-video", "alibaba/wan-3.0-prime/reference-to-video"]
)
@pytest.mark.parametrize("field", ["file_url", "web_url"])
def test_wan_document_and_page_inputs_need_thinking(app_id, field):
    """Wan reference-to-video names the input and enable_thinking when thinking is off."""
    parameters = {"prompt": "A tour of the product.", field: f"{URL}/brief"}
    message = _rule(_issues(app_id, parameters), (field,), ("enable_thinking",))
    assert message == (
        f"{field} requires enable_thinking to be true. "
        f"Set enable_thinking to true, or leave {field} empty."
    )
    _accepts(app_id, parameters | {"enable_thinking": True})


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("app_id", ["krea/v3/edit", "krea/v3/edit/lora"])
def test_krea_region_index_beyond_the_images_is_reported_on_both_fields(app_id):
    """A Krea region on an image that image_urls lacks names image_idx and image_urls."""
    region = {"image_idx": 0, "x": 0, "y": 0, "width": 0.5, "height": 0.5, "note": "Blue."}
    parameters = {
        "prompt": "Recolor.",
        "image_urls": [f"{URL}/a.png"],
        "reasoning_level": "high",
        "regions": [region, region | {"image_idx": 1}],
    }
    if app_id.endswith("/lora"):
        parameters["loras"] = [{"path": f"{URL}/style.safetensors"}]
    message = _rule(_issues(app_id, parameters), ("regions", 1, "image_idx"), ("image_urls",))
    assert message.startswith(
        "regions[1].image_idx is 1, but image_urls holds 1 image, counted from 0."
    )
    parameters["image_urls"].append(f"{URL}/b.png")
    _accepts(app_id, parameters)


@pytest.mark.req("SP-GEVANNI-165")
def test_index_rules_count_one_image_or_bone_in_the_singular():
    """Index rules write "1 image" and "1 bone" for a list that holds one entry."""
    box = {"x_min": 0, "y_min": 0, "x_max": 0.5, "y_max": 0.5}
    flux = {
        "prompt": "Move the fox.",
        "image_urls": [f"{URL}/a.png"],
        "bounding_boxes": [{"description": "fox", "source_image_index": 1, "source_box": box}],
    }
    (issue, _) = _issues("blackforestlabs/flux-3/edit-image", flux)
    assert "image_urls holds 1 image, counted from 0." in issue.message
    rig = {
        "model_url": f"{URL}/body.glb",
        "bone_template": "custom",
        "hierarchy": [{"name": "root", "parent": 1}],
    }
    (issue,) = _issues("hyper3d/rigging", rig)
    assert "hierarchy holds 1 bone, counted from 0." in issue.message


SIDE_DECLARATIONS = [
    # (app_id, size class, minimum, maximum, multiple_of) from the description or fal's page
    ("blackforestlabs/flux-3/klein/text-to-image", "Flux3KleinImageSize", 256, 4096, 16),
    ("minimax/h3-image/text-to-image", "MinimaxH3ImageSize", 468, 7745, None),
    ("speridlabs/iris-z/text-to-image", "IrisZImageSize", 256, 2048, 16),
    ("openai/gpt-image-2", "ImageSize", None, 3840, 16),
    ("fal-ai/marigold-v2", "MarigoldV2ImageSize", None, 2048, 16),
    ("krea/v3/text-to-image", "Krea3ImageSize", 256, 3200, None),
]


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(("app_id", "name", "low", "high", "step"), SIDE_DECLARATIONS)
def test_custom_image_sides_are_declared_as_the_description_or_page_states(
    app_id, name, low, high, step
):
    """Each side's range and step is declared, as the description or fal's page states."""
    schema = PROVIDERS["fal"].model_for(app_id).model_json_schema()["$defs"][name]["properties"]
    for side in ("width", "height"):
        prop = schema[side]
        assert (prop.get("minimum"), prop.get("maximum"), prop.get("multipleOf")) == (
            low,
            high,
            step,
        )
        size = {"width": prop["default"], "height": prop["default"]}
        _accepts(app_id, _required(app_id) | {"image_size": size})


def _required(app_id: str) -> dict:
    if app_id == "fal-ai/marigold-v2":
        return {"image_url": f"{URL}/a.png"}
    return {"prompt": "A red apple."}


AREA_RULES = [
    # (app_id, size refused, ratio in the message or None, size accepted)
    (
        "minimax/h3-image/text-to-image",
        {"width": 512, "height": 512},
        None,
        {"width": 1024, "height": 1024},
    ),
    (
        "minimax/h3-image/text-to-image",
        {"width": 3600, "height": 1000},
        "18:5",
        {"width": 3000, "height": 1000},
    ),
    (
        "bytedance/seedream/v5/pro/text-to-image",
        {"width": 2400, "height": 2400},
        None,
        {"width": 2000, "height": 2000},
    ),
    (
        "bytedance/seedream/v5.5/text-to-image",
        {"width": 3000, "height": 3000},
        None,
        {"width": 2800, "height": 2800},
    ),
    (
        "bytedance/seedream/v5.5/text-to-image",
        {"width": 6800, "height": 400},
        "17:1",
        {"width": 6400, "height": 400},
    ),
    (
        "speridlabs/iris-z/text-to-image",
        {"width": 2048, "height": 1024},
        None,
        {"width": 1280, "height": 1024},
    ),
    ("openai/gpt-image-2", {"width": 512, "height": 512}, None, {"width": 1024, "height": 1024}),
    (
        "openai/gpt-image-2",
        {"width": 3200, "height": 1024},
        "25:8",
        {"width": 3072, "height": 1024},
    ),
    (
        "krea/v3/text-to-image",
        {"width": 2400, "height": 2400},
        None,
        {"width": 1680, "height": 2512},
    ),
]


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(("app_id", "refused", "ratio", "accepted"), AREA_RULES)
def test_custom_image_area_and_ratio_are_rules_on_both_sides(app_id, refused, ratio, accepted):
    """A custom size outside the stated area or aspect ratio names width and height."""
    message = _rule(
        _issues(app_id, {"prompt": "A red apple.", "image_size": refused}),
        ("image_size", "width"),
        ("image_size", "height"),
    )
    assert message.startswith("image_size.width and image_size.height give")
    if ratio:
        assert f"aspect ratio of {ratio}" in message
    _accepts(app_id, {"prompt": "A red apple.", "image_size": accepted})


BOX_EDIT = "ideogram/v4.6/edit"
DESCRIBED_RULES = [
    # (app_id, parameters that break a stated constraint, locations, start of the message)
    (
        "microsoft/mai-image-2.7/text-to-image",
        {"prompt": "x", "image_size": {"width": 2560, "height": 2048}},
        [("image_size", "width"), ("image_size", "height")],
        "image_size.width and image_size.height give 5242880 pixels",
    ),
    (
        "bria/fibo-edit-1.5/expand",
        {
            "image_url": f"{URL}/a.png",
            "canvas_size": [5000, 5000],
            "original_image_location": [0, 0],
        },
        [("canvas_size",)],
        "canvas_size gives 25000000 pixels",
    ),
    (
        "fal-ai/nano-banana-2/edit",
        {"prompt": "Edit this."},
        [
            ("image_urls",),
            ("video_url",),
            ("audio_url",),
            ("pdf_url",),
            ("history",),
            ("context",),
        ],
        "image_urls, video_url, audio_url, pdf_url, history, or context is required",
    ),
    (
        "openai/gpt-image-2.5/flare/text-to-image",
        {"prompt": "x", "output_compression": 80},
        [("output_compression",), ("output_format",)],
        "output_compression works only when",
    ),
    (
        "google/gemini-3.8-flash-tts",
        {
            "prompt": "Hello",
            "speakers": [
                {"speaker_id": "A", "voice": "Kore"},
                {"speaker_id": "B", "voice": "Puck"},
            ],
            "turns": [{"speaker_id": "A", "text": "Hi"}],
        },
        [("prompt",), ("speakers",), ("turns",)],
        "prompt cannot be combined with speakers",
    ),
    (
        "fal-ai/lyria3",
        {"prompt": "x", "negative_prompt": "vocals"},
        [("negative_prompt",)],
        "negative_prompt is not supported",
    ),
    (
        BOX_EDIT,
        {
            "prompt": "x",
            "image_url": f"{URL}/a.png",
            "context_window_box": {"x_min": 0, "y_min": 0, "x_max": 100, "y_max": 400},
        },
        [("context_window_box",)],
        "context_window_box is 100x400 pixels",
    ),
    (
        "ideogram/v4.6",
        {"prompt": "x", "quality": "very_low", "image_size": {"width": 2560, "height": 2048}},
        [("quality",), ("image_size",)],
        'quality "very_low" takes a custom image_size of at most 4194304',
    ),
]


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(("app_id", "parameters", "locations", "start"), DESCRIBED_RULES)
def test_described_rules_name_every_field_they_concern(app_id, parameters, locations, start):
    """A constraint only the description states, and no clue contradicts, is refused with a fix."""
    message = _rule(_issues(app_id, parameters), *locations)
    assert message.startswith(start), message


@pytest.mark.req("SP-GEVANNI-165")
def test_music_3_refuses_text_on_a_structure_tag_line():
    """Text after a leading structure tag is refused, as the description says the model drops it."""
    music = {"prompt": "Calm piano pop."}
    message = _rule(
        _issues("minimax/music-3", music | {"lyrics": "[verse]\nHello\n[chorus] La la la"}),
        ("lyrics",),
    )
    assert message.startswith("lyrics line 3 puts text after the structure tag [chorus]")
    assert "Put [chorus] on its own line" in message
    _accepts("minimax/music-3", music | {"lyrics": "[verse]\nHello\n  [chorus]  \nLa la [la]"})


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("line", ["[Verse 1] Hello", "[PRE-CHORUS] Hello", "  [outro]\tBye"])
def test_music_3_refuses_text_after_a_named_tag_in_any_case(line):
    """The named tags are matched without case and with a trailing number, as in [Verse 1]."""
    lyrics = {"prompt": "Calm piano pop.", "lyrics": f"[intro]\n{line}"}
    assert _rule(_issues("minimax/music-3", lyrics), ("lyrics",)).startswith("lyrics line 2")


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("line", ["[x2] La la", "[spoken] Hi there", "[verse two] Hello"])
def test_music_3_accepts_text_after_a_bracket_the_description_does_not_name(line):
    """Only the tags the description names are refused, so other brackets stay as written."""
    _accepts("minimax/music-3", {"prompt": "Calm piano pop.", "lyrics": f"[verse]\n{line}"})


KLING_V4_ELEMENT_JOBS = [
    ("kling/v4/reference-to-video", {"prompt": "@Element1 walks."}),
    ("kling/v4/video-to-video/edit", {"prompt": "@Element1 walks.", "video_url": f"{URL}/v.mp4"}),
    ("kling/v4/flash/video-to-video", {"prompt": "@Element1 walks.", "video_url": f"{URL}/v.mp4"}),
    ("kling/v4/flash/reference-to-video", {"prompt": "@Element1 walks."}),
]


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(("app_id", "base"), KLING_V4_ELEMENT_JOBS)
def test_kling_v4_element_takes_images_or_a_video(app_id, base):
    """An element with images and a video names each, as its video is used instead of images."""
    element = {
        "frontal_image_url": f"{URL}/f.png",
        "reference_image_urls": [f"{URL}/r.png"],
        "video_url": f"{URL}/e.mp4",
    }
    message = _rule(
        _issues(app_id, base | {"elements": [element]}),
        ("elements", 0, "frontal_image_url"),
        ("elements", 0, "reference_image_urls"),
        ("elements", 0, "video_url"),
    )
    assert message.startswith("An element takes images or a video, not both")
    _accepts(app_id, base | {"elements": [{"video_url": f"{URL}/e.mp4"}]})
    _accepts(app_id, base | {"elements": [{"frontal_image_url": f"{URL}/f.png"}]})


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("app_id", "base"),
    [
        ("krea/v3/edit/lora", {"prompt": "Edit it.", "image_urls": [f"{URL}/a.png"]}),
        ("krea/v3/text-to-image/lora", {"prompt": "A red apple."}),
    ],
)
def test_krea_lora_path_is_a_safetensors_file(app_id, base):
    """A LoRA path that names another file type is refused at the path, with the fix.

    The description says "Only .safetensors files are accepted." The file's content is not
    checked before sending, so a URL without an extension, as download links have, passes.
    """
    for path, suffix in (
        (f"{URL}/lora.ckpt", ".ckpt"),
        (f"{URL}/lora.PT", ".pt"),
        (f"{URL}/lora.bin?download=true", ".bin"),
        (f"{URL}/lora.safetensors.zip", ".zip"),
    ):
        message = _rule(_issues(app_id, base | {"loras": [{"path": path}]}), ("loras", 0, "path"))
        assert message == (
            f'loras[0].path names a "{suffix}" file, but only .safetensors files are accepted. '
            "Write the URL of a .safetensors file in loras[0].path."
        )
    for path in (
        f"{URL}/lora.safetensors",
        f"{URL}/LORA.SAFETENSORS",
        f"{URL}/lora.safetensors?download=true",
        "https://example.com/api/download/models/123",
    ):
        _accepts(app_id, base | {"loras": [{"path": path}]})


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("placement", "start", "size"),
    [
        ({"x": 0.5, "y": 0, "width": 0.75}, 0.5, "width"),
        ({"x": 0, "y": 0.75, "width": 0.5, "height": 0.5}, 0.75, "height"),
    ],
)
def test_ltx_reframe_rectangle_must_fit_in_the_frame(placement, start, size):
    """A placement rectangle that reaches past the frame names its edge and its size."""
    edge = "x" if size == "width" else "y"
    base = {"video_url": f"{URL}/v.mp4"}
    message = _rule(
        _issues("lightricks/ltx-2.5/reframe", base | {"placement": placement}),
        ("placement", edge),
        ("placement", size),
    )
    assert message.startswith(
        f"placement.{edge} and placement.{size} reach {start + placement[size]:g} of the frame"
    )
    assert "must fit in the frame" in message
    _accepts("lightricks/ltx-2.5/reframe", base | {"placement": placement | {size: 1 - start}})
    _accepts("lightricks/ltx-2.5/reframe", base | {"placement": {"x": 0.9, "y": 0.9}})


IMAGE_PART = {"type": "image", "image_url": f"{URL}/c.png"}


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("app_id", "images", "locations"),
    [
        ("fal-ai/gemini-3-pro-image-preview", False, [("context",), ("history",)]),
        ("fal-ai/nano-banana-pro", False, [("context",), ("history",)]),
        (
            "fal-ai/gemini-3-pro-image-preview/edit",
            True,
            [("image_urls",), ("context",), ("history",)],
        ),
        ("fal-ai/nano-banana-pro/edit", True, [("image_urls",), ("context",), ("history",)]),
        ("fal-ai/gemini-3.1-flash-image-preview", False, [("context",), ("history",)]),
        ("fal-ai/nano-banana-2", False, [("context",), ("history",)]),
    ],
)
def test_nano_banana_counts_context_and_history_images_toward_14(app_id, images, locations):
    """Images in image_urls, context and history count toward the stated total of 14."""
    urls = {"image_urls": [f"{URL}/a.png"] * 5} if images else {}
    history = [{"role": "user", "parts": [IMAGE_PART] * 5}]
    context = [IMAGE_PART] * (10 if images else 10)
    parameters = {"prompt": "Combine these."} | urls | {"history": history, "context": context}
    message = _rule(_issues(app_id, parameters), *locations)
    count = 20 if images else 15
    assert f"hold {count} images, but at most 14 are allowed" in message
    _accepts(app_id, parameters | {"context": [IMAGE_PART] * (4 if images else 9)})


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    "app_id",
    [
        "bytedance/seedream/v5/flash/edit",
        "bytedance/seedream/v5/pro/edit",
        "bytedance/seedream/v5/pro/us/edit",
    ],
)
def test_seedream_5_transparent_edit_needs_png_output(app_id):
    """A transparent background with JPEG output names both fields, as for Seedream 5.5."""
    base = {"prompt": "Cut out the cat.", "image_urls": [f"{URL}/a.png"]}
    message = _rule(
        _issues(app_id, base | {"background": "transparent"}),
        ("background",),
        ("output_format",),
    )
    assert message.startswith('background "transparent" requires output_format "png"')
    _accepts(app_id, base | {"background": "transparent", "output_format": "png"})


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("app_id", "base"),
    [
        ("alibaba/qwen-image-3/text-to-image", {"prompt": "A red apple."}),
        ("alibaba/qwen-image-3/edit", {"prompt": "Make it red.", "image_urls": [f"{URL}/a.png"]}),
    ],
)
def test_qwen_image_3_size_stays_between_512_and_2048_squared(app_id, base):
    """A custom size outside 512x512 to 2048x2048 pixels names width and height."""
    for size, area in (
        ({"width": 4096, "height": 2048}, 8388608),
        ({"width": 256, "height": 512}, 131072),
    ):
        message = _rule(
            _issues(app_id, base | {"image_size": size}),
            ("image_size", "width"),
            ("image_size", "height"),
        )
        assert message.startswith(f"image_size.width and image_size.height give {area} pixels")
        assert "between 262144 and 4194304" in message
    _accepts(app_id, base | {"image_size": {"width": 2048, "height": 2048}})
    _accepts(app_id, base | {"image_size": {"width": 512, "height": 512}})


@pytest.mark.req("SP-GEVANNI-165")
def test_qwen_image_3_edit_takes_one_to_three_images():
    """Qwen Image 3 edit declares 1-3 reference images, as its description states."""
    base = {"prompt": "Make it red."}
    for urls in ([], [f"{URL}/a.png"] * 4):
        issues = _issues("alibaba/qwen-image-3/edit", base | {"image_urls": urls})
        assert [issue.location for issue in issues] == [("image_urls",)]
    _accepts("alibaba/qwen-image-3/edit", base | {"image_urls": [f"{URL}/a.png"] * 3})


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("app_id", "base"),
    [
        ("fal-ai/bytedance/seedream/v4.5/text-to-image", {"prompt": "A red apple."}),
        (
            "fal-ai/bytedance/seedream/v4.5/edit",
            {"prompt": "Make it red.", "image_urls": [f"{URL}/a.png"]},
        ),
    ],
)
def test_seedream_45_size_needs_wide_sides_or_enough_pixels(app_id, base):
    """A size with a side outside 1920-4096 and a pixel total out of range is refused."""
    for size in ({"width": 1024, "height": 1024}, {"width": 5000, "height": 5000}):
        message = _rule(
            _issues(app_id, base | {"image_size": size}),
            ("image_size", "width"),
            ("image_size", "height"),
        )
        assert message.startswith(
            f"image_size.width and image_size.height are {size['width']}x{size['height']} pixels"
        )
        assert "between 1920 and 4096" in message and "between 3686400 and 16777216" in message
    for size in ({"width": 1920, "height": 4096}, {"width": 4096, "height": 1000}):
        _accepts(app_id, base | {"image_size": size})


LUMA_KEYFRAMES = {"prompt": "The scene changes.", "keyframes": [f"{URL}/a.png", f"{URL}/b.png"]}


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(("duration", "last"), [("5s", 120), ("10s", 240)])
def test_luma_keyframe_indexes_stay_inside_the_output_frames(duration, last):
    """A keyframe index past duration x 24 frames names that index and duration."""
    job = LUMA_KEYFRAMES | {"duration": duration}
    message = _rule(
        _issues("luma/agent/ray/v3.2/image-to-video", job | {"keyframe_indexes": [0, last + 1]}),
        ("keyframe_indexes", 1),
        ("duration",),
    )
    assert message.startswith(f"keyframe_indexes[1] is {last + 1}, but duration")
    assert f"frames 0 to {last}" in message
    _accepts("luma/agent/ray/v3.2/image-to-video", job | {"keyframe_indexes": [0, last]})


KLING_I2I = "kling/v4/image-to-image"


HARBOR = "A quiet harbor at dawn \u2014 " + "boats rest on calm water. " * 200


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("prompt", "english", "other"),
    [("a" * 10001, 10001, 0), ("あ" * 4201, 0, 4201), ("a" * 5000 + "あ" * 2101, 5000, 2101)],
)
def test_kling_v4_image_prompt_is_shorter_with_eight_references(prompt, english, other):
    """With 8 references, English characters / 10000 + other characters / 4200 is at most 1.

    fal's backend, called directly on 2026-12-10, refused 4,500 Japanese characters with
    HTTP 422 "Prompt is too long for 8 references: English characters / 10000 + other
    characters / 4200 must not exceed 1 (got 0 English and 4500 other characters)." (probe
    61), and took 4,500 English characters with one em dash (probe 60).
    """
    element = {"frontal_image_url": f"{URL}/f.png", "reference_image_urls": [f"{URL}/r.png"]}
    references = {"image_urls": [f"{URL}/a.png"] * 6, "elements": [element] * 2}
    message = _rule(
        _issues(KLING_I2I, references | {"prompt": prompt}),
        ("prompt",),
        ("image_urls",),
        ("elements",),
    )
    assert message.startswith(f"prompt has {english} English and {other} other characters")
    for accepted in ("a" * 10000, "あ" * 4200, "a" * 5000 + "あ" * 2100, HARBOR[:4500]):
        _accepts(KLING_I2I, references | {"prompt": accepted})
    _accepts(KLING_I2I, references | {"elements": None, "prompt": prompt})


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("app_id", "largest"),
    [
        ("ideogram/v4", 3840),
        ("ideogram/v4/lora", 3840),
        ("ideogram/v4/fast", 2048),
        ("ideogram/v4/instant", 2048),
    ],
)
def test_ideogram_v4_declares_the_sizes_its_page_states(app_id, largest):
    """Ideogram 4 declares sides of 512 px up to the page's largest side, in steps of 16."""
    schema = PROVIDERS["fal"].model_for(app_id).model_json_schema()
    size = next(
        definition["properties"]
        for name, definition in schema["$defs"].items()
        if name.startswith("IdeogramV4") and name.endswith("ImageSize")
    )
    for side in ("width", "height"):
        assert (size[side]["minimum"], size[side]["maximum"], size[side]["multipleOf"]) == (
            512,
            largest,
            16,
        )
    base = {"prompt": "A poster."}
    if app_id.endswith("/lora"):
        base["loras"] = [{"path": f"{URL}/lora.safetensors"}]
    for refused in (
        {"width": 496, "height": 512},
        {"width": 512, "height": largest + 16},
        {"width": 520, "height": 512},
    ):
        issues = _issues(app_id, base | {"image_size": refused})
        assert {issue.location[:1] for issue in issues} == {("image_size",)}
    _accepts(app_id, base | {"image_size": {"width": largest, "height": 512}})


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    "app_id", ["bytedance/seedream/v5.5/text-to-image", "bytedance/seedream/v5.5/edit"]
)
def test_seedream_55_describes_the_pixel_total_its_rule_checks(app_id):
    """Seedream 5.5 states 921,600 to 8,294,400 pixels, as fal's OpenAPI and its rule do."""
    schema = PROVIDERS["fal"].model_for(app_id).model_json_schema()
    description = schema["properties"]["image_size"]["description"]
    assert "between 921600 and 8294400" in description
    base = {"prompt": "A red apple."}
    if app_id.endswith("/edit"):
        base["image_urls"] = [f"{URL}/a.png"]
    _accepts(app_id, base | {"image_size": {"width": 3840, "height": 2160}})
    message = _rule(
        _issues(app_id, base | {"image_size": {"width": 3840, "height": 2176}}),
        ("image_size", "width"),
        ("image_size", "height"),
    )
    assert "between 921600 and 8294400 pixels" in message


HIGGS_VIDEO_INPUT = {
    "prompt": "A boat drifts over a still pond.",
    "image_url": f"{URL}.png",
    "end_image_url": f"{URL}.png",
    "image_urls": [f"{URL}.png"],
    "video_urls": [f"{URL}.mp4"],
    "audio_urls": [f"{URL}.wav"],
}


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("version", ("", "/v1.1"))
def test_happy_horse_declares_image_counts_and_refuses_blank_text_prompts(version):
    """Happy Horse accepts one to nine reference images and requires text in text prompts."""
    app_id = f"alibaba/happy-horse{version}/reference-to-video"
    base = {"prompt": HIGGS_VIDEO_INPUT["prompt"]}
    for count in (0, 10):
        issues = _issues(app_id, base | {"image_urls": [f"{URL}.png"] * count}, "higgs")
        assert [issue.location for issue in issues] == [("image_urls",)]
    _accepts(app_id, base | {"image_urls": [f"{URL}.png"] * 9}, "higgs")
    text = f"alibaba/happy-horse{version}/text-to-video"
    assert [issue.location for issue in _issues(text, {"prompt": " "}, "higgs")] == [("prompt",)]
    _accepts(text, base, "higgs")


_HIGGS_MARKETING = "marketing-studio/image"
_HIGGS_PRESET_ID = "464ea177-8d40-4940-8d9d-b438bab269c7"


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("app_id", "fields"),
    [
        ("alibaba/happy-wan/image-to-video", ("image_url", "end_image_url")),
        ("alibaba/happy-wan-prime/image-to-video", ("image_url", "end_image_url")),
        ("alibaba/happy-wan/reference-to-video", ("image_urls", "video_urls", "audio_urls")),
        ("alibaba/happy-wan-prime/reference-to-video", ("image_urls", "video_urls", "audio_urls")),
        ("wan/v2.7/reference-to-video", ("image_urls", "video_urls")),
        ("minimax/h3/reference-to-video", ("image_urls", "video_urls")),
    ],
)
def test_higgsfield_workflows_require_at_least_one_supported_reference(app_id, fields):
    """Workflows with alternative references report every field that could satisfy the rule."""
    parameters = {"prompt": HIGGS_VIDEO_INPUT["prompt"]}
    message = _rule(_issues(app_id, parameters, "higgs"), *((field,) for field in fields))
    assert "Write a value" in message
    for field in fields:
        assert field in message
        _accepts(app_id, parameters | {field: HIGGS_VIDEO_INPUT[field]}, "higgs")


@pytest.mark.req("SP-GEVANNI-165")
def test_minimax_h3_refuses_audio_without_an_image_or_video():
    """MiniMax H3 reference jobs need visual references even with audio supplied."""
    parameters = {key: HIGGS_VIDEO_INPUT[key] for key in ("prompt", "audio_urls")}
    app_id = "minimax/h3/reference-to-video"
    message = _rule(
        _issues(app_id, parameters, "higgs"), ("audio_urls",), ("image_urls",), ("video_urls",)
    )
    assert "audio_urls" in message and "image_urls" in message and "video_urls" in message
    _accepts(app_id, parameters | {"image_urls": HIGGS_VIDEO_INPUT["image_urls"]}, "higgs")


@pytest.mark.req("SP-GEVANNI-165")
def test_wan_27_counts_images_and_videos_together():
    """Wan 2.7 accepts at most five media references across both reference fields."""
    app_id = "wan/v2.7/reference-to-video"
    parameters = {key: HIGGS_VIDEO_INPUT[key] for key in ("prompt", "image_urls", "video_urls")}
    accepted = parameters | {"image_urls": parameters["image_urls"] * 4}
    _accepts(app_id, accepted, "higgs")
    rejected = accepted | {"video_urls": parameters["video_urls"] * 2}
    message = _rule(_issues(app_id, rejected, "higgs"), ("image_urls",), ("video_urls",))
    assert "5" in message and "Remove" in message


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("app_id", "parameters", "valid", "locations"),
    [
        (
            "kling-video/o3/first-last-frame",
            {"first_frame_url": URL, "prompt": "A white square", "multi_shots": True},
            {"multi_prompt": [{"prompt": "The square moves", "duration": 3}]},
            [("multi_shots",), ("multi_prompt",)],
        ),
        (
            "kling-video/o3/image-reference",
            {"prompt": "A white square", "multi_shots": True, "shot_type": "intelligent"},
            {"multi_prompt": [{"prompt": "The square moves", "duration": 3}]},
            [("multi_shots",), ("multi_prompt",)],
        ),
        (
            "kling-video/v3.0/std/text-to-video",
            {"multi_prompt": [{"prompt": "The square moves", "duration": 3}]},
            {"prompt": "A white square", "multi_shots": True},
            [("prompt",)],
        ),
        (
            "bytedance/seedance-2.0/reference-to-video",
            {"audio_urls": [URL]},
            {"image_urls": [URL]},
            [("image_urls",), ("video_urls",)],
        ),
        (
            "bytedance/seedance-2.5/reference-to-video",
            {"prompt": "A white square"},
            {"audio_urls": [URL]},
            [("image_urls",), ("video_urls",), ("audio_urls",)],
        ),
        (
            "higgsfield/cinema-studio/4.0",
            {"prompt": "The square in <<<image_2>>> moves", "image_urls": [URL]},
            {"image_urls": [URL, URL]},
            [("prompt",), ("image_urls",)],
        ),
    ],
)
def test_higgsfield_video_rules_report_the_fields_to_fix(app_id, parameters, valid, locations):
    """Documented field combinations fail before submission and name the fields to fix."""
    message = _rule(_issues(app_id, parameters, provider="higgs"), *locations)
    assert all(path[0] in message for path in locations)
    _accepts(app_id, parameters | valid, provider="higgs")


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("mode", ["video-edit", "video-extend"])
def test_higgsfield_seedance_source_counts_toward_the_video_limit(mode):
    """The source video leaves room for nine additional videos.

    On 2026-12-18, each pair differed only by adding a tenth video with a
    distinct URL. All four requests returned HTTP 200. Both jobs with nine
    extra videos completed with a video, and both jobs with ten failed with
    "Generation failed".

    Edit:   nine 01a28856-8b41-784e-adfb-597937a8fead, ten 01a28856-8c5e-7e8f-ba93-486437a93d25.
    Extend: nine 01a28856-8a74-79bd-a24b-605ff0b82170, ten 01a28856-8ddc-7e6b-babb-7519c4f081de.
    """
    app_id = f"bytedance/seedance-2.5/{mode}"
    required = {"prompt": "A white square", "video_url": f"{URL}/source.mp4"}
    references = [f"{URL}/reference-{index}.mp4" for index in range(10)]
    (issue,) = _issues(app_id, required | {"video_urls": references}, provider="higgs")
    assert issue.location == ("video_urls",)
    _accepts(app_id, required | {"video_urls": references[:9]}, provider="higgs")


@pytest.mark.req("SP-GEVANNI-165")
def test_higgsfield_kling_o3_shot_duration_must_be_positive():
    """Kling O3 Usage notes give a one-second minimum despite the schema's zero.

    On 2026-12-18, two otherwise identical image-reference jobs set the second
    shot to 1 or 0 seconds. Both returned HTTP 200. The one-second job completed
    with a video (01a28856-8911-7a69-87ba-efe6ae5720f1). The zero-second job
    failed with "Generation failed" (01a28856-88fc-747f-9790-f8a0d5b05761).
    """
    app_id = "kling-video/o3/image-reference"
    base = {"prompt": "A white square", "multi_shots": True}
    first_shot = {"prompt": "The square moves", "duration": 4}
    second_shot = {"prompt": "The square continues moving", "duration": 0}
    (issue,) = _issues(app_id, base | {"multi_prompt": [first_shot, second_shot]}, provider="higgs")
    assert issue.location == ("multi_prompt", 1, "duration")
    accepted_shots = [first_shot, second_shot | {"duration": 1}]
    _accepts(app_id, base | {"multi_prompt": accepted_shots}, provider="higgs")


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("mode", "inputs"),
    [
        ("text-to-video", {}),
        ("image-to-video", {"end_image_url": f"{URL}.png"}),
        ("reference-to-video", {"audio_urls": [f"{URL}.wav"]}),
        ("video-edit", {"video_url": f"{URL}.mp4"}),
        ("video-extend", {"video_url": f"{URL}.mp4"}),
    ],
)
def test_happy_wan_prime_gates_dynamic_range_and_prompt_length_on_4k(mode, inputs):
    """Happy Wan Prime reserves dynamic range for 4K and caps 4K prompts at 20,000 characters."""
    app_id = f"alibaba/happy-wan-prime/{mode}"
    parameters = inputs | {"prompt": "x" * 20001}
    _accepts(app_id, parameters, "higgs")
    hdr = parameters | {"dynamic_range": "hdr"}
    message = _rule(_issues(app_id, hdr, "higgs"), ("dynamic_range",), ("resolution",))
    assert "4k" in message
    message = _rule(
        _issues(app_id, hdr | {"resolution": "4k"}, "higgs"), ("prompt",), ("resolution",)
    )
    assert "20000" in message and "Shorten" in message
    _accepts(app_id, hdr | {"prompt": "x" * 20000, "resolution": "4k"}, "higgs")


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("app_id", "field", "parameters"),
    [
        ("kling-video/v4.5-preview/finalize-draft", "draft_id", {}),
        ("higgsfield/genjutsu/restyle/v1.0", "preset_id", {"video_url": URL}),
    ],
)
def test_higgsfield_video_ids_validate_uuid_strings(app_id, field, parameters):
    """Draft and preset IDs must be UUID strings in the job JSON."""
    (issue,) = _issues(app_id, parameters | {field: "not-a-uuid"}, provider="higgs")
    assert issue.location == (field,)
    _accepts(app_id, parameters | {field: "123e4567-e89b-12d3-a456-426614174000"}, provider="higgs")


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("quality", ["std", "pro", "4k"])
@pytest.mark.parametrize("mode", ["text-to-video", "image-to-video"])
def test_higgsfield_kling_3_rejects_prompts_that_would_be_truncated(quality, mode):
    """Kling 3 keeps all of the top-level prompt when it is at most 2,500 characters."""
    app_id = f"kling-video/v3.0/{quality}/{mode}"
    parameters = {"image_url": URL} if mode == "image-to-video" else {}
    (issue,) = _issues(app_id, parameters | {"prompt": "x" * 2501}, provider="higgs")
    assert issue.location == ("prompt",)
    _accepts(app_id, parameters | {"prompt": "x" * 2500}, provider="higgs")


@pytest.mark.req("SP-GEVANNI-165")
def test_higgsfield_kling_o3_first_last_frame_needs_the_opening_frame():
    """Both O3 first-last-frame shot modes need first_frame_url."""
    app_id = "kling-video/o3/first-last-frame"
    base = {"prompt": "A white square", "last_frame_url": URL}
    message = _rule(_issues(app_id, base, provider="higgs"), ("first_frame_url",))
    assert "first_frame_url" in message
    _accepts(app_id, base | {"first_frame_url": URL}, provider="higgs")


@pytest.mark.req("SP-GEVANNI-165")
def test_higgsfield_kling_3_custom_shots_need_the_multi_shots_switch():
    """A custom shot list needs multi_shots enabled and reports both fields when off."""
    app_id = "kling-video/v3.0/pro/text-to-video"
    base = {"prompt": "A white square", "multi_prompt": [{"prompt": "Pan left", "duration": 3}]}
    message = _rule(_issues(app_id, base, provider="higgs"), ("multi_prompt",), ("multi_shots",))
    assert "Set multi_shots to true" in message
    _accepts(app_id, base | {"multi_shots": True}, provider="higgs")
    _accepts(app_id, {"prompt": "A white square", "multi_shots": True}, provider="higgs")


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("mode", "inputs"),
    [
        ("text-to-video", {}),
        ("image-to-video", {"image_url": f"{URL}.png"}),
        ("reference-to-video", {"image_urls": [f"{URL}.png"]}),
    ],
)
@pytest.mark.parametrize("ratio", ("UHD", "DCI"))
def test_happy_wan_prime_requires_4k_for_uhd_and_dci(mode, inputs, ratio):
    """The UHD and DCI aspect ratios require an explicit 4K resolution."""
    app_id = f"alibaba/happy-wan-prime/{mode}"
    parameters = inputs | {"prompt": HIGGS_VIDEO_INPUT["prompt"], "aspect_ratio": ratio}
    message = _rule(_issues(app_id, parameters, "higgs"), ("aspect_ratio",), ("resolution",))
    assert "4k" in message
    _accepts(app_id, parameters | {"resolution": "4k"}, "higgs")


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("field", "source"), [("image_urls", [f"{URL}.png"]), ("audio_url", f"{URL}.wav")]
)
def test_grok_video_separates_the_first_frame_and_reference_modes(field, source):
    """Grok Video allows 1080p for a first frame and requires 480p or 720p for references."""
    app_id = "xai/grok-imagine-video/v1.5/reference-to-video"
    parameters = {"prompt": HIGGS_VIDEO_INPUT["prompt"]}
    first_frame = {"image_url": f"{URL}.png"}
    reference = {field: source}
    _accepts(app_id, parameters | first_frame | {"resolution": "1080p"}, "higgs")
    _accepts(app_id, parameters | reference | {"resolution": "720p"}, "higgs")
    message = _rule(
        _issues(app_id, parameters | first_frame | reference, "higgs"), ("image_url",), (field,)
    )
    assert "Leave" in message
    message = _rule(
        _issues(app_id, parameters | reference | {"resolution": "1080p"}, "higgs"),
        ("resolution",),
        (field,),
    )
    assert "480p or 720p" in message


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("app_id", "fields"),
    [
        ("wan/v2.7/text-to-video", ()),
        ("minimax/h3/text-to-video", ()),
        ("minimax/h3/image-to-video", ("image_url",)),
        ("minimax/h3/reference-to-video", ("image_urls",)),
    ],
)
def test_higgsfield_workflows_reject_whitespace_when_the_prompt_must_contain_text(app_id, fields):
    """The prompt's own declaration rejects whitespace-only text before validation of references."""
    inputs = {field: HIGGS_VIDEO_INPUT[field] for field in fields}
    issues = _issues(app_id, {"prompt": " \t\n"} | inputs, "higgs")
    assert [issue.location for issue in issues] == [("prompt",)]
    _accepts(app_id, {"prompt": HIGGS_VIDEO_INPUT["prompt"]} | inputs, "higgs")


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("changes", "location"),
    [
        ({"elements": ["element_name"]}, ("elements", 0)),
        ({"multi_prompt": [{"duration": 3}]}, ("multi_prompt", 0, "prompt")),
        ({"multi_prompt": [{"prompt": "Pan left"}]}, ("multi_prompt", 0, "duration")),
        ({"multi_prompt": [{"prompt": "x" * 513, "duration": 3}]}, ("multi_prompt", 0, "prompt")),
    ],
)
def test_higgsfield_kling_reports_invalid_shot_and_element_entries(changes, location):
    """Kling checks each decimal element ID and each custom shot's prompt and duration."""
    app_id = "kling-video/v3.0/std/text-to-video"
    base = {
        "prompt": "A white square",
        "multi_shots": True,
        "elements": ["123"],
        "multi_prompt": [{"prompt": "Pan left", "duration": 3}],
    }
    (issue,) = _issues(app_id, base | changes, provider="higgs")
    assert issue.location == location
    _accepts(app_id, base, provider="higgs")


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("mode", ["motion-transfer", "object-swap"])
def test_higgsfield_genjutsu_media_url_limit_applies_to_single_and_array_inputs(mode):
    """Genjutsu's public URLs fit the documented length, including each reference image."""
    app_id = f"higgsfield/genjutsu/{mode}/v1.0"
    limit = 2083
    long_url = URL + "/" + "a" * (limit - len(URL))
    base = {"video_url": URL, "image_urls": [URL]}
    for field, value, path in (
        ("video_url", long_url, ("video_url",)),
        ("image_urls", [long_url], ("image_urls", 0)),
    ):
        (issue,) = _issues(app_id, base | {field: value}, provider="higgs")
        assert issue.location == path
    _accepts(app_id, {"video_url": long_url[:-1], "image_urls": [long_url[:-1]]}, provider="higgs")


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    "app_id", [_HIGGS_MARKETING, f"{_HIGGS_MARKETING}/flare", f"{_HIGGS_MARKETING}/sunburst"]
)
def test_higgsfield_marketing_enhancement_requires_a_preset_and_one_or_two_images(app_id):
    """Only enhanced Marketing Studio requests need a preset and one or two references."""
    base = {"prompt": "A poster for a teapot.", "enhance_prompt": True}
    image = f"{URL}/teapot.png"
    _rule(
        _issues(app_id, base | {"image_urls": [image]}, "higgs"),
        ("enhance_prompt",),
        ("preset_id",),
    )
    for images in ([], [image] * 3):
        message = _rule(
            _issues(app_id, base | {"preset_id": _HIGGS_PRESET_ID, "image_urls": images}, "higgs"),
            ("enhance_prompt",),
            ("image_urls",),
        )
        assert "one or two" in message
    _accepts(app_id, base | {"preset_id": _HIGGS_PRESET_ID, "image_urls": [image, image]}, "higgs")
    _accepts(app_id, {"prompt": base["prompt"], "image_urls": [image] * 16}, "higgs")


@pytest.mark.req("SP-GEVANNI-165")
def test_higgsfield_marketing_quality_depends_on_the_endpoint_when_enhancing():
    """The base endpoint requires high quality to enhance, while Flare and Sunburst accept max."""
    base = {
        "prompt": "A poster for a teapot.",
        "enhance_prompt": True,
        "preset_id": _HIGGS_PRESET_ID,
        "image_urls": [f"{URL}/teapot.png"],
    }
    message = _rule(
        _issues(_HIGGS_MARKETING, base | {"quality": "low"}, "higgs"),
        ("enhance_prompt",),
        ("quality",),
    )
    assert '"high"' in message
    _accepts(_HIGGS_MARKETING, base | {"enhance_prompt": False, "quality": "low"}, "higgs")
    for app_id in (f"{_HIGGS_MARKETING}/flare", f"{_HIGGS_MARKETING}/sunburst"):
        _accepts(app_id, base | {"quality": "max"}, "higgs")


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    "app_id", ["alibaba/qwen-image-3/text-to-image", "alibaba/qwen-image-3/edit"]
)
def test_higgsfield_qwen_thinking_requires_prompt_enhancement(app_id):
    """Qwen rejects explicit false prompt enhancement while thinking is enabled."""
    base = {"prompt": "Paint the teapot blue."}
    if app_id.endswith("/edit"):
        base["image_urls"] = [f"{URL}/teapot.png"]
    message = _rule(
        _issues(app_id, base | {"prompt_extend": False}, "higgs"),
        ("enable_thinking",),
        ("prompt_extend",),
    )
    assert "true" in message and "false" in message
    _accepts(app_id, base | {"enable_thinking": True, "prompt_extend": True}, "higgs")
    _accepts(app_id, base | {"enable_thinking": False, "prompt_extend": False}, "higgs")


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-207")
def test_higgsfield_qwen_text_to_image_requires_explicit_prompt_enhancement_with_thinking():
    """Text-to-Image Docs and Console require prompt_extend with explicit enable_thinking=true.

    On 2026-12-18 the Edit API completed 01a28841-f1f3-77ce-82b0-312015f922bc
    with enable_thinking true and prompt_extend omitted.
    """
    app_id = "alibaba/qwen-image-3/text-to-image"
    base = {"prompt": "Paint a blue teapot."}
    thinking = base | {"enable_thinking": True}
    message = _rule(_issues(app_id, thinking, "higgs"), ("enable_thinking",), ("prompt_extend",))
    assert "prompt_extend" in message and "true" in message
    _accepts(app_id, thinking | {"prompt_extend": True}, "higgs")
    _accepts(app_id, base, "higgs")
    _accepts(app_id, base | {"enable_thinking": False}, "higgs")
    _accepts("alibaba/qwen-image-3/edit", thinking | {"image_urls": [f"{URL}/teapot.png"]}, "higgs")


@pytest.mark.req("SP-GEVANNI-165")
def test_higgsfield_ideogram_image_weight_requires_a_reference():
    """Ideogram's image weight applies only to jobs that include an edit reference."""
    app_id = "ideogram/v4.0"
    job = {"prompt": "Paint the teapot blue.", "image_weight": 50}
    _rule(_issues(app_id, job, "higgs"), ("image_weight",), ("image_url",))
    _accepts(app_id, job | {"image_url": f"{URL}/teapot.png"}, "higgs")


@pytest.mark.req("SP-GEVANNI-165")
def test_higgsfield_soul_v2_custom_reference_requires_positive_strength():
    """A character in Soul V2 requires positive strength; Soul Standard accepts zero."""
    base = {"prompt": "A portrait in a studio.", "custom_reference_strength": 0}
    fields = {"custom_reference_id": _HIGGS_PRESET_ID}
    app_id = "higgsfield-ai/soul/v2/standard"
    message = _rule(
        _issues(app_id, base | fields, "higgs"),
        ("custom_reference_id",),
        ("custom_reference_strength",),
    )
    assert "greater than 0" in message
    _accepts(app_id, base, "higgs")
    _accepts(app_id, base | fields | {"custom_reference_strength": 0.1}, "higgs")
    _accepts("higgsfield-ai/soul/standard", base | fields, "higgs")


@pytest.mark.req("SP-GEVANNI-165")
def test_flux_31_reference_video_requires_one_to_eight_media_references():
    """FLUX 3.1 counts references across images, videos, and audio."""
    app_id = "blackforestlabs/flux-3.1/reference-to-video"
    parameters = {"prompt": "Animate the drawing."}
    locations = (("image_urls",), ("video_urls",), ("audio_urls",))
    assert "Write a value" in _rule(_issues(app_id, parameters), *locations)
    images = [f"{URL}/{index}.png" for index in range(7)]
    videos = [f"{URL}/clip.mp4"]
    assert "Remove" in _rule(
        _issues(
            app_id,
            parameters
            | {"image_urls": images, "video_urls": videos, "audio_urls": [f"{URL}/clip.wav"]},
        ),
        *locations,
    )
    _accepts(app_id, parameters | {"image_urls": images, "video_urls": videos})


@pytest.mark.req("SP-GEVANNI-165")
def test_muse_image_2_checks_custom_dimensions_after_rounding():
    """Muse Image 2 rounds dimensions upward to a multiple of 16 before checking area."""
    app_id = "meta/muse-image-2"
    parameters = {"prompt": "A line drawing."}
    _accepts(app_id, parameters | {"image_size": {"width": 497, "height": 497}})
    message = _rule(
        _issues(app_id, parameters | {"image_size": {"width": 496, "height": 496}}),
        ("image_size", "width"),
        ("image_size", "height"),
    )
    assert "Change image_size.width or image_size.height" in message
    assert "1:4 and 4:1" in _rule(
        _issues(app_id, parameters | {"aspect_ratio": "5:1"}), ("aspect_ratio",)
    )


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("parameters", "locations", "fix"),
    [
        ({"seed": 3, "prompt": "Piano."}, ("seed", "composition_plan"), "Write a value"),
        ({}, ("prompt", "composition_plan"), "Write a value"),
        (
            {
                "composition_plan": {
                    "chunks": [{"text": "", "positive_styles": ["piano"], "duration_ms": 120000}]
                    * 6
                }
            },
            (("composition_plan", "chunks"),),
            "Shorten",
        ),
        (
            {
                "composition_plan": {
                    "chunks": [
                        {
                            "text": "",
                            "positive_styles": ["piano"],
                            "duration_ms": 3000,
                            "audio_reference": {
                                "audio_url": f"{URL}/piano.wav",
                                "start_ms": 10,
                                "end_ms": 10,
                            },
                        }
                    ]
                }
            },
            (
                ("composition_plan", "chunks", 0, "audio_reference", "start_ms"),
                ("composition_plan", "chunks", 0, "audio_reference", "end_ms"),
            ),
            "Adjust",
        ),
    ],
)
def test_elevenlabs_music_rejects_unusable_composition_parameters(parameters, locations, fix):
    """ElevenLabs reports how to repair incompatible controls, timing, and composition plans."""
    paths = tuple((name,) if isinstance(name, str) else name for name in locations)
    assert fix in _rule(_issues("elevenlabs/music/v2.5", parameters), *paths)


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("changes", "locations", "fix"),
    [
        ({"origin_at": "center"}, ("origin_at", "auto_size"), "Set auto_size to true"),
        (
            {"low_poly_detail": "high"},
            ("low_poly_detail", "add_low_poly"),
            "Set add_low_poly to true",
        ),
        (
            {"save_pre_remeshed_model": True},
            ("save_pre_remeshed_model", "should_remesh"),
            "Set should_remesh to true",
        ),
        (
            {"texture_image_urls": [f"{URL}/a.png"], "texture_prompt": "Oak."},
            ("texture_image_urls", "texture_prompt"),
            "Leave texture_image_urls or texture_prompt empty",
        ),
    ],
)
def test_meshy_75_reports_incompatible_3d_controls(changes, locations, fix):
    """Meshy 7.5 explains which flags to enable or which competing texture controls to clear."""
    parameters = {"image_urls": [f"{URL}/a.png"]} | changes
    assert fix in _rule(
        _issues("meshy/v7.5/multi-image-to-3d", parameters),
        *((name,) for name in locations),
    )


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("app_id", "texture_model"),
    [
        ("meshy/v7.5/text-to-3d", "meshy-6-lite"),
        ("meshy/v7.5/image-to-3d", "meshy-n1"),
        ("meshy/v7.5/multi-image-to-3d", "meshy-n1"),
    ],
)
def test_meshy_75_high_resolution_textures_require_meshy_7(app_id, texture_model):
    """Meshy requires the Meshy 7 texture model for 4k and 8k textures."""
    parameters = _MESHY_V75[app_id] | {"texture_model": texture_model, "texture_resolution": "4k"}
    message = _rule(_issues(app_id, parameters), ("texture_resolution",), ("texture_model",))
    assert 'Set texture_resolution to "2k"' in message
    _accepts(app_id, parameters | {"texture_model": "meshy-7"})


@pytest.mark.req("SP-GEVANNI-165")
def test_meshy_75_uses_the_first_four_views_but_requires_an_image():
    """Meshy 7.5 can trim excess views, while a job with no views has no input."""
    app_id = "meshy/v7.5/multi-image-to-3d"
    assert [issue.location for issue in _issues(app_id, {"image_urls": []})] == [("image_urls",)]
    _accepts(app_id, {"image_urls": [f"{URL}/{index}.png" for index in range(5)]})


@pytest.mark.req("SP-GEVANNI-165")
def test_elevenlabs_music_plans_allow_seeds_and_reject_prompt_only_controls():
    """ElevenLabs accepts a seeded plan and identifies controls that require a prompt."""
    app_id = "elevenlabs/music/v2.5"
    plan = {"chunks": [{"text": "Words", "positive_styles": ["piano"], "duration_ms": 3000}]}
    parameters = {"composition_plan": plan, "seed": 5}
    _accepts(app_id, parameters)
    for field, value in (("force_instrumental", True), ("music_length_ms", 3000)):
        message = _rule(_issues(app_id, parameters | {field: value}), (field,), ("prompt",))
        assert "Write a value in prompt" in message
    message = _rule(
        _issues(app_id, parameters | {"prompt": "A song."}), ("prompt",), ("composition_plan",)
    )
    assert "leave the others empty" in message


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("app_id", ["elevenlabs/tts/eleven-v4", "elevenlabs/tts/eleven-v4-turbo"])
@pytest.mark.parametrize("voice", ["", " \t\n"])
def test_elevenlabs_speech_requires_a_nonblank_voice_name_or_id(app_id, voice):
    """A blank voice names the field and tells the caller to use a preset or a custom voice ID."""
    message = _rule(_issues(app_id, {"text": "Hello.", "voice": voice}), ("voice",))
    assert "preset name or an ElevenLabs voice ID in voice" in message
    _accepts(app_id, {"text": "Hello.", "voice": "custom_voice_ID"})


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-222")
def test_happy_wan_image_generation_needs_a_first_or_last_frame():
    """fal returned 422 'start_image_url or end_image_url is required' on 2026-12-21."""
    app_id = "alibaba/happy-wan/image-to-video"
    base = {"prompt": "A cloud drifts past the horizon."}
    fixes = _rule(_issues(app_id, base), ("start_image_url",), ("end_image_url",))
    assert "Write a value" in fixes
    _accepts(app_id, base | {"start_image_url": URL})
    _accepts(app_id, base | {"end_image_url": URL})
    _accepts(app_id, base | {"start_image_url": URL, "end_image_url": URL})


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-222")
@pytest.mark.parametrize("task", ["editing", "extension"])
def test_seedance_26_video_tasks_need_a_reference_video(task):
    """Editing and extension report a video prerequisite on both fields."""
    app_id = "bytedance/seedance-2.6/reference-to-video"
    base = {"task": task}
    issues = _issues(app_id, base)
    fixes = _rule(issues, ("task",), ("video_urls",))
    assert {issue.rule_kind for issue in issues} == {"requires"}
    assert "Write a video URL in video_urls" in fixes
    _accepts(app_id, base | {"video_urls": [URL]})
    _accepts(app_id, {"prompt": "A cloud drifts past the horizon."})


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-222")
def test_pixverse_v7_reference_generation_needs_a_visual_reference():
    """fal returned 422 'Provide at least one image_references or video_references entry'
    on 2026-12-21 for the example shape in the API guide.
    """
    app_id = "pixverse/v7/reference-to-video"
    base = {"prompt": "A cloud drifts past the horizon."}
    fixes = _rule(
        _issues(app_id, base | {"audio_references": [{"audio_url": URL}]}),
        ("image_references",),
        ("video_references",),
    )
    assert "Add an entry" in fixes
    _accepts(app_id, base | {"image_references": [{"image_url": URL}]})
    _accepts(app_id, base | {"video_references": [{"video_url": URL}]})


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-222")
def test_pixverse_v7_reference_names_are_unique_across_media():
    """Two references with the same name are reported at both nested fields."""
    app_id = "pixverse/v7/reference-to-video"
    base = {
        "prompt": "Use @lake for the setting.",
        "image_references": [{"image_url": URL, "ref_name": "lake"}],
    }
    fixes = _rule(
        _issues(app_id, base | {"audio_references": [{"audio_url": URL, "ref_name": "lake"}]}),
        ("image_references", 0, "ref_name"),
        ("audio_references", 0, "ref_name"),
    )
    assert "Use a different name" in fixes
    _accepts(app_id, base | {"audio_references": [{"audio_url": URL, "ref_name": "music"}]})


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-222")
def test_topaz_generative_sharpness_requires_starlight_2_7():
    """fal's 2026-12-21 OpenAPI reserves sharpness for Starlight 2.7."""
    app_id = "topaz/upscale/video/generative"
    parameters = {"video_url": URL, "sharpness": 3}
    message = _rule(_issues(app_id, parameters), ("sharpness",), ("model",))
    assert "Leave sharpness empty" in message
    assert "Starlight 2.7" in message
    _accepts(app_id, parameters | {"model": "Starlight 2.7"})
    _accepts(app_id, parameters | {"sharpness": None})
    _accepts(app_id, {"video_url": URL, "model": "Starlight Fast 3"})


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-222")
def test_topaz_generative_ten_bit_output_requires_h265():
    """fal's 2026-12-21 OpenAPI makes ten_bit_output and H264_output mutually exclusive."""
    app_id = "topaz/upscale/video/generative"
    parameters = {"video_url": URL, "ten_bit_output": True, "H264_output": True}
    message = _rule(_issues(app_id, parameters), ("ten_bit_output",), ("H264_output",))
    assert "ten_bit_output" in message
    assert "H264_output" in message
    assert "false" in message
    _accepts(app_id, parameters | {"H264_output": False})
    _accepts(app_id, parameters | {"ten_bit_output": False})


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-223")
@pytest.mark.parametrize(
    ("app_id", "invalid", "corrected", "fields", "message_fragment"),
    [
        (
            "topaz/starlight-2.7",
            {"audio_codec": "AC3", "audio_transfer": "Convert"},
            {"audio_codec": "AAC", "audio_transfer": "Convert"},
            ("audio_codec", "audio_transfer"),
            'Set audio_codec to "AAC"',
        ),
        (
            "topaz/starlight-2.7",
            {"video_encoder": "AV1", "video_profile": "10-bit"},
            {"video_encoder": "AV1", "video_profile": "8-bit"},
            ("video_profile", "video_encoder"),
            "Choose one of them for video_profile",
        ),
        (
            "topaz/hyperion-3-hdr",
            {"video_encoder": "EXR", "output_container": "mov"},
            {"video_encoder": "EXR"},
            ("output_container", "video_encoder"),
            "Leave output_container empty",
        ),
    ],
)
def test_topaz_direct_video_format_rules_name_the_fields_and_the_fix(
    tmp_path, app_id, invalid, corrected, fields, message_fragment
):
    """The 2026-12-21 Topaz format tables specify compatible codecs, profiles and containers."""
    from test_topaz_endpoints import endpoint_parameters

    source = tmp_path / "video.mp4"
    source.write_bytes(b"video")
    base = endpoint_parameters(app_id, source)
    issues = _issues(app_id, base | invalid, "topaz")
    message = _rule(issues, *((field,) for field in fields))
    assert message_fragment in message
    _accepts(app_id, base | corrected, "topaz")
