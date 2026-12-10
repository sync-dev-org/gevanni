"""Parameter contracts adapted from falx 00425e8: test_gpt_image_schema.py."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from gevanni.core.providers.fal import FalProvider
from gevanni.server import Job

config_class_for_app_id = FalProvider.model_for


def validate_parameters(app_id, parameters):
    return FalProvider.validate(Job(app_id=app_id, parameters=parameters))


APP_IDS = [
    "openai/gpt-image-2",
    "openai/gpt-image-2/edit",
    "openai/gpt-image-2.5/flare/text-to-image",
    "openai/gpt-image-2.5/flare/edit",
    "openai/gpt-image-2.5/sunburst/text-to-image",
    "openai/gpt-image-2.5/sunburst/edit",
]


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", APP_IDS)
@pytest.mark.parametrize(
    ("image_size", "expected"),
    [
        ({}, {"width": 1024, "height": 1024}),
        ({"width": 2048}, {"width": 2048, "height": 1024}),
        ({"width": 3072}, {"width": 3072, "height": 1024}),
        ({"width": 3840, "height": 2160}, {"width": 3840, "height": 2160}),
    ],
)
def test_gpt_image_accepts_custom_size_defaults_and_boundaries(
    app_id: str, image_size: dict[str, int], expected: dict[str, int]
) -> None:
    """Accepts the 1024 px default and sizes within the stated edge, area and 3:1 ratio."""
    parameters: dict[str, object] = {"prompt": "a cat", "image_size": image_size}
    if app_id.endswith("/edit"):
        parameters["image_urls"] = ["https://example.com/input.png"]
    config = validate_parameters(app_id, parameters)
    assert config is not None
    assert config.model_dump()["image_size"] == expected


TEXT_APP_IDS = [app_id for app_id in APP_IDS if not app_id.endswith("/edit")]
EDIT_APP_IDS = [app_id for app_id in APP_IDS if app_id.endswith("/edit")]
SIDE_CASES = [(app_id, value) for app_id in APP_IDS for value in (-1, 0)] + [
    (app_id, value) for app_id in TEXT_APP_IDS for value in (1000, 3856)
]


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(("app_id", "value"), SIDE_CASES)
@pytest.mark.parametrize("dimension", ["width", "height"])
def test_gpt_image_rejects_custom_size_outside_api_bounds(
    app_id: str, dimension: str, value: int
) -> None:
    """Rejects a side that is not positive; text-to-image also one off 16 px steps or over 3840.

    Edits keep only the positive side: fal's backend took 1000 px and 3856 px edit sides when
    called directly on 2026-12-10 (probes 46, 47, 50, 51, 54 and 55).
    """
    image_size = {"width": 1024, "height": 1024, dimension: value}
    parameters: dict[str, object] = {"prompt": "a cat", "image_size": image_size}
    if app_id.endswith("/edit"):
        parameters["image_urls"] = ["https://example.com/input.png"]
    with pytest.raises(ValidationError, match=dimension):
        validate_parameters(app_id, parameters)


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", TEXT_APP_IDS)
def test_gpt_image_schema_describes_optional_custom_size_dimensions(app_id: str) -> None:
    """Gpt image schema describes optional custom size dimensions."""
    config_class = config_class_for_app_id(app_id)
    assert config_class is not None
    image_size = config_class.model_json_schema()["$defs"]["ImageSize"]
    assert image_size.get("required", []) == []
    for dimension in ("width", "height"):
        field = image_size["properties"][dimension]
        assert field["default"] == 1024
        assert field["exclusiveMinimum"] == 0
        assert field["maximum"] == 3840
        assert field["multipleOf"] == 16


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("app_id", EDIT_APP_IDS)
def test_gpt_image_edit_schema_describes_the_sides_the_backend_takes(app_id: str) -> None:
    """An edit's custom size keeps the 1024 px default and fal's OpenAPI bound of 14142 px.

    fal's backend took edit sides past 3840 px and off 16 px steps when called directly on
    2026-12-10 (probes 46-57), so the edit size declares no 16 px step.
    """
    image_size = config_class_for_app_id(app_id).model_json_schema()["$defs"]["EditImageSize"]
    for dimension in ("width", "height"):
        field = image_size["properties"][dimension]
        assert (field["default"], field["exclusiveMinimum"], field["maximum"]) == (1024, 0, 14142)
        assert "multipleOf" not in field
