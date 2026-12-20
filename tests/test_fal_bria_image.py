"""Parameter behavior ported from falx test_bria_image.py (00425e8)."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import httpx
import pytest
from pydantic import ValidationError
from task_support import artifact_bytes

from gevanni.core import FalConfig, JobValidationError, Session
from gevanni.core import Job as CoreJob
from gevanni.core.providers.fal import FalProvider
from gevanni.server import Job

SUPPORTED_APP_IDS = FalProvider.models
config_class_for_app_id = FalProvider.model_for


def validate_parameters(app_id, parameters):
    return FalProvider.validate(Job(app_id=app_id, parameters=parameters))


EDIT = "bria/fibo-2/edit"
GENERATE = "bria/fibo-2/generate"
EXPAND = "bria/fibo-edit-1.5/expand"
GUIDED = "bria/guided-remove-background"
RMBG = "bria/rmbg-3"
IMAGE = "https://example.com/image.png"
MINIMAL = {
    EDIT: {"image_urls": [IMAGE]},
    GENERATE: {},
    EXPAND: {"image_url": IMAGE},
    GUIDED: {},
    RMBG: {"image_url": IMAGE},
}
ASPECT_RATIOS = [
    "1:1",
    "1:2",
    "1:3",
    "1:4",
    "1:5",
    "2:1",
    "2:3",
    "3:1",
    "3:2",
    "3:4",
    "4:1",
    "4:3",
    "4:5",
    "5:1",
    "5:4",
    "9:16",
    "9:21",
    "10:16",
    "16:9",
    "16:10",
    "21:9",
]


def validate(app_id: str, **parameters: Any) -> Any:
    assert app_id in SUPPORTED_APP_IDS
    return validate_parameters(app_id, {**MINIMAL[app_id], **parameters})


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("app_id", "expected"),
    [
        (
            EDIT,
            {
                "image_urls": [IMAGE],
                "instruction": None,
                "vgl": None,
                "mask_url": None,
                "aspect_ratio": None,
                "seed": None,
                "sync_mode": False,
            },
        ),
        (
            GENERATE,
            {
                "prompt": None,
                "image_url": None,
                "vgl": None,
                "style": None,
                "resolution": None,
                "aspect_ratio": "1:1",
                "seed": None,
                "sync_mode": False,
            },
        ),
        (
            EXPAND,
            {
                "image_url": IMAGE,
                "prompt": None,
                "negative_prompt": None,
                "canvas_size": None,
                "original_image_size": None,
                "original_image_location": None,
                "aspect_ratio": None,
                "seed": None,
                "sync_mode": False,
                "return_model_output": False,
                "preserve_alpha": True,
                "retain_original_quality": True,
            },
        ),
        (
            GUIDED,
            {
                "image_url": "https://labs-assets.bria.ai/api-examples/guided-remove-background/yoga_studio_input.jpg",
                "prompt": None,
                "autocrop": False,
                "sync_mode": False,
            },
        ),
        (RMBG, {"image_url": IMAGE, "prompt": None, "sync_mode": False}),
    ],
)
def test_bria_image_defaults_follow_the_input_schema(app_id: str, expected: dict[str, Any]) -> None:
    """Bria image defaults follow the input schema and leave an omitted seed unset."""
    assert validate(app_id).model_dump(exclude={*()}) == expected


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("app_id", [EDIT, GENERATE])
def test_fibo_rejects_explicit_null_seed(app_id: str) -> None:
    """The 2026-12-15 fal OpenAPI allows omission and requires an integer when seed is supplied."""
    with pytest.raises(ValidationError, match="seed"):
        validate(app_id, seed=None)


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", [EDIT, GENERATE])
@pytest.mark.parametrize("seed", [None, 0, 2147483647], ids=["omitted", "minimum", "maximum"])
def test_fibo_core_sends_only_a_written_seed(app_id: str, seed: int | None) -> None:
    """A direct core request omits an unwritten seed and sends a written seed unchanged."""
    parameters = {**MINIMAL[app_id]}
    if seed is not None:
        parameters["seed"] = seed
    expected = {**parameters, "sync_mode": False}
    if app_id == GENERATE:
        expected["aspect_ratio"] = "1:1"
    sent = []

    def respond(request):
        assert request.url.host == "queue.test"
        if request.method == "POST":
            assert request.url.path == "/" + app_id
            sent.append(json.loads(request.content))
            return httpx.Response(200, json={"request_id": "generated", "status": "COMPLETED"})
        return httpx.Response(200, json={"images": [{"url": "data:image/png,result"}]})

    async def exercise():
        async with Session(
            "fal",
            config=FalConfig(api_key="test-key", base_url="https://queue.test"),
            transport=httpx.MockTransport(respond),
        ) as session:
            result = await session.run(CoreJob(app_id=app_id, parameters=parameters))
            assert sent == [expected]
            assert result.status == "completed"
            assert await artifact_bytes(result.artifacts[0]) == b"result"

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", [EDIT, EXPAND, RMBG])
def test_bria_image_required_sources_are_rejected_when_missing(app_id: str) -> None:
    """Bria image required sources are rejected when missing."""
    assert config_class_for_app_id(app_id) is not None
    with pytest.raises(ValidationError, match="image_urls|image_url"):
        validate_parameters(app_id, {})


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", MINIMAL)
def test_bria_image_rejects_unknown_parameters(app_id: str) -> None:
    """Bria image rejects unknown parameters."""
    with pytest.raises(ValidationError, match="unexpected"):
        validate(app_id, unexpected=True)


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", [EDIT, GENERATE, EXPAND])
@pytest.mark.parametrize("seed", [0, 2147483647])
def test_bria_image_accepts_seed_bounds(app_id: str, seed: int) -> None:
    """Bria image accepts seed bounds."""
    assert validate(app_id, seed=seed).seed == seed


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", [EDIT, GENERATE, EXPAND])
@pytest.mark.parametrize("seed", [-1, 2147483648])
def test_bria_image_rejects_seed_outside_bounds(app_id: str, seed: int) -> None:
    """Bria image rejects seed outside bounds."""
    with pytest.raises(ValidationError, match="seed"):
        validate(app_id, seed=seed)


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", [EDIT, GENERATE])
@pytest.mark.parametrize("aspect_ratio", ASPECT_RATIOS)
def test_fibo_2_accepts_documented_aspect_ratios(app_id: str, aspect_ratio: str) -> None:
    """Fibo 2 accepts documented aspect ratios."""
    assert validate(app_id, aspect_ratio=aspect_ratio).aspect_ratio == aspect_ratio


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", [EDIT, GENERATE, EXPAND])
def test_fibo_rejects_unknown_aspect_ratios(app_id: str) -> None:
    """Fibo rejects unknown aspect ratios."""
    with pytest.raises(ValidationError, match="aspect_ratio"):
        validate(app_id, aspect_ratio="7:5")


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("count", [1, 4])
def test_fibo_edit_accepts_source_image_count_bounds(count: int) -> None:
    """Fibo edit accepts source image count bounds."""
    assert validate(EDIT, image_urls=[IMAGE] * count).image_urls == [IMAGE] * count


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("images", [[], [IMAGE] * 5, [123]])
def test_fibo_edit_rejects_invalid_source_images(images: list[Any]) -> None:
    """Fibo edit rejects invalid source images."""
    with pytest.raises(ValidationError, match="image_urls"):
        validate(EDIT, image_urls=images)


@pytest.mark.req("SP-GEVANNI-59")
def test_fibo_edit_limits_masked_requests_to_one_source_image() -> None:
    """Fibo edit limits masked requests to one source image."""
    assert validate(EDIT, mask_url=IMAGE).mask_url == IMAGE
    with pytest.raises(ValidationError, match="mask_url"):
        validate(EDIT, image_urls=[IMAGE, IMAGE], mask_url=IMAGE)


@pytest.mark.req("SP-GEVANNI-59")
def test_fibo_edit_accepts_prompt_as_an_instruction_alias() -> None:
    """Fibo edit accepts prompt as an instruction alias."""
    config = validate(EDIT, prompt="Remove the vase")
    assert config.instruction == "Remove the vase"
    assert "prompt" not in config.model_dump()


@pytest.mark.req("SP-GEVANNI-59")
def test_fibo_edit_requires_an_edit_instruction_in_a_standalone_vgl() -> None:
    """Fibo edit requires an edit instruction in a standalone vgl."""
    config = validate(EDIT, vgl={"edit_instruction": "Remove the vase", "custom": True})
    assert config.model_dump()["vgl"]["custom"] is True
    assert validate(EDIT, instruction="Change the vase", vgl={}).vgl is not None
    with pytest.raises(ValidationError, match="edit_instruction"):
        validate(EDIT, vgl={})


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("style", ["Kodak Film", "Hard Flash", "Hazy Dreamy", "Rough Realism"])
def test_fibo_generate_accepts_styles_with_a_prompt(style: str) -> None:
    """Fibo generate accepts styles with a prompt."""
    assert validate(GENERATE, prompt="A vase", style=style).style == style


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    "parameters",
    [
        {"style": "Kodak Film"},
        {"style": "Hard Flash", "prompt": "A vase", "image_url": IMAGE},
        {"style": "Hard Flash", "prompt": "A vase", "vgl": {}},
        {"vgl": {}, "image_url": IMAGE},
        {"style": "unknown", "prompt": "A vase"},
        {"resolution": "4K"},
    ],
)
def test_fibo_generate_rejects_incompatible_modes_and_invalid_choices(
    parameters: dict[str, Any],
) -> None:
    """Fibo generate rejects incompatible modes and invalid choices."""
    with pytest.raises(ValidationError, match="style|image_url|resolution"):
        validate(GENERATE, **parameters)


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("resolution", ["1K", "2K"])
def test_fibo_generate_accepts_resolution_choices(resolution: str) -> None:
    """Fibo generate accepts resolution choices."""
    assert validate(GENERATE, resolution=resolution).resolution == resolution


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", [EDIT, GENERATE])
def test_fibo_validates_and_serializes_nested_vgl_documents(app_id: str) -> None:
    """Fibo validates and serializes nested vgl documents."""
    vgl = {
        "objects": [{"relationship": "on the table", "number_of_objects": 1}],
        "text_render": [{"text": "FIBO", "color": "red"}],
        "aesthetics": {"composition": "centered"},
        "photographic_characteristics": {"focus": "sharp"},
        "lighting": {"conditions": "sunlight"},
    }
    if app_id == EDIT:
        vgl["edit_instruction"] = "Add a vase"
    config = validate(app_id, vgl=vgl)
    dumped = config.model_dump()["vgl"]
    assert dumped["objects"][0]["relationship"] == "on the table"
    assert dumped["text_render"][0]["text"] == "FIBO"
    assert dumped["lighting"]["conditions"] == "sunlight"
    assert dumped["photographic_characteristics"]["focus"] == "sharp"


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", [EDIT, GENERATE])
@pytest.mark.parametrize(
    "vgl",
    [
        {"objects": [{}]},
        {"objects": [{"relationship": "on table", "number_of_objects": "several"}]},
        {"text_render": [{}]},
        {"text_render": [{"text": 12}]},
        {"lighting": {"conditions": []}},
    ],
)
def test_fibo_rejects_invalid_nested_vgl_content(app_id: str, vgl: dict[str, Any]) -> None:
    """Fibo rejects invalid nested vgl content."""
    with pytest.raises(ValidationError, match="vgl"):
        parameters = {"instruction": "Edit"} if app_id == EDIT else {}
        validate(app_id, vgl=vgl, **parameters)


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("field", ["canvas_size", "original_image_size", "original_image_location"])
@pytest.mark.parametrize("value", [[1], [1, 2, 3], ["wide", 100]])
def test_fibo_expand_requires_integer_pairs(field: str, value: list[Any]) -> None:
    """Fibo expand requires integer pairs."""
    with pytest.raises(ValidationError, match=field):
        validate(EXPAND, aspect_ratio="1:1", **{field: value})


@pytest.mark.req("SP-GEVANNI-59")
def test_fibo_expand_checks_canvas_pairing_and_accepts_negative_placement() -> None:
    """Fibo expand checks canvas pairing and accepts negative placement."""
    config = validate(EXPAND, canvas_size=[5000, 4999], original_image_location=[-10, -20])
    assert config.original_image_location == [-10, -20]
    for parameters in [{"canvas_size": [1000, 1000]}, {"original_image_location": [0, 0]}]:
        with pytest.raises(ValidationError, match="canvas_size|original_image_location"):
            validate(EXPAND, **parameters)


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    "aspect_ratio", ["1:1", "2:3", "3:2", "3:4", "4:3", "4:5", "5:4", "9:16", "16:9"]
)
def test_fibo_expand_aspect_ratio_overrides_source_placement(aspect_ratio: str) -> None:
    """Fibo expand aspect ratio overrides source placement."""
    config = validate(EXPAND, aspect_ratio=aspect_ratio, original_image_location=[-10, 20])
    assert config.aspect_ratio == aspect_ratio


@pytest.mark.req("SP-GEVANNI-59")
def test_fibo_expand_rejects_unsupported_negative_prompts() -> None:
    """Fibo expand rejects unsupported negative prompts."""
    with pytest.raises(ValidationError, match="negative_prompt"):
        validate(EXPAND, negative_prompt="blur")


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", [GUIDED, RMBG])
def test_background_removal_accepts_prompts_and_inline_images(app_id: str) -> None:
    """Background removal accepts prompts and inline images."""
    parameters = {
        "image_url": "data:image/png;base64,aW1hZ2U=",
        "prompt": "only the chair",
        "sync_mode": True,
    }
    if app_id == GUIDED:
        parameters["autocrop"] = True
    assert validate(app_id, **parameters).model_dump(exclude={*()}) == parameters


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    "sources", [{"image_url": IMAGE}, {"vgl": {}}, {"image_url": IMAGE, "vgl": {}}]
)
def test_fibo_style_guidance_identifies_the_sources_that_conflict_with_a_prompt(sources):
    """Give a valid way to keep a style or generate without it when sources are set."""
    session = Session("fal")
    style = {"style": "Kodak Film"}
    with pytest.raises(JobValidationError) as caught:
        session.validate(CoreJob(app_id=GENERATE, parameters=style | sources))

    fields = ("style", "prompt", "image_url", "vgl")
    assert [issue.location for issue in caught.value.issues] == [(f,) for f in fields]
    (message,) = {issue.message for issue in caught.value.issues}
    assert "write prompt and leave both image_url and vgl empty" in message
    assert "Leave style empty and use at most one of image_url and vgl" in message
    source, value = next(iter(sources.items()))
    for repair in (style | {"prompt": "A vase"}, {source: value}):
        assert session.validate(CoreJob(app_id=GENERATE, parameters=repair)).status == "valid"
