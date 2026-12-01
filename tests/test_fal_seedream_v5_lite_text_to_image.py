"""Parameter validation cases adapted from falx test_seedream_v5_lite_text_to_image.py (00425e8)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from gevanni.core.providers._fal_seedream import (
    SeedreamV5LiteImageSize,
    SeedreamV5LiteTextToImageConfig,
)


@pytest.mark.req("SP-GEVANNI-59")
def test_seedream_v5_lite_text_to_image_accepts_minimal_required_fields() -> None:
    """Seedream v5 lite text to image accepts minimal required fields."""
    config = SeedreamV5LiteTextToImageConfig(
        prompt="A crisp editorial photo of a ceramic vase on a lacquer table."
    )
    assert config.prompt == "A crisp editorial photo of a ceramic vase on a lacquer table."
    assert config.image_size == "auto_2K"
    assert config.num_images == 1
    assert config.max_images == 1
    assert config.sync_mode is False
    assert config.enable_safety_checker is True
    assert config.return_byteplus_urls is False


@pytest.mark.req("SP-GEVANNI-59")
def test_seedream_v5_lite_text_to_image_accepts_all_fields() -> None:
    """Seedream v5 lite text to image accepts all fields."""
    config = SeedreamV5LiteTextToImageConfig(
        prompt="A bright product photo with clean typography.",
        image_size="auto_3K",
        num_images=6,
        max_images=6,
        sync_mode=True,
        enable_safety_checker=False,
        return_byteplus_urls=True,
    )
    assert config.model_dump() == {
        "prompt": "A bright product photo with clean typography.",
        "image_size": "auto_3K",
        "num_images": 6,
        "max_images": 6,
        "sync_mode": True,
        "enable_safety_checker": False,
        "output_format": "jpeg",
        "watermark": False,
        "sequential_image_generation": None,
        "return_byteplus_urls": True,
    }


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    "image_size",
    [
        "square_hd",
        "square",
        "portrait_4_3",
        "portrait_16_9",
        "landscape_4_3",
        "landscape_16_9",
        "auto_2K",
        "auto_3K",
        "auto_4K",
    ],
)
def test_seedream_v5_lite_text_to_image_accepts_image_size_presets(image_size: str) -> None:
    """Seedream v5 lite text to image accepts image size presets."""
    config = SeedreamV5LiteTextToImageConfig(
        prompt="A cinematic still life.", image_size=image_size
    )
    assert config.image_size == image_size


@pytest.mark.req("SP-GEVANNI-59")
def test_seedream_v5_lite_text_to_image_accepts_custom_image_size_object() -> None:
    """Seedream v5 lite text to image accepts custom image size object."""
    config = SeedreamV5LiteTextToImageConfig(
        prompt="A cinematic still life.", image_size={"width": 3072, "height": 3072}
    )
    assert config.image_size == SeedreamV5LiteImageSize(width=3072, height=3072)
    assert config.model_dump()["image_size"] == {"width": 3072, "height": 3072}


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("value", [1, 6])
def test_seedream_v5_lite_text_to_image_accepts_num_images_boundaries(value: int) -> None:
    """Seedream v5 lite text to image accepts num images boundaries."""
    config = SeedreamV5LiteTextToImageConfig(
        prompt="A cinematic still life.", num_images=value, max_images=value
    )
    assert config.num_images == value
    assert config.max_images == value


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("payload", "needle"),
    [
        ({}, "prompt"),
        ({"prompt": "A cinematic still life.", "unexpected": True}, "unexpected"),
        ({"prompt": "A cinematic still life.", "image_size": "auto"}, "image_size"),
        (
            {"prompt": "A cinematic still life.", "image_size": {"width": 0, "height": 2048}},
            "width",
        ),
        ({"prompt": "A cinematic still life.", "num_images": 0}, "num_images"),
        ({"prompt": "A cinematic still life.", "max_images": 16}, "max_images"),
        ({"prompt": "A cinematic still life.", "seed": 42}, "seed"),
        (
            {"prompt": "A cinematic still life.", "image_urls": ["https://example.com/input.png"]},
            "image_urls",
        ),
    ],
)
def test_seedream_v5_lite_text_to_image_rejects_invalid_payloads(
    payload: dict[str, object], needle: str
) -> None:
    """Seedream v5 lite text to image rejects invalid payloads."""
    with pytest.raises(ValidationError, match=needle):
        SeedreamV5LiteTextToImageConfig(**payload)
