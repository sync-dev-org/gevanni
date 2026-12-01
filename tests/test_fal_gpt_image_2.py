"""Parameter contracts adapted from falx 00425e8: test_gpt_image_2.py."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from gevanni.core.providers._fal_gpt_image import GptImage2Config, ImageSize


@pytest.mark.req("SP-GEVANNI-59")
def test_gpt_image_2_config_accepts_minimal_required_fields() -> None:
    """Gpt image 2 config accepts minimal required fields."""
    config = GptImage2Config(prompt="a cat on a mat")
    assert config.prompt == "a cat on a mat"
    assert config.image_size == "landscape_4_3"
    assert config.quality == "high"
    assert config.num_images == 1
    assert config.output_format == "png"
    assert config.background == "auto"
    assert config.output_compression is None
    assert config.enable_safety_checker is True
    assert config.sync_mode is False


@pytest.mark.req("SP-GEVANNI-59")
def test_gpt_image_2_config_accepts_all_fields() -> None:
    """Gpt image 2 config accepts all fields."""
    config = GptImage2Config(
        prompt="A crisp product photo of a ceramic coffee dripper.",
        image_size="portrait_4_3",
        quality="medium",
        num_images=4,
        output_format="webp",
        background="transparent",
        output_compression=80,
        enable_safety_checker=False,
        sync_mode=True,
    )
    assert config.model_dump() == {
        "prompt": "A crisp product photo of a ceramic coffee dripper.",
        "image_size": "portrait_4_3",
        "quality": "medium",
        "num_images": 4,
        "output_format": "webp",
        "background": "transparent",
        "output_compression": 80,
        "enable_safety_checker": False,
        "sync_mode": True,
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
def test_gpt_image_2_config_accepts_image_size_presets(image_size: str) -> None:
    """Gpt image 2 config accepts image size presets."""
    config = GptImage2Config(prompt="a cat on a mat", image_size=image_size)
    assert config.image_size == image_size


@pytest.mark.req("SP-GEVANNI-59")
def test_gpt_image_2_config_accepts_image_size_object() -> None:
    """Gpt image 2 config accepts image size object."""
    config = GptImage2Config(prompt="a cat on a mat", image_size={"width": 1280, "height": 720})
    assert config.image_size == ImageSize(width=1280, height=720)
    assert config.model_dump()["image_size"] == {"width": 1280, "height": 720}


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("quality", ["auto", "low", "medium", "high"])
def test_gpt_image_2_config_accepts_quality_enum(quality: str) -> None:
    """Gpt image 2 config accepts quality enum."""
    config = GptImage2Config(prompt="a cat on a mat", quality=quality)
    assert config.quality == quality


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("num_images", [1, 10])
def test_gpt_image_2_config_accepts_num_images_boundaries(num_images: int) -> None:
    """Gpt image 2 config accepts num images boundaries."""
    config = GptImage2Config(prompt="a cat on a mat", num_images=num_images)
    assert config.num_images == num_images


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("prompt", ["a", "x" * 32000], ids=["minimum", "maximum"])
def test_gpt_image_2_config_accepts_prompt_length_boundaries(prompt: str) -> None:
    """Gpt image 2 config accepts prompt length boundaries."""
    config = GptImage2Config(prompt=prompt)
    assert config.prompt == prompt


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("output_compression", [None, 0, 100])
def test_gpt_image_2_config_accepts_output_compression_boundaries(
    output_compression: int | None,
) -> None:
    """Gpt image 2 config accepts output compression boundaries."""
    config = GptImage2Config(
        prompt="a cat", output_format="webp", output_compression=output_compression
    )
    assert config.output_compression == output_compression


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("payload", "needle"),
    [
        ({}, "prompt"),
        ({"prompt": ""}, "prompt"),
        ({"prompt": "x" * 32001}, "prompt"),
        ({"prompt": "a cat", "unexpected": True}, "unexpected"),
        ({"prompt": "a cat", "quality": "ultra"}, "quality"),
        ({"prompt": "a cat", "num_images": 0}, "num_images"),
        ({"prompt": "a cat", "num_images": 11}, "num_images"),
        ({"prompt": "a cat", "output_format": "gif"}, "output_format"),
        ({"prompt": "a cat", "background": "invalid"}, "background"),
        ({"prompt": "a cat", "output_compression": -1}, "output_compression"),
        ({"prompt": "a cat", "output_compression": 101}, "output_compression"),
        ({"prompt": "a cat", "image_size": "cinemascope"}, "image_size"),
        ({"prompt": "a cat", "image_size": {"width": 1280, "height": 720, "unit": "px"}}, "unit"),
    ],
)
def test_gpt_image_2_config_rejects_invalid_payloads(
    payload: dict[str, object], needle: str
) -> None:
    """Gpt image 2 config rejects invalid payloads."""
    with pytest.raises(ValidationError, match=needle):
        GptImage2Config(**payload)
