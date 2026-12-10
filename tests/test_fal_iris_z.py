"""Parameter behavior ported from falx test_iris_z.py (00425e8)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from gevanni.core.providers._fal_models import FalModel
from gevanni.core.providers.fal import FalProvider
from gevanni.server import Job

config_class_for_app_id = FalProvider.model_for


def validate_parameters(app_id, parameters):
    return FalProvider.validate(Job(app_id=app_id, parameters=parameters))


DEPTH_APP_IDS = ["speridlabs/iris-z", "speridlabs/iris-z/small"]
DEPTH_TO_IMAGE_APP_IDS = [f"{app_id}/depth-to-image" for app_id in DEPTH_APP_IDS]
TEXT_APP_IDS = [
    f"{app_id}/{mode}" for app_id in DEPTH_APP_IDS for mode in ("text-to-image", "text-to-rgbd")
]
APP_IDS = DEPTH_APP_IDS + DEPTH_TO_IMAGE_APP_IDS + TEXT_APP_IDS
DEPTH_PARAMETERS = {"image_url": "https://example.com/image.png"}
DEPTH_DEFAULTS = {
    **DEPTH_PARAMETERS,
    "resolution": "auto",
    "num_inference_steps": 4,
    "ensemble_size": 1,
    "seed": None,
    "enable_safety_checker": True,
}
GENERATION_DEFAULTS = {
    "num_inference_steps": 50,
    "guidance_scale": None,
    "seed": None,
    "output_format": "png",
    "enable_safety_checker": True,
}
DEPTH_TO_IMAGE_PARAMETERS = {"depth_image_url": "https://example.com/depth.png"}
DEPTH_TO_IMAGE_DEFAULTS = {
    **DEPTH_TO_IMAGE_PARAMETERS,
    "depth_format": "colorized",
    "prompt": "",
    "resolution": "1024",
    **GENERATION_DEFAULTS,
}
TEXT_PARAMETERS = {"prompt": "A lighthouse above the waves."}
TEXT_DEFAULTS = {**TEXT_PARAMETERS, "image_size": "square_hd", **GENERATION_DEFAULTS}
CASES = (
    [(app_id, DEPTH_PARAMETERS, DEPTH_DEFAULTS) for app_id in DEPTH_APP_IDS]
    + [
        (app_id, DEPTH_TO_IMAGE_PARAMETERS, DEPTH_TO_IMAGE_DEFAULTS)
        for app_id in DEPTH_TO_IMAGE_APP_IDS
    ]
    + [(app_id, TEXT_PARAMETERS, TEXT_DEFAULTS) for app_id in TEXT_APP_IDS]
)


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(("app_id", "parameters", "expected"), CASES)
def test_iris_z_validates_required_input_and_preserves_defaults(
    app_id: str, parameters: dict[str, object], expected: dict[str, object]
) -> None:
    """Iris z validates required input and preserves defaults."""
    config = validate_parameters(app_id, parameters)
    assert isinstance(config, FalModel)
    assert config.model_dump() == {**expected}
    parsed = validate_parameters(app_id, {**parameters})
    assert type(parsed) is type(config)
    assert config.seed_field == "seed"


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", APP_IDS)
def test_iris_z_rejects_missing_required_input(app_id: str) -> None:
    """Iris z rejects missing required input."""
    with pytest.raises(ValidationError):
        validate_parameters(app_id, {})


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(("app_id", "parameters", "expected"), CASES)
@pytest.mark.parametrize("seed", [None, -1, 0, 2**40])
def test_iris_z_accepts_unbounded_nullable_seeds(
    app_id: str, parameters: dict[str, object], expected: dict[str, object], seed: int | None
) -> None:
    """Iris z accepts unbounded nullable seeds."""
    config = validate_parameters(app_id, {**parameters, "seed": seed})
    assert isinstance(config, FalModel)
    assert config.seed == seed


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", DEPTH_APP_IDS)
@pytest.mark.parametrize("resolution", ["auto", "512", "1024"])
def test_iris_z_depth_accepts_resolutions_and_sampling_boundaries(
    app_id: str, resolution: str
) -> None:
    """Iris z depth accepts resolutions and sampling boundaries."""
    config = validate_parameters(
        app_id,
        {
            **DEPTH_PARAMETERS,
            "resolution": resolution,
            "num_inference_steps": 16,
            "ensemble_size": 10,
            "enable_safety_checker": False,
        },
    )
    assert isinstance(config, FalModel)
    assert config.resolution == resolution
    assert config.num_inference_steps == 16
    assert config.ensemble_size == 10
    assert config.enable_safety_checker is False
    minimum = validate_parameters(
        app_id, {**DEPTH_PARAMETERS, "num_inference_steps": 1, "ensemble_size": 1}
    )
    assert isinstance(minimum, FalModel)
    assert minimum.num_inference_steps == minimum.ensemble_size == 1


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", DEPTH_APP_IDS)
@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("resolution", "2048"),
        ("num_inference_steps", 0),
        ("num_inference_steps", 17),
        ("ensemble_size", 0),
        ("ensemble_size", 11),
        ("image_url", None),
        ("prompt", "unsupported"),
    ],
)
def test_iris_z_depth_rejects_invalid_parameters(app_id: str, field: str, value: object) -> None:
    """Iris z depth rejects invalid parameters."""
    with pytest.raises(ValidationError, match=field):
        validate_parameters(app_id, {**DEPTH_PARAMETERS, field: value})


GENERATION_CASES = CASES[len(DEPTH_APP_IDS) :]


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(("app_id", "parameters", "expected"), GENERATION_CASES)
@pytest.mark.parametrize("guidance_scale", [None, 1, 20])
def test_iris_z_generation_accepts_sampling_prompt_and_guidance_boundaries(
    app_id: str,
    parameters: dict[str, object],
    expected: dict[str, object],
    guidance_scale: float | None,
) -> None:
    """Iris z generation accepts sampling prompt and guidance boundaries."""
    config = validate_parameters(
        app_id,
        {
            **parameters,
            "prompt": "x" * 4096,
            "num_inference_steps": 1,
            "guidance_scale": guidance_scale,
            "output_format": "jpeg",
            "enable_safety_checker": False,
        },
    )
    assert isinstance(config, FalModel)
    assert config.prompt == "x" * 4096
    assert config.num_inference_steps == 1
    assert config.guidance_scale == guidance_scale
    assert config.output_format == "jpeg"
    assert config.enable_safety_checker is False


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(("app_id", "parameters", "expected"), GENERATION_CASES)
@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("prompt", "x" * 4097),
        ("num_inference_steps", 0),
        ("num_inference_steps", 51),
        ("guidance_scale", 0.99),
        ("guidance_scale", 20.01),
        ("output_format", "webp"),
        ("enable_safety_checker", None),
        ("extra", True),
    ],
)
def test_iris_z_generation_rejects_invalid_parameters(
    app_id: str,
    parameters: dict[str, object],
    expected: dict[str, object],
    field: str,
    value: object,
) -> None:
    """Iris z generation rejects invalid parameters."""
    with pytest.raises(ValidationError, match=field):
        validate_parameters(app_id, {**parameters, field: value})


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", DEPTH_TO_IMAGE_APP_IDS)
@pytest.mark.parametrize("depth_format", ["depth", "disparity", "colorized"])
@pytest.mark.parametrize("resolution", ["512", "1024"])
def test_iris_z_depth_to_image_accepts_depth_formats_and_resolutions(
    app_id: str, depth_format: str, resolution: str
) -> None:
    """Iris z depth to image accepts depth formats and resolutions."""
    config = validate_parameters(
        app_id,
        {**DEPTH_TO_IMAGE_PARAMETERS, "depth_format": depth_format, "resolution": resolution},
    )
    assert isinstance(config, FalModel)
    assert config.depth_format == depth_format
    assert config.resolution == resolution


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", DEPTH_TO_IMAGE_APP_IDS)
@pytest.mark.parametrize(
    ("field", "value"), [("depth_format", "npy"), ("resolution", "auto"), ("depth_image_url", None)]
)
def test_iris_z_depth_to_image_rejects_invalid_depth_input(
    app_id: str, field: str, value: object
) -> None:
    """Iris z depth to image rejects invalid depth input."""
    with pytest.raises(ValidationError, match=field):
        validate_parameters(app_id, {**DEPTH_TO_IMAGE_PARAMETERS, field: value})


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", TEXT_APP_IDS)
@pytest.mark.parametrize(
    "image_size",
    ["square_hd", "square", "portrait_4_3", "portrait_16_9", "landscape_4_3", "landscape_16_9"],
)
def test_iris_z_text_accepts_image_size_presets_and_empty_prompt(
    app_id: str, image_size: str
) -> None:
    """Iris z text accepts image size presets and empty prompt."""
    config = validate_parameters(app_id, {"prompt": "", "image_size": image_size})
    assert isinstance(config, FalModel)
    assert config.prompt == ""
    assert config.image_size == image_size


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", TEXT_APP_IDS)
@pytest.mark.parametrize("image_size", [None, "auto"])
def test_iris_z_text_rejects_invalid_image_size_presets(app_id: str, image_size: object) -> None:
    """Iris z text rejects invalid image size presets."""
    with pytest.raises(ValidationError, match="image_size"):
        validate_parameters(app_id, {**TEXT_PARAMETERS, "image_size": image_size})


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(("app_id", "parameters", "expected"), CASES)
def test_iris_z_schema_preserves_required_fields_and_defaults(
    app_id: str, parameters: dict[str, object], expected: dict[str, object]
) -> None:
    """Iris z schema preserves required fields and defaults."""
    config_class = config_class_for_app_id(app_id)
    assert config_class is not None
    schema = config_class.model_json_schema()
    assert set(schema["required"]) == {*parameters}
    assert set(schema["properties"]) == {*expected}
    for field, value in expected.items():
        if field not in parameters:
            assert schema["properties"][field]["default"] == value


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", TEXT_APP_IDS)
@pytest.mark.parametrize("image_size", [{}, {"width": 1024, "height": 1024}])
def test_iris_z_text_accepts_custom_dimensions_with_openapi_defaults_and_bounds(
    app_id: str, image_size: dict[str, int]
) -> None:
    """Iris z text accepts custom dimensions with openapi defaults and bounds."""
    config = validate_parameters(app_id, {**TEXT_PARAMETERS, "image_size": image_size})
    assert isinstance(config, FalModel)
    assert config.image_size.model_dump() == {"width": 512, "height": 512, **image_size}


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", TEXT_APP_IDS)
@pytest.mark.parametrize(
    "image_size",
    [
        {"width": 0},
        {"height": 0},
        {"width": 14143},
        {"height": 14143},
        {"width": None},
        {"height": 1.5},
    ],
)
def test_iris_z_text_rejects_custom_dimensions_outside_the_openapi_bounds(
    app_id: str, image_size: dict[str, object]
) -> None:
    """Iris z text rejects custom dimensions outside the openapi bounds."""
    with pytest.raises(ValidationError, match="image_size"):
        validate_parameters(app_id, {**TEXT_PARAMETERS, "image_size": image_size})
