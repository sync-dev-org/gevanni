"""Parameter behavior ported from falx test_ideogram_vector.py (00425e8)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from gevanni.core.providers.fal import FalProvider
from gevanni.server import Job

SUPPORTED_APP_IDS = FalProvider.models
config_class_for_app_id = FalProvider.model_for


def validate_parameters(app_id, parameters):
    return FalProvider.validate(Job(app_id=app_id, parameters=parameters))


TEXT = "ideogram/vector/text-to-vector"
IMAGE = "ideogram/vector/image-to-vector"
URL = "https://example.com/image.png"


def config(app_id: str, **parameters: object):
    assert app_id in SUPPORTED_APP_IDS
    defaults = {"prompt": "A playful cat logo."} if app_id == TEXT else {"image_url": URL}
    result = validate_parameters(app_id, {**defaults, **parameters})
    assert result is not None
    return result


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", [TEXT, IMAGE])
def test_vector_registers_and_preserves_defaults(app_id: str) -> None:
    """Vector registers and preserves defaults."""
    result = config(app_id)
    expected = (
        {
            "prompt": "A playful cat logo.",
            "quality": "medium",
            "num_images": 1,
            "aspect_ratio": "auto",
            "seed": None,
            "image_urls": None,
        }
        if app_id == TEXT
        else {"image_url": URL, "mode": "default"}
    )
    assert result.model_dump() == {**expected}
    assert result.seed_field == ("seed" if app_id == TEXT else None)
    assert config_class_for_app_id(app_id) is type(result)
    assert validate_parameters(app_id, result.model_dump()) == result
    with pytest.raises(ValidationError, match="prompt" if app_id == TEXT else "image_url"):
        validate_parameters(app_id, {})


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("field", "values"),
    [
        ("prompt", ["x", "x" * 9500]),
        ("quality", ["low", "medium", "high"]),
        ("num_images", [1, 8]),
        ("seed", [None, 0, 2147483647]),
        ("image_urls", [None, [], [URL] * 5]),
        (
            "aspect_ratio",
            [
                "auto",
                "1:1",
                "1:4",
                "1:3",
                "1:2",
                "9:16",
                "10:16",
                "2:3",
                "3:4",
                "4:5",
                "5:4",
                "4:3",
                "3:2",
                "16:10",
                "16:9",
                "2:1",
                "3:1",
                "4:1",
            ],
        ),
    ],
)
def test_text_to_vector_accepts_enums_and_boundaries(field: str, values: list[object]) -> None:
    """Text to vector accepts enums and boundaries."""
    for value in values:
        assert config(TEXT, **{field: value}).model_dump()[field] == value


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("prompt", ""),
        ("prompt", "x" * 9501),
        ("prompt", None),
        ("quality", "very_low"),
        ("num_images", 0),
        ("num_images", 9),
        ("seed", -1),
        ("seed", 2147483648),
        ("image_urls", [URL] * 6),
        ("aspect_ratio", "5:1"),
        ("mode", "simple"),
    ],
)
def test_text_to_vector_rejects_invalid_fields(field: str, value: object) -> None:
    """Text to vector rejects invalid fields."""
    with pytest.raises(ValidationError, match=field):
        config(TEXT, **{field: value})


@pytest.mark.req("SP-GEVANNI-59")
def test_image_to_vector_accepts_modes_and_rejects_unsupported_fields() -> None:
    """Image to vector accepts modes and rejects unsupported fields."""
    for mode in ["default", "simple"]:
        assert config(IMAGE, mode=mode).mode == mode
    for field, value in [("mode", "complex"), ("image_url", None), ("seed", 1), ("prompt", "x")]:
        with pytest.raises(ValidationError, match=field):
            config(IMAGE, **{field: value})
