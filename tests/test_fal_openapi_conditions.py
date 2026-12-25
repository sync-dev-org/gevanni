"""Conditions in fal.ai's public OpenAPI, matched to the endpoints that state them.

Each row of `CONDITIONS` quotes one condition, lists every registered endpoint whose
OpenAPI states it, and pairs a job that breaks it with the closest jobs that keep it.
Source: https://fal.ai/api/openapi/queue/openapi.json?endpoint_id=<endpoint ID>, read for
each listed endpoint on 2026-12-25. No generation API was called to confirm these rows.
"""

from typing import NamedTuple

import pytest
from pydantic import ValidationError

from gevanni.core import Job, ValidationIssue, default_registry, validation_error

FAL = {provider.name: provider for provider in default_registry().all()}["fal"]
URL = "https://example.com/media"
IMAGE = f"{URL}/a.png"

O3_TEXT = [f"fal-ai/kling-video/o3/{tier}/text-to-video" for tier in ("standard", "pro", "4k")]
O3_IMAGE = [f"fal-ai/kling-video/o3/{tier}/image-to-video" for tier in ("standard", "pro", "4k")]
O3_REFERENCE = [
    f"fal-ai/kling-video/o3/{tier}/reference-to-video" for tier in ("standard", "pro", "4k")
]
V3_TEXT = [f"fal-ai/kling-video/v3/{tier}/text-to-video" for tier in ("standard", "pro", "4k")]
V3_IMAGE = [f"fal-ai/kling-video/v3/{tier}/image-to-video" for tier in ("standard", "pro", "4k")]
V3_TURBO = [
    f"fal-ai/kling-video/v3/turbo/{tier}/{mode}-to-video"
    for tier in ("standard", "pro")
    for mode in ("text", "image")
]
SHOT_TYPE_ENDPOINTS = [*O3_TEXT, *O3_IMAGE, *O3_REFERENCE, *V3_TEXT, *V3_IMAGE]
STORYBOARD_ENDPOINTS = [*SHOT_TYPE_ENDPOINTS, *V3_TURBO]
END_FRAME_ENDPOINTS = [*O3_IMAGE, *O3_REFERENCE, *V3_IMAGE]
PRO_EDIT = ["fal-ai/nano-banana-pro/edit", "fal-ai/gemini-3-pro-image-preview/edit"]
FLASH_EDIT = ["fal-ai/nano-banana-2/edit", "fal-ai/gemini-3.1-flash-image-preview/edit"]
NANO_BANANA_3_EDIT = "google/nano-banana-3/edit"
FLUX_UPSCALE = "blackforestlabs/flux-video-upscale"
RIGGING = "hyper3d/rigging"
H3_MAX = [
    "minimax/h3-max/text-to-video",
    "minimax/h3-max/image-to-video",
    "minimax/h3-max/reference-to-video",
    "minimax/h3-max/camera-controls",
    "minimax/h3-max-turbo/text-to-video",
    "minimax/h3-max-turbo/image-to-video",
    "minimax/h3-max-turbo/reference-to-video",
]

REQUIRED_INPUTS = (
    dict.fromkeys([*O3_IMAGE, *(app for app in V3_TURBO if "/image-" in app)], {"image_url": IMAGE})
    | dict.fromkeys(V3_IMAGE, {"start_image_url": IMAGE})
    | dict.fromkeys([*PRO_EDIT, *FLASH_EDIT, NANO_BANANA_3_EDIT], {"prompt": "Paint it blue."})
    | {FLUX_UPSCALE: {"video_url": f"{URL}/a.mp4"}}
    | {RIGGING: {"model_url": f"{URL}/a.glb", "bone_template": "custom"}}
)
HISTORY = [{"role": "user", "parts": [{"type": "text", "text": "A red boat."}]}]
CONTEXT = [{"type": "text", "text": "A red boat."}]


def _shots(*durations: str, prompt: str = "A boat leaves.") -> dict:
    return {"multi_prompt": [{"prompt": prompt, "duration": value} for value in durations]}


def _size(width: int, height: int) -> dict:
    return {"image_urls": [IMAGE], "image_size": {"width": width, "height": height}}


def _bone(**length: float | None) -> dict:
    return {"hierarchy": [{"name": "root", "parent": -1, **length}]}


class Condition(NamedTuple):
    states: str
    endpoints: list[str]
    refused: dict
    locations: list[tuple[str | int, ...]]
    fix: str
    accepted: list[dict]


CONDITIONS = {
    "shot prompt length": Condition(
        "Each shot has its own prompt (at most 512 characters)",
        STORYBOARD_ENDPOINTS,
        _shots("5", prompt="x" * 513),
        [("multi_prompt", 0, "prompt")],
        "at most 512 characters",
        [_shots("5", prompt="x" * 512)],
    ),
    "shot total": Condition(
        "the total duration must not exceed 15s",
        STORYBOARD_ENDPOINTS,
        _shots("8", "8"),
        [("multi_prompt",)],
        "Shorten or remove shots in multi_prompt.",
        [_shots("8", "7")],
    ),
    "shot type": Condition(
        "Requires `shot_type` 'customize'",
        SHOT_TYPE_ENDPOINTS,
        _shots("5") | {"shot_type": "intelligent"},
        [("multi_prompt",), ("shot_type",)],
        'Set shot_type to "customize"',
        [
            _shots("5"),
            _shots("5") | {"shot_type": "customize"},
            {"prompt": "A boat leaves.", "shot_type": "intelligent"},
        ],
    ),
    "end frame": Condition(
        "Not supported with `end_image_url`",
        END_FRAME_ENDPOINTS,
        _shots("5") | {"end_image_url": IMAGE},
        [("multi_prompt",), ("end_image_url",)],
        "Leave multi_prompt or end_image_url empty.",
        [_shots("5"), {"prompt": "A boat leaves.", "end_image_url": IMAGE}],
    ),
    "Pro edit input": Condition(
        "anyOf: image_urls, history or context with minItems 1",
        PRO_EDIT,
        {},
        [("image_urls",), ("history",), ("context",)],
        "Write a value in one of them.",
        [{"image_urls": [IMAGE]}, {"history": HISTORY}, {"context": CONTEXT}],
    ),
    "Pro edit empty lists": Condition(
        "anyOf: image_urls, history or context with minItems 1",
        PRO_EDIT,
        {"image_urls": [], "history": [], "context": []},
        [("image_urls",), ("history",), ("context",)],
        "Write a value in one of them.",
        [{"image_urls": [], "history": HISTORY}],
    ),
    "2 edit input": Condition(
        "anyOf: image_urls, history, context, video_url, audio_url or pdf_url",
        FLASH_EDIT,
        {},
        [
            ("image_urls",),
            ("video_url",),
            ("audio_url",),
            ("pdf_url",),
            ("history",),
            ("context",),
        ],
        "Write a value in one of them.",
        [
            {"image_urls": [IMAGE]},
            {"video_url": f"{URL}/a.mp4"},
            {"audio_url": f"{URL}/a.mp3"},
            {"pdf_url": f"{URL}/a.pdf"},
            {"history": HISTORY},
            {"context": CONTEXT},
        ],
    ),
    "minimum area": Condition(
        "The total area must be between 512x512 and 2048x2048 pixels",
        [NANO_BANANA_3_EDIT],
        _size(511, 512),
        [("image_size", "width"), ("image_size", "height")],
        "Change image_size.width or image_size.height.",
        [_size(512, 512), {"image_urls": [IMAGE], "image_size": "square_hd"}],
    ),
    "maximum area": Condition(
        "The total area must be between 512x512 and 2048x2048 pixels",
        [NANO_BANANA_3_EDIT],
        _size(2049, 2048),
        [("image_size", "width"), ("image_size", "height")],
        "Change image_size.width or image_size.height.",
        [_size(2048, 2048)],
    ),
    "widest ratio": Condition(
        "the aspect ratio between 1:8 and 8:1",
        [NANO_BANANA_3_EDIT],
        _size(4097, 512),
        [("image_size", "width"), ("image_size", "height")],
        "Change image_size.width or image_size.height.",
        [_size(4096, 512)],
    ),
    "tallest ratio": Condition(
        "the aspect ratio between 1:8 and 8:1",
        [NANO_BANANA_3_EDIT],
        _size(512, 4097),
        [("image_size", "width"), ("image_size", "height")],
        "Change image_size.width or image_size.height.",
        [_size(512, 4096)],
    ),
    "size with mask": Condition(
        "Cannot be combined with `mask_url`",
        [NANO_BANANA_3_EDIT],
        {"image_urls": [IMAGE], "image_size": "square_hd", "mask_url": f"{URL}/mask.png"},
        [("image_size",), ("mask_url",)],
        "Leave image_size or mask_url empty.",
        [{"image_urls": [IMAGE], "mask_url": f"{URL}/mask.png"}],
    ),
    "Creative upscale": Condition(
        "Creative (`creativity` 1) allows up to 5x",
        [FLUX_UPSCALE],
        {"upscale_factor": 5.01, "creativity": 1},
        [("upscale_factor",)],
        "less than or equal to 5",
        [{"upscale_factor": 5}, {"upscale_factor": 5, "creativity": 1}],
    ),
    "Precise upscale": Condition(
        "Precise (`creativity` 0) up to 3x",
        [FLUX_UPSCALE],
        {"upscale_factor": 3.01, "creativity": 0},
        [("upscale_factor",), ("creativity",)],
        "Set upscale_factor to 3 or less, or set creativity to 1.",
        [{"upscale_factor": 3, "creativity": 0}],
    ),
    "bone length": Condition(
        "Omit for automatic calculation; explicit null is not accepted.",
        [RIGGING],
        _bone(length=None),
        [("hierarchy", 0, "length")],
        "Input should be a valid number",
        [_bone(), _bone(length=1.5)],
    ),
}
ROWS = [
    pytest.param(condition, app_id, id=f"{name}-{app_id}")
    for name, condition in CONDITIONS.items()
    for app_id in condition.endpoints
]


def _validate(app_id: str, parameters: dict):
    return FAL.validate(Job(app_id=app_id, parameters=REQUIRED_INPUTS.get(app_id, {}) | parameters))


def _issues(app_id: str, parameters: dict) -> tuple[ValidationIssue, ...]:
    with pytest.raises(ValidationError) as caught:
        _validate(app_id, parameters)
    return validation_error(caught.value).issues


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(("condition", "app_id"), ROWS)
def test_job_that_breaks_a_stated_condition_names_the_fields_and_the_fix(condition, app_id):
    """A job breaking a condition in the endpoint's OpenAPI is refused with fields and fix."""
    issues = _issues(app_id, condition.refused)
    assert [issue.location for issue in issues] == condition.locations
    (message,) = {issue.message for issue in issues}
    assert condition.fix in message


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(("condition", "app_id"), ROWS)
def test_job_at_the_edge_of_a_stated_condition_is_accepted(condition, app_id):
    """The closest jobs that keep the condition pass validation on the same endpoint."""
    for parameters in condition.accepted:
        _validate(app_id, parameters)


@pytest.mark.req("SP-GEVANNI-165")
def test_storyboard_conditions_cover_every_registered_kling_o3_and_v3_endpoint():
    """No registered Kling O3 or V3 endpoint with multi_prompt is missing from the table."""
    fields = {
        app_id: model.model_json_schema()["properties"].keys()
        for app_id, model in FAL.models.items()
        if app_id.startswith(("fal-ai/kling-video/o3/", "fal-ai/kling-video/v3/"))
    }
    storyboards = {app_id for app_id, names in fields.items() if "multi_prompt" in names}
    assert storyboards == set(STORYBOARD_ENDPOINTS)
    assert {app for app in storyboards if "shot_type" in fields[app]} == set(SHOT_TYPE_ENDPOINTS)
    assert {app for app in storyboards if "end_image_url" in fields[app]} == set(
        END_FRAME_ENDPOINTS
    )


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("app_id", H3_MAX)
def test_h3_max_job_without_an_expansion_mode_uses_balanced(app_id):
    """prompt_expansion_mode is optional with the default balanced on every H3 Max endpoint."""
    parameters = {"prompt": "A boat leaves."}
    if app_id.endswith("/camera-controls"):
        parameters = {"image_url": IMAGE}
    elif app_id.endswith("/reference-to-video"):
        parameters["reference_image_urls"] = [IMAGE]
    assert _validate(app_id, parameters).prompt_expansion_mode == "balanced"
    schema = FAL.model_for(app_id).model_json_schema()
    assert "prompt_expansion_mode" not in schema["required"]
    assert schema["properties"]["prompt_expansion_mode"]["default"] == "balanced"


@pytest.mark.req("SP-GEVANNI-64")
@pytest.mark.req("SP-GEVANNI-98")
def test_rig_bone_length_schema_offers_only_values_that_validation_takes():
    """The bone length schema shows neither null nor a null default, as validation refuses null."""
    schema = FAL.model_for(RIGGING).parameter_schema()
    node = schema["$defs"]["Hyper3dRigHierarchyNode"]
    length = node["properties"]["length"]
    assert (length["type"], length["exclusiveMinimum"]) == ("number", 0)
    assert "anyOf" not in length and "default" not in length
    assert "length" not in node["required"]
