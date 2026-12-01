"""Parameter validation cases adapted from falx test_seedream_v5_pro_layerize.py (00425e8)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from gevanni.core.providers._fal_seedream import SeedreamV5ProLayerizeConfig

APP_ID = "bytedance/seedream/v5/pro/layerize"


@pytest.mark.req("SP-GEVANNI-59")
def test_seedream_v5_pro_layerize_accepts_minimal_required_fields() -> None:
    """Seedream v5 pro layerize accepts minimal required fields."""
    config = SeedreamV5ProLayerizeConfig(image_url="https://example.com/input.webp")
    assert config.model_dump() == {
        "prompt": "",
        "image_url": "https://example.com/input.webp",
        "image_size": "auto",
        "output_format": "png",
        "watermark": False,
        "sync_mode": False,
        "enable_safety_checker": True,
        "enhance_prompt_mode": "standard",
    }


@pytest.mark.req("SP-GEVANNI-59")
def test_seedream_v5_pro_layerize_accepts_all_fields() -> None:
    """Seedream v5 pro layerize accepts all fields."""
    config = SeedreamV5ProLayerizeConfig(
        prompt="Separate the foreground product from the background.",
        image_url="https://example.com/product.png",
        image_size="auto_1.5K",
        output_format="jpeg",
        watermark=True,
        sync_mode=True,
        enable_safety_checker=False,
        enhance_prompt_mode="fast",
    )
    assert config.model_dump() == {
        "prompt": "Separate the foreground product from the background.",
        "image_url": "https://example.com/product.png",
        "image_size": "auto_1.5K",
        "output_format": "jpeg",
        "watermark": True,
        "sync_mode": True,
        "enable_safety_checker": False,
        "enhance_prompt_mode": "fast",
    }


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("image_size", ["auto", "auto_1K", "auto_1.5K", "auto_2K"])
def test_seedream_v5_pro_layerize_accepts_image_size_enum(image_size: str) -> None:
    """Seedream v5 pro layerize accepts image size enum."""
    config = SeedreamV5ProLayerizeConfig(
        image_url="https://example.com/input.webp", image_size=image_size
    )
    assert config.image_size == image_size


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("enhance_prompt_mode", ["standard", "fast"])
def test_seedream_v5_pro_layerize_accepts_enhance_prompt_mode_enum(
    enhance_prompt_mode: str,
) -> None:
    """Seedream v5 pro layerize accepts enhance prompt mode enum."""
    config = SeedreamV5ProLayerizeConfig(
        image_url="https://example.com/input.webp", enhance_prompt_mode=enhance_prompt_mode
    )
    assert config.enhance_prompt_mode == enhance_prompt_mode


@pytest.mark.req("SP-GEVANNI-59")
def test_seedream_v5_pro_layerize_schema_matches_required_and_defaults() -> None:
    """Seedream v5 pro layerize schema matches required and defaults."""
    schema = SeedreamV5ProLayerizeConfig.model_json_schema()
    assert schema["required"] == ["image_url"]
    assert schema["properties"]["prompt"]["default"] == ""
    assert schema["properties"]["image_size"]["default"] == "auto"
    assert schema["properties"]["sync_mode"]["default"] is False
    assert schema["properties"]["enable_safety_checker"]["default"] is True
    assert schema["properties"]["enhance_prompt_mode"]["default"] == "standard"


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("payload", "needle"),
    [
        ({}, "image_url"),
        ({"image_url": None}, "image_url"),
        ({"image_url": "https://example.com/product.png", "prompt": None}, "prompt"),
        ({"image_url": "https://example.com/product.png", "image_size": "square"}, "image_size"),
        (
            {"image_url": "https://example.com/product.png", "enhance_prompt_mode": "quality"},
            "enhance_prompt_mode",
        ),
        ({"image_url": "https://example.com/product.png", "unexpected": True}, "unexpected"),
    ],
)
def test_seedream_v5_pro_layerize_rejects_invalid_payloads(
    payload: dict[str, object], needle: str
) -> None:
    """Seedream v5 pro layerize rejects invalid payloads."""
    with pytest.raises(ValidationError, match=needle):
        SeedreamV5ProLayerizeConfig.model_validate(payload)
