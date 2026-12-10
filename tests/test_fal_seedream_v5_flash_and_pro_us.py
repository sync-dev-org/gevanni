"""Parameter validation cases adapted from falx test_seedream_v5_flash_and_pro_us.py (00425e8)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from gevanni.core.providers.fal import FalProvider
from gevanni.server import Job


def validate_parameters(app_id, parameters):
    return FalProvider.validate(Job(app_id=app_id, parameters=parameters))


FLASH_TEXT = "bytedance/seedream/v5/flash/text-to-image"
FLASH_EDIT = "bytedance/seedream/v5/flash/edit"
FLASH_LAYERIZE = "bytedance/seedream/v5/flash/layerize"
PRO_US_TEXT = "bytedance/seedream/v5/pro/us/text-to-image"
PRO_US_EDIT = "bytedance/seedream/v5/pro/us/edit"
GENERATION_APP_IDS = (FLASH_TEXT, FLASH_EDIT, PRO_US_TEXT, PRO_US_EDIT)
APP_IDS = (*GENERATION_APP_IDS, FLASH_LAYERIZE)
PRESETS = (
    "square_hd",
    "square",
    "portrait_4_3",
    "portrait_16_9",
    "landscape_4_3",
    "landscape_16_9",
    "auto_1K",
    "auto_1.5K",
    "auto_2K",
)


def _parameters(app_id: str) -> dict[str, object]:
    if app_id == FLASH_LAYERIZE:
        return {"image_url": "https://example.com/input.png"}
    parameters: dict[str, object] = {"prompt": "A ceramic vase."}
    if app_id.endswith("/edit"):
        parameters["image_urls"] = ["https://example.com/input.png"]
    return parameters


def _defaults(app_id: str) -> dict[str, object]:
    defaults: dict[str, object] = {
        "image_size": "auto_2K",
        "num_images": 1,
        "output_format": "jpeg",
        "watermark": False,
        "sync_mode": False,
        "enable_safety_checker": True,
    }
    if app_id == FLASH_LAYERIZE:
        defaults.update(prompt="", image_size="auto", output_format="png")
        defaults.pop("num_images")
    if app_id.endswith("/edit"):
        defaults["background"] = "opaque"
    if "/pro/us/" in app_id:
        defaults["enhance_prompt_mode"] = "standard"
    return defaults


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", APP_IDS)
def test_seedream_flash_and_pro_us_validate_defaults_and_discriminator(app_id: str) -> None:
    """Seedream flash and pro us validate defaults and discriminator."""
    config_class = FalProvider.model_for(app_id)
    assert config_class is not None
    config = validate_parameters(app_id, {**_parameters(app_id)})
    assert isinstance(config, config_class)
    assert config.seed_field is None
    assert config.model_dump() == {**_defaults(app_id), **_parameters(app_id)}


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", GENERATION_APP_IDS)
@pytest.mark.parametrize("image_size", PRESETS)
def test_seedream_flash_and_pro_us_accept_size_presets(app_id: str, image_size: str) -> None:
    """Seedream flash and pro us accept size presets."""
    config = validate_parameters(app_id, {**_parameters(app_id), "image_size": image_size})
    assert config is not None
    assert config.model_dump()["image_size"] == image_size


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", GENERATION_APP_IDS)
def test_seedream_flash_and_pro_us_accept_generation_boundaries_and_options(app_id: str) -> None:
    """Seedream flash and pro us accept generation boundaries and options."""
    parameters = {
        **_parameters(app_id),
        "image_size": {"width": 1024, "height": 1024},
        "num_images": 6,
        "output_format": "png",
        "watermark": True,
        "sync_mode": True,
        "enable_safety_checker": False,
    }
    if app_id.endswith("/edit"):
        parameters["background"] = "transparent"
    if "/pro/us/" in app_id:
        parameters["enhance_prompt_mode"] = "fast"
    config = validate_parameters(app_id, parameters)
    assert config is not None
    assert config.model_dump() == {**_defaults(app_id), **parameters}


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", GENERATION_APP_IDS)
@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("num_images", 0),
        ("num_images", 7),
        ("image_size", "auto_3K"),
        ("image_size", {"width": 0, "height": 1024}),
        ("image_size", {"width": 1024, "height": 0}),
        ("image_size", {"width": 14143, "height": 1024}),
        ("image_size", {"width": 1024, "height": 14143}),
        ("output_format", "webp"),
    ],
)
def test_seedream_flash_and_pro_us_reject_invalid_generation_options(
    app_id: str, field: str, value: object
) -> None:
    """Seedream flash and pro us reject invalid generation options."""
    with pytest.raises(ValidationError, match=field):
        validate_parameters(app_id, {**_parameters(app_id), field: value})


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", (FLASH_EDIT, PRO_US_EDIT))
@pytest.mark.parametrize("count", (0, 11))
def test_seedream_flash_and_pro_us_edits_preserve_reference_array_shape(
    app_id: str, count: int
) -> None:
    """Seedream flash and pro us edits preserve reference array shape."""
    references = [f"https://example.com/{index}.png" for index in range(count)]
    config = validate_parameters(app_id, {**_parameters(app_id), "image_urls": references})
    assert config is not None
    assert config.model_dump()["image_urls"] == references


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", APP_IDS)
@pytest.mark.parametrize("field", ("seed", "unexpected"))
def test_seedream_flash_and_pro_us_reject_unsupported_fields(app_id: str, field: str) -> None:
    """Seedream flash and pro us reject unsupported fields."""
    with pytest.raises(ValidationError, match=field):
        validate_parameters(app_id, {**_parameters(app_id), field: 42})


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("app_id", "field"),
    [(app_id, "prompt") for app_id in GENERATION_APP_IDS]
    + [(FLASH_EDIT, "image_urls"), (PRO_US_EDIT, "image_urls"), (FLASH_LAYERIZE, "image_url")],
)
def test_seedream_flash_and_pro_us_reject_missing_required_inputs(app_id: str, field: str) -> None:
    """Seedream flash and pro us reject missing required inputs."""
    parameters = _parameters(app_id)
    parameters.pop(field)
    with pytest.raises(ValidationError, match=field):
        validate_parameters(app_id, parameters)


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("app_id", "field", "value"),
    [
        (FLASH_TEXT, "background", "opaque"),
        (FLASH_TEXT, "enhance_prompt_mode", "fast"),
        (FLASH_EDIT, "enhance_prompt_mode", "fast"),
        (FLASH_EDIT, "background", "auto"),
        (PRO_US_TEXT, "background", "opaque"),
        (PRO_US_TEXT, "enhance_prompt_mode", "invalid"),
        (PRO_US_EDIT, "enhance_prompt_mode", "invalid"),
        (PRO_US_EDIT, "background", "auto"),
        (FLASH_LAYERIZE, "image_size", "auto_3K"),
        (FLASH_LAYERIZE, "enhance_prompt_mode", "fast"),
        (FLASH_LAYERIZE, "output_format", "webp"),
        (FLASH_LAYERIZE, "num_images", 1),
    ],
)
def test_seedream_flash_and_pro_us_reject_options_not_supported_by_endpoint(
    app_id: str, field: str, value: object
) -> None:
    """Seedream flash and pro us reject options not supported by endpoint."""
    with pytest.raises(ValidationError, match=field):
        validate_parameters(app_id, {**_parameters(app_id), field: value})


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("image_size", ("auto", "auto_1K", "auto_1.5K", "auto_2K"))
@pytest.mark.parametrize("output_format", ("jpeg", "png"))
def test_seedream_flash_layerize_accepts_resolution_and_base_image_format(
    image_size: str, output_format: str
) -> None:
    """Seedream flash layerize accepts resolution and base image format."""
    parameters = {
        "image_url": "https://example.com/input.png",
        "prompt": "Separate the vase.",
        "image_size": image_size,
        "output_format": output_format,
        "watermark": True,
        "sync_mode": True,
        "enable_safety_checker": False,
    }
    config = validate_parameters(FLASH_LAYERIZE, parameters)
    assert config is not None
    assert config.model_dump() == {**parameters}
