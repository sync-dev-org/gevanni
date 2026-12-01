from __future__ import annotations

import pytest
from _fal_video_support import (
    SUPPORTED_APP_IDS,
    parameter_values,
    validate_parameters,
    validate_payload,
)
from pydantic import ValidationError

from gevanni.core.providers._fal_minimax import (
    H3MaxCameraKeyframe,
    MinimaxH3MaxCameraControlsConfig,
)

APP_ID = "minimax/h3-max/camera-controls"
DEFAULT_PROMPT = (
    "The same elements in the reference are rigid. Preserve every element exactly. "
    "The entire scene is frozen. Only the camera moves. no scene motion only camera motion"
)


def _keyframe(time: float = 0.0) -> dict[str, float]:
    return {"time": time, "azimuth": 0.0, "elevation": 0.0, "distance": 1.0}


@pytest.mark.req("SP-GEVANNI-59")
def test_minimax_h3_max_camera_controls_accepts_schema_defaults() -> None:
    """Minimax h3 max camera controls accepts schema defaults."""
    config = MinimaxH3MaxCameraControlsConfig(
        image_url="https://example.com/first.png", prompt_expansion_mode="balanced"
    )
    assert config.model_dump() == parameter_values(
        {
            "camera_poses": None,
            "camera_poses_scale": 1,
            "free_camera_preset": None,
            "app_id": APP_ID,
            "prompt": DEFAULT_PROMPT,
            "duration": 5,
            "resolution": "480P",
            "seed": None,
            "enable_safety_checker": True,
            "sync_mode": False,
            "prompt_expansion_mode": "balanced",
            "image_url": "https://example.com/first.png",
            "camera_trajectory": None,
        }
    )


@pytest.mark.req("SP-GEVANNI-59")
def test_minimax_h3_max_camera_controls_accepts_all_fields() -> None:
    """Minimax h3 max camera controls accepts all fields."""
    config = MinimaxH3MaxCameraControlsConfig(
        prompt="Orbit around the subject.",
        duration=15,
        resolution="1080P",
        seed=42,
        enable_safety_checker=False,
        sync_mode=True,
        prompt_expansion_mode="quality",
        image_url="https://example.com/first.png",
        camera_trajectory=[
            {"time": 0, "azimuth": -360, "elevation": -90, "distance": 0.1},
            {"time": 1, "azimuth": 720, "elevation": 90, "distance": 2},
        ],
    )
    assert config.model_dump() == parameter_values(
        {
            "camera_poses": None,
            "camera_poses_scale": 1,
            "free_camera_preset": None,
            "app_id": APP_ID,
            "prompt": "Orbit around the subject.",
            "duration": 15,
            "resolution": "1080P",
            "seed": 42,
            "enable_safety_checker": False,
            "sync_mode": True,
            "prompt_expansion_mode": "quality",
            "image_url": "https://example.com/first.png",
            "camera_trajectory": [
                {"time": 0.0, "azimuth": -360.0, "elevation": -90.0, "distance": 0.1},
                {"time": 1.0, "azimuth": 720.0, "elevation": 90.0, "distance": 2.0},
            ],
        }
    )
    assert isinstance(config.camera_trajectory[0], H3MaxCameraKeyframe)


@pytest.mark.req("SP-GEVANNI-59")
def test_minimax_h3_max_camera_controls_preserves_required_default_in_json_schema() -> None:
    """Minimax h3 max camera controls preserves required default in json schema."""
    schema = MinimaxH3MaxCameraControlsConfig.model_json_schema()
    assert set(schema.get("required", [])) == {"image_url", "prompt_expansion_mode"}
    assert schema["properties"]["prompt_expansion_mode"]["default"] == "balanced"
    assert schema["properties"]["prompt"]["default"] == DEFAULT_PROMPT


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("resolution", ["480P", "768P", "1080P"])
def test_minimax_h3_max_camera_controls_accepts_resolution_enum(resolution: str) -> None:
    """Minimax h3 max camera controls accepts resolution enum."""
    config = MinimaxH3MaxCameraControlsConfig(
        image_url="https://example.com/first.png",
        prompt_expansion_mode="balanced",
        resolution=resolution,
    )
    assert config.resolution == resolution


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("duration", [0.92, 1.5, 15])
def test_minimax_h3_max_camera_controls_accepts_duration_boundaries(duration: float) -> None:
    """Minimax h3 max camera controls accepts duration boundaries."""
    config = MinimaxH3MaxCameraControlsConfig(
        image_url="https://example.com/first.png",
        prompt_expansion_mode="balanced",
        duration=duration,
    )
    assert config.duration == duration


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("keyframe_count", [2, 12])
def test_minimax_h3_max_camera_controls_accepts_trajectory_boundaries(keyframe_count: int) -> None:
    """Minimax h3 max camera controls accepts trajectory boundaries."""
    trajectory = [_keyframe(index / (keyframe_count - 1)) for index in range(keyframe_count)]
    config = MinimaxH3MaxCameraControlsConfig(
        image_url="https://example.com/first.png",
        prompt_expansion_mode="balanced",
        camera_trajectory=trajectory,
    )
    assert len(config.camera_trajectory) == keyframe_count


@pytest.mark.req("SP-GEVANNI-59")
def test_minimax_h3_max_camera_controls_does_not_invent_prompt_expansion_enum() -> None:
    """Minimax h3 max camera controls does not invent prompt expansion enum."""
    config = MinimaxH3MaxCameraControlsConfig(
        image_url="https://example.com/first.png", prompt_expansion_mode="provider-defined-mode"
    )
    assert config.prompt_expansion_mode == "provider-defined-mode"


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("parameters", "needle"),
    [
        ({"prompt_expansion_mode": "balanced"}, "image_url"),
        ({"image_url": ""}, "image_url"),
        ({"image_url": "https://example.com/first.png"}, "prompt_expansion_mode"),
        (
            {
                "image_url": "https://example.com/first.png",
                "prompt_expansion_mode": "balanced",
                "prompt": "x" * 50001,
            },
            "prompt",
        ),
        (
            {
                "image_url": "https://example.com/first.png",
                "prompt_expansion_mode": "balanced",
                "resolution": "4K",
            },
            "resolution",
        ),
        (
            {
                "image_url": "https://example.com/first.png",
                "prompt_expansion_mode": "balanced",
                "duration": 0.91,
            },
            "duration",
        ),
        (
            {
                "image_url": "https://example.com/first.png",
                "prompt_expansion_mode": "balanced",
                "duration": 16,
            },
            "duration",
        ),
        (
            {
                "image_url": "https://example.com/first.png",
                "prompt_expansion_mode": "balanced",
                "camera_trajectory": [_keyframe()],
            },
            "camera_trajectory",
        ),
        (
            {
                "image_url": "https://example.com/first.png",
                "prompt_expansion_mode": "balanced",
                "camera_trajectory": [_keyframe() for _ in range(13)],
            },
            "camera_trajectory",
        ),
        (
            {
                "image_url": "https://example.com/first.png",
                "prompt_expansion_mode": "balanced",
                "unexpected": True,
            },
            "unexpected",
        ),
    ],
)
def test_minimax_h3_max_camera_controls_rejects_invalid_payloads(
    parameters: dict[str, object], needle: str
) -> None:
    """Minimax h3 max camera controls rejects invalid payloads."""
    with pytest.raises(ValidationError, match=needle):
        MinimaxH3MaxCameraControlsConfig.model_validate(
            parameter_values({"app_id": APP_ID, **parameters})
        )


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("keyframe", "needle"),
    [
        ({"time": -0.1, "azimuth": 0, "elevation": 0, "distance": 1}, "time"),
        ({"time": 1.1, "azimuth": 0, "elevation": 0, "distance": 1}, "time"),
        ({"time": 0, "azimuth": 0, "elevation": -91, "distance": 1}, "elevation"),
        ({"time": 0, "azimuth": 0, "elevation": 91, "distance": 1}, "elevation"),
        ({"time": 0, "azimuth": 0, "elevation": 0, "distance": 0}, "distance"),
        (
            {"time": 0, "azimuth": 0, "elevation": 0, "distance": 1, "unexpected": True},
            "unexpected",
        ),
    ],
)
def test_h3_max_camera_keyframe_rejects_invalid_payloads(
    keyframe: dict[str, object], needle: str
) -> None:
    """H3 max camera keyframe rejects invalid payloads."""
    with pytest.raises(ValidationError, match=needle):
        H3MaxCameraKeyframe.model_validate(parameter_values(keyframe))


@pytest.mark.req("SP-GEVANNI-59")
def test_minimax_h3_max_camera_controls_routes_through_registry() -> None:
    """Minimax h3 max camera controls routes through registry."""
    payload = {
        "app_id": APP_ID,
        "image_url": "https://example.com/first.png",
        "prompt_expansion_mode": "balanced",
    }
    parsed = validate_payload(payload)
    validated = validate_parameters(
        APP_ID, {key: value for (key, value) in payload.items() if key != "app_id"}
    )
    assert APP_ID in SUPPORTED_APP_IDS
    assert isinstance(parsed, MinimaxH3MaxCameraControlsConfig)
    assert isinstance(validated, MinimaxH3MaxCameraControlsConfig)
    assert MinimaxH3MaxCameraControlsConfig.seed_field == "seed"
