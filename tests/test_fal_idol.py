"""Parameter behavior ported from falx test_moge_idol.py (00425e8)."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from gevanni.core.providers.fal import FalProvider
from gevanni.server import Job

SUPPORTED_APP_IDS = FalProvider.models
config_class_for_app_id = FalProvider.model_for


def validate_parameters(app_id, parameters):
    return FalProvider.validate(Job(app_id=app_id, parameters=parameters))


IDOL_IDS = ("speridlabs/idol", "speridlabs/idol/max", "speridlabs/idol/max/turbo")
MAX_IDS = IDOL_IDS[1:]
IMAGE_URL = "https://example.com/object.png"
IDOL_DEFAULTS = {
    "image_url": IMAGE_URL,
    "image_type": "synthetic",
    "num_gaussians": 262144,
    "num_inference_steps": 50,
    "guidance_scale": 3,
    "seed": None,
    "enable_safety_checker": True,
}


def validated(app_id: str, **parameters: Any) -> Any:
    parameters = {"image_url": IMAGE_URL, **parameters}
    config = validate_parameters(app_id, parameters)
    assert config is not None, f"{app_id} must be registered"
    return config


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", IDOL_IDS)
def test_idol_endpoints_preserve_defaults_and_registered_parameter_types(app_id: str) -> None:
    """Idol endpoints preserve defaults and registered parameter types."""
    config = validated(app_id)
    defaults = dict(IDOL_DEFAULTS)
    if app_id in MAX_IDS:
        defaults.update(
            enable_pbr=False, rig=False, animations=[], mesh_resolution=1024, enable_usdz=False
        )
    else:
        # Only speridlabs/idol publishes this switch in fal's OpenAPI (taken 2026-12-10).
        defaults["enable_splat_glb"] = False
    assert app_id in SUPPORTED_APP_IDS
    assert config.model_dump() == defaults
    assert type(config) is config_class_for_app_id(app_id)
    assert config.seed_field == "seed"
    routed = validate_parameters(app_id, config.model_dump())
    assert type(routed) is type(config)


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", IDOL_IDS)
def test_idol_requires_an_image(app_id: str) -> None:
    """Idol requires an image."""
    with pytest.raises(ValidationError, match="image_url"):
        validate_parameters(app_id, {})


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", IDOL_IDS)
@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("image_type", "synthetic"),
        ("image_type", "real"),
        ("num_gaussians", 32768),
        ("num_gaussians", 32769),
        ("num_gaussians", 1048576),
        ("num_inference_steps", 1),
        ("num_inference_steps", 50),
        ("guidance_scale", 0),
        ("guidance_scale", 10),
        ("seed", None),
        ("seed", -1),
        ("seed", 42),
        ("enable_safety_checker", False),
    ],
)
def test_idol_accepts_sampling_options_and_boundaries(app_id: str, field: str, value: Any) -> None:
    """Idol accepts sampling options and boundaries."""
    assert getattr(validated(app_id, **{field: value}), field) == value


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", IDOL_IDS)
@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("image_url", None),
        ("image_type", "photo"),
        ("num_gaussians", 32767),
        ("num_gaussians", 1048577),
        ("num_inference_steps", 0),
        ("num_inference_steps", 51),
        ("guidance_scale", -0.01),
        ("guidance_scale", 10.01),
        ("seed", 0.5),
        ("enable_safety_checker", None),
        ("unexpected", True),
    ],
)
def test_idol_rejects_invalid_sampling_options(app_id: str, field: str, value: Any) -> None:
    """Idol rejects invalid sampling options."""
    with pytest.raises(ValidationError, match=field):
        validated(app_id, **{field: value})


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", MAX_IDS)
@pytest.mark.parametrize("resolution", [128, 256, 512, 768, 1024, 1536])
def test_idol_max_accepts_mesh_resolutions(app_id: str, resolution: int) -> None:
    """Idol max accepts mesh resolutions."""
    config = validated(app_id, mesh_resolution=resolution, enable_pbr=True, enable_usdz=True)
    assert config.mesh_resolution == resolution
    assert config.enable_pbr is True
    assert config.enable_usdz is True


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", MAX_IDS)
def test_idol_max_requires_rigging_for_animations(app_id: str) -> None:
    """Idol max requires rigging for animations."""
    with pytest.raises(ValidationError, match="animations.*rig"):
        validated(app_id, animations=["walk"])
    with pytest.raises(ValidationError, match="animations.*rig"):
        validated(app_id, rig=False, animations=["idle"])
    config = validated(app_id, rig=True, animations=["walk", "run", "jump", "idle"])
    assert config.rig is True
    assert config.animations == ["walk", "run", "jump", "idle"]
    assert validated(app_id, rig=False, animations=[]).animations == []


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", MAX_IDS)
@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("mesh_resolution", 2048),
        ("mesh_resolution", "1024"),
        ("animations", ["fly"]),
        ("animations", None),
        ("rig", None),
        ("enable_pbr", None),
        ("enable_usdz", None),
    ],
)
def test_idol_max_rejects_invalid_mesh_options(app_id: str, field: str, value: Any) -> None:
    """Idol max rejects invalid mesh options."""
    with pytest.raises(ValidationError, match=field):
        validated(app_id, **{"rig": True, field: value})


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    "field", ["enable_pbr", "rig", "animations", "mesh_resolution", "enable_usdz"]
)
def test_idol_base_does_not_accept_mesh_only_options(field: str) -> None:
    """Idol base does not accept mesh only options."""
    with pytest.raises(ValidationError, match=field):
        validated(IDOL_IDS[0], **{field: None})


@pytest.mark.req("SP-GEVANNI-59")
def test_idol_max_animation_lists_are_independent() -> None:
    """Idol max animation lists are independent."""
    first = validated(MAX_IDS[0], rig=True)
    second = validated(MAX_IDS[1], rig=True)
    first.animations.append("idle")
    assert second.animations == []
