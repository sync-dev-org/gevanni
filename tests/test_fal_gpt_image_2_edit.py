"""Parameter contracts adapted from falx 00425e8: test_gpt_image_2_edit.py."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from gevanni.core.providers._fal_gpt_image import GptImage2EditConfig, ImageSize


@pytest.mark.req("SP-GEVANNI-59")
def test_gpt_image_2_edit_config_accepts_minimal_required_fields() -> None:
    """Gpt image 2 edit config accepts minimal required fields."""
    config = GptImage2EditConfig(
        prompt="make the scene look like golden hour", image_urls=["https://example.com/input.png"]
    )
    assert config.prompt == "make the scene look like golden hour"
    assert config.image_urls == ["https://example.com/input.png"]
    assert config.image_size == "auto"
    assert config.quality == "high"
    assert config.num_images == 1
    assert config.output_format == "png"
    assert config.background == "auto"
    assert config.output_compression is None
    assert config.enable_safety_checker is True
    assert config.sync_mode is False
    assert config.mask_url is None


@pytest.mark.req("SP-GEVANNI-59")
def test_gpt_image_2_edit_config_accepts_all_fields() -> None:
    """Gpt image 2 edit config accepts all fields."""
    config = GptImage2EditConfig(
        prompt="Replace the background with a tidy studio.",
        image_urls=["https://example.com/input.png", "https://example.com/local-input.png"],
        image_size="landscape_16_9",
        quality="low",
        num_images=4,
        output_format="jpeg",
        background="opaque",
        output_compression=75,
        enable_safety_checker=False,
        sync_mode=True,
        mask_url="https://example.com/mask.png",
    )
    assert config.model_dump() == {
        "prompt": "Replace the background with a tidy studio.",
        "image_size": "landscape_16_9",
        "quality": "low",
        "num_images": 4,
        "output_format": "jpeg",
        "background": "opaque",
        "output_compression": 75,
        "enable_safety_checker": False,
        "sync_mode": True,
        "image_urls": ["https://example.com/input.png", "https://example.com/local-input.png"],
        "mask_url": "https://example.com/mask.png",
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
        "auto",
    ],
)
def test_gpt_image_2_edit_config_accepts_image_size_presets(image_size: str) -> None:
    """Gpt image 2 edit config accepts image size presets."""
    config = GptImage2EditConfig(
        prompt="make the scene look like golden hour",
        image_urls=["https://example.com/input.png"],
        image_size=image_size,
    )
    assert config.image_size == image_size


@pytest.mark.req("SP-GEVANNI-59")
def test_gpt_image_2_edit_config_accepts_image_size_object() -> None:
    """Gpt image 2 edit config accepts image size object."""
    config = GptImage2EditConfig(
        prompt="make the scene look like golden hour",
        image_urls=["https://example.com/input.png"],
        image_size={"width": 1280, "height": 720},
    )
    assert config.image_size == ImageSize(width=1280, height=720)
    assert config.model_dump()["image_size"] == {"width": 1280, "height": 720}


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("quality", ["auto", "low", "medium", "high"])
def test_gpt_image_2_edit_config_accepts_quality_enum(quality: str) -> None:
    """Gpt image 2 edit config accepts quality enum."""
    config = GptImage2EditConfig(
        prompt="make the scene look like golden hour",
        image_urls=["https://example.com/input.png"],
        quality=quality,
    )
    assert config.quality == quality


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("num_images", [1, 10])
def test_gpt_image_2_edit_config_accepts_num_images_boundaries(num_images: int) -> None:
    """Gpt image 2 edit config accepts num images boundaries."""
    config = GptImage2EditConfig(
        prompt="make the scene look like golden hour",
        image_urls=["https://example.com/input.png"],
        num_images=num_images,
    )
    assert config.num_images == num_images


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("image_count", [0, 16])
def test_gpt_image_2_edit_config_accepts_image_urls_boundaries(image_count: int) -> None:
    """Gpt image 2 edit config accepts image urls boundaries."""
    image_urls = [f"https://example.com/input-{index}.png" for index in range(image_count)]
    config = GptImage2EditConfig(prompt="make it warm", image_urls=image_urls)
    assert config.image_urls == image_urls


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("prompt", ["a", "x" * 32000], ids=["minimum", "maximum"])
def test_gpt_image_2_edit_config_accepts_prompt_length_boundaries(prompt: str) -> None:
    """Gpt image 2 edit config accepts prompt length boundaries."""
    config = GptImage2EditConfig(prompt=prompt, image_urls=["https://example.com/input.png"])
    assert config.prompt == prompt


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("output_compression", [None, 0, 100])
def test_gpt_image_2_edit_config_accepts_output_compression_boundaries(
    output_compression: int | None,
) -> None:
    """Gpt image 2 edit config accepts output compression boundaries."""
    config = GptImage2EditConfig(
        prompt="make it warm",
        image_urls=["https://example.com/input.png"],
        output_format="jpeg",
        output_compression=output_compression,
    )
    assert config.output_compression == output_compression


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("payload", "needle"),
    [
        ({}, "prompt"),
        ({"prompt": "make it warm"}, "image_urls"),
        (
            {
                "prompt": "make it warm",
                "image_urls": [f"https://example.com/input-{index}.png" for index in range(17)],
            },
            "image_urls",
        ),
        ({"prompt": "", "image_urls": ["https://example.com/input.png"]}, "prompt"),
        (
            {
                "prompt": "make it warm",
                "image_urls": ["https://example.com/input.png"],
                "unexpected": True,
            },
            "unexpected",
        ),
        (
            {
                "prompt": "make it warm",
                "image_urls": ["https://example.com/input.png"],
                "quality": "ultra",
            },
            "quality",
        ),
        (
            {
                "prompt": "make it warm",
                "image_urls": ["https://example.com/input.png"],
                "num_images": 0,
            },
            "num_images",
        ),
        (
            {
                "prompt": "make it warm",
                "image_urls": ["https://example.com/input.png"],
                "num_images": 11,
            },
            "num_images",
        ),
        (
            {
                "prompt": "make it warm",
                "image_urls": ["https://example.com/input.png"],
                "output_format": "gif",
            },
            "output_format",
        ),
        ({"prompt": "make it warm", "image_urls": [], "background": "invalid"}, "background"),
        (
            {"prompt": "make it warm", "image_urls": [], "output_compression": -1},
            "output_compression",
        ),
        (
            {"prompt": "make it warm", "image_urls": [], "output_compression": 101},
            "output_compression",
        ),
        (
            {
                "prompt": "make it warm",
                "image_urls": ["https://example.com/input.png"],
                "image_size": "cinemascope",
            },
            "image_size",
        ),
        (
            {
                "prompt": "make it warm",
                "image_urls": ["https://example.com/input.png"],
                "image_size": {"width": 1280, "height": 720, "unit": "px"},
            },
            "unit",
        ),
    ],
)
def test_gpt_image_2_edit_config_rejects_invalid_payloads(
    payload: dict[str, object], needle: str
) -> None:
    """Gpt image 2 edit config rejects invalid payloads."""
    with pytest.raises(ValidationError, match=needle):
        GptImage2EditConfig(**payload)
