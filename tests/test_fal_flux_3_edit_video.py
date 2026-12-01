"""Parameter behavior ported from falx test_flux_3_edit_video.py (00425e8)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from gevanni.core.providers._fal_flux import Flux3EditVideoConfig
from gevanni.core.providers.fal import FalProvider

SUPPORTED_APP_IDS = FalProvider.models
config_class_for_app_id = FalProvider.model_for


APP_ID = "blackforestlabs/flux-3/edit-video"


@pytest.mark.req("SP-GEVANNI-59")
def test_flux_3_edit_video_accepts_schema_defaults() -> None:
    """Flux 3 edit video accepts schema defaults."""
    config = Flux3EditVideoConfig(
        prompt="Make it snow heavily.", video_url="https://example.com/source.mp4"
    )
    assert config.model_dump() == {
        "prompt": "Make it snow heavily.",
        "video_url": "https://example.com/source.mp4",
        "safety_tolerance": 2,
    }


@pytest.mark.req("SP-GEVANNI-59")
def test_flux_3_edit_video_accepts_all_fields() -> None:
    """Flux 3 edit video accepts all fields."""
    config = Flux3EditVideoConfig(
        prompt="Give the scene a cold winter palette.",
        video_url="https://example.com/source.mp4",
        safety_tolerance=4,
    )
    assert config.safety_tolerance == 4


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("safety_tolerance", [0, 4])
def test_flux_3_edit_video_accepts_safety_tolerance_boundaries(safety_tolerance: int) -> None:
    """Flux 3 edit video accepts safety tolerance boundaries."""
    config = Flux3EditVideoConfig(
        prompt="Re-render the clip.",
        video_url="https://example.com/source.mp4",
        safety_tolerance=safety_tolerance,
    )
    assert config.safety_tolerance == safety_tolerance


@pytest.mark.req("SP-GEVANNI-59")
def test_flux_3_edit_video_schema_preserves_route_specific_constraints() -> None:
    """Flux 3 edit video schema preserves route specific constraints."""
    schema = Flux3EditVideoConfig.model_json_schema()
    assert schema["properties"]["prompt"]["maxLength"] == 4096
    assert (
        schema["properties"]["video_url"]["description"]
        == "URL of the input video. MP4, under 50 MB and under 15 seconds."
    )


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("parameters", "needle"),
    [
        ({"video_url": "https://example.com/source.mp4"}, "prompt"),
        ({"prompt": "Re-render the clip."}, "video_url"),
        ({"prompt": "x" * 4097, "video_url": "https://example.com/source.mp4"}, "prompt"),
        (
            {
                "prompt": "Re-render the clip.",
                "video_url": "https://example.com/source.mp4",
                "safety_tolerance": -1,
            },
            "safety_tolerance",
        ),
        (
            {
                "prompt": "Re-render the clip.",
                "video_url": "https://example.com/source.mp4",
                "safety_tolerance": 5,
            },
            "safety_tolerance",
        ),
        (
            {
                "prompt": "Re-render the clip.",
                "video_url": "https://example.com/source.mp4",
                "unexpected": True,
            },
            "unexpected",
        ),
    ],
)
def test_flux_3_edit_video_rejects_invalid_payloads(
    parameters: dict[str, object], needle: str
) -> None:
    """Flux 3 edit video rejects invalid payloads."""
    with pytest.raises(ValidationError, match=needle):
        Flux3EditVideoConfig.model_validate({**parameters})


@pytest.mark.req("SP-GEVANNI-59")
def test_flux_3_edit_video_is_registered() -> None:
    """Flux 3 edit video is registered."""
    assert APP_ID in SUPPORTED_APP_IDS
    assert config_class_for_app_id(APP_ID) is Flux3EditVideoConfig
    assert Flux3EditVideoConfig.seed_field is None
