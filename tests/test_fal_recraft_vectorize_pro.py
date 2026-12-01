"""Parameter behavior ported from falx test_recraft_vectorize_pro.py (00425e8)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from gevanni.core.providers._fal_recraft import RecraftVectorizeProConfig

APP_ID = "recraft/vectorize/pro"
IMAGE_URL = "https://example.com/input.png"


@pytest.mark.req("SP-GEVANNI-59")
def test_recraft_vectorize_pro_accepts_required_image_with_api_defaults() -> None:
    """Recraft vectorize pro accepts required image with api defaults."""
    config = RecraftVectorizeProConfig(image_url=IMAGE_URL)
    assert config.model_dump() == {
        "image_url": IMAGE_URL,
        "enable_safety_checker": True,
        "shape_stacking": "hierarchical",
    }
    assert set(config.model_json_schema()["required"]) == {"image_url"}


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("shape_stacking", ["hierarchical", "cut_out"])
def test_recraft_vectorize_pro_accepts_layering_modes(shape_stacking: str) -> None:
    """Recraft vectorize pro accepts layering modes."""
    config = RecraftVectorizeProConfig(
        image_url=IMAGE_URL, enable_safety_checker=False, shape_stacking=shape_stacking
    )
    assert config.model_dump() == {
        "image_url": IMAGE_URL,
        "enable_safety_checker": False,
        "shape_stacking": shape_stacking,
    }


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("parameters", "needle"),
    [
        ({}, "image_url"),
        ({"image_url": None}, "image_url"),
        ({"shape_stacking": "flat"}, "shape_stacking"),
        ({"shape_stacking": None}, "shape_stacking"),
        ({"enable_safety_checker": None}, "enable_safety_checker"),
        ({"unexpected": True}, "unexpected"),
    ],
)
def test_recraft_vectorize_pro_rejects_invalid_parameters(
    parameters: dict[str, object], needle: str
) -> None:
    """Recraft vectorize pro rejects invalid parameters."""
    payload = {"image_url": IMAGE_URL, **parameters}
    if not parameters:
        payload.pop("image_url")
    with pytest.raises(ValidationError, match=needle):
        RecraftVectorizeProConfig.model_validate(payload)
