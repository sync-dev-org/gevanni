"""Parameter behavior ported from falx test_flux_3.py (00425e8)."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from gevanni.core.providers._fal_flux import (
    Flux3ExtendVideoConfig,
    Flux3FirstLastFrameToVideoConfig,
    Flux3ImageToVideoConfig,
    Flux3Keyframe,
    Flux3KeyframesToVideoConfig,
    Flux3TextToVideoConfig,
)
from gevanni.core.providers.fal import FalProvider

SUPPORTED_APP_IDS = FalProvider.models
config_class_for_app_id = FalProvider.model_for


@pytest.mark.req("SP-GEVANNI-59")
def test_flux_3_text_to_video_accepts_schema_defaults() -> None:
    """Flux 3 text to video accepts schema defaults."""
    config = Flux3TextToVideoConfig(
        prompt="A red panda walks along a mossy log in a sunlit forest."
    )
    assert config.model_dump() == {
        "prompt": "A red panda walks along a mossy log in a sunlit forest.",
        "resolution": "720p",
        "safety_tolerance": 2,
        "generate_audio": True,
        "aspect_ratio": "auto",
        "duration": "auto",
    }


@pytest.mark.req("SP-GEVANNI-59")
def test_flux_3_image_to_video_accepts_schema_defaults() -> None:
    """Flux 3 image to video accepts schema defaults."""
    config = Flux3ImageToVideoConfig(
        prompt="The camera circles the subject in one continuous shot.",
        image_url="https://example.com/start.webp",
    )
    assert config.image_url == "https://example.com/start.webp"
    assert config.resolution == "720p"
    assert config.safety_tolerance == 2
    assert config.generate_audio is True
    assert config.aspect_ratio == "auto"
    assert config.duration == "auto"


@pytest.mark.req("SP-GEVANNI-59")
def test_flux_3_extend_video_accepts_schema_defaults() -> None:
    """Flux 3 extend video accepts schema defaults."""
    config = Flux3ExtendVideoConfig(
        prompt="Continue the forward camera movement into the valley.",
        video_url="https://example.com/source.mp4",
    )
    assert config.video_url == "https://example.com/source.mp4"
    assert config.duration == "auto"
    assert config.generate_audio is True


@pytest.mark.req("SP-GEVANNI-59")
def test_flux_3_extend_video_schema_preserves_source_constraints() -> None:
    """Flux 3 extend video schema preserves source constraints."""
    description = Flux3ExtendVideoConfig.model_json_schema()["properties"]["video_url"][
        "description"
    ]
    assert "MP4" in description
    assert "50 MB" in description
    assert "15 seconds" in description


@pytest.mark.req("SP-GEVANNI-59")
def test_flux_3_extend_video_schema_preserves_route_specific_prompt_contract() -> None:
    """Flux 3 extend video schema preserves route specific prompt contract."""
    description = Flux3ExtendVideoConfig.model_json_schema()["properties"]["prompt"]["description"]
    assert (
        description
        == "The text prompt describing how the video continues from the source clip's final frames."
    )


@pytest.mark.req("SP-GEVANNI-59")
def test_flux_3_first_last_frame_to_video_accepts_schema_defaults() -> None:
    """Flux 3 first last frame to video accepts schema defaults."""
    config = Flux3FirstLastFrameToVideoConfig(
        prompt="Move smoothly from sunrise to sunset.",
        start_image_url="https://example.com/start.png",
        end_image_url="https://example.com/end.png",
    )
    assert config.duration == 5
    assert config.start_image_url == "https://example.com/start.png"
    assert config.end_image_url == "https://example.com/end.png"


@pytest.mark.req("SP-GEVANNI-59")
def test_flux_3_keyframes_to_video_accepts_schema_defaults() -> None:
    """Flux 3 keyframes to video accepts schema defaults."""
    config = Flux3KeyframesToVideoConfig(
        prompt="Interpolate one continuous camera move between the anchors.",
        keyframes=[
            {"image_url": "https://example.com/start.png", "frame_index": 0},
            {"image_url": "https://example.com/end.png", "frame_index": 120},
        ],
    )
    assert config.duration == 5
    assert config.keyframes == [
        Flux3Keyframe(image_url="https://example.com/start.png", frame_index=0),
        Flux3Keyframe(image_url="https://example.com/end.png", frame_index=120),
    ]


@pytest.mark.req("SP-GEVANNI-59")
def test_flux_3_keyframes_schema_exposes_openapi_bounds() -> None:
    """Flux 3 keyframes schema exposes openapi bounds."""
    schema = Flux3KeyframesToVideoConfig.model_json_schema()
    assert schema["properties"]["keyframes"]["minItems"] == 1
    assert schema["properties"]["keyframes"]["maxItems"] == 10
    assert schema["$defs"]["Flux3Keyframe"]["properties"]["frame_index"]["minimum"] == 0


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("route", "inputs"),
    [
        ("text-to-video", {}),
        ("image-to-video", {"image_url": "https://example.com/start.png"}),
        ("extend-video", {"video_url": "https://example.com/source.mp4"}),
        (
            "first-last-frame-to-video",
            {
                "start_image_url": "https://example.com/start.png",
                "end_image_url": "https://example.com/end.png",
            },
        ),
        (
            "keyframes-to-video",
            {"keyframes": [{"image_url": "https://example.com/start.png", "frame_index": 0}]},
        ),
    ],
)
@pytest.mark.parametrize("resolution", ["720p", "1080p", "1440p", "2160p"])
def test_flux_3_accepts_resolution_enum(
    route: str, inputs: dict[str, object], resolution: str
) -> None:
    """Flux 3 accepts resolution enum."""
    app_id = "blackforestlabs/flux-3/" + route
    config = config_class_for_app_id(app_id).model_validate(
        {"prompt": "A cinematic landscape.", "resolution": resolution, **inputs}
    )
    assert config.resolution == resolution


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    "aspect_ratio", ["auto", "21:9", "2:1", "16:9", "4:3", "1:1", "3:4", "9:16"]
)
def test_flux_3_accepts_aspect_ratio_enum(aspect_ratio: str) -> None:
    """Flux 3 accepts aspect ratio enum."""
    config = Flux3TextToVideoConfig.model_validate(
        {"prompt": "A cinematic landscape.", "aspect_ratio": aspect_ratio}
    )
    assert config.aspect_ratio == aspect_ratio


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("duration", ["auto", *range(5, 21)])
def test_flux_3_flexible_routes_accept_duration_enum(duration: str | int) -> None:
    """Flux 3 flexible routes accept duration enum."""
    config = Flux3TextToVideoConfig.model_validate(
        {"prompt": "A cinematic landscape.", "duration": duration}
    )
    assert config.duration == duration


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("duration", range(5, 21))
def test_flux_3_fixed_duration_routes_accept_duration_enum(duration: int) -> None:
    """Flux 3 fixed duration routes accept duration enum."""
    config = Flux3FirstLastFrameToVideoConfig.model_validate(
        {
            "prompt": "A cinematic transition.",
            "start_image_url": "https://example.com/start.png",
            "end_image_url": "https://example.com/end.png",
            "duration": duration,
        }
    )
    assert config.duration == duration


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("safety_tolerance", range(5))
def test_flux_3_accepts_safety_tolerance_bounds(safety_tolerance: int) -> None:
    """Flux 3 accepts safety tolerance bounds."""
    config = Flux3TextToVideoConfig(
        prompt="A cinematic landscape.", safety_tolerance=safety_tolerance
    )
    assert config.safety_tolerance == safety_tolerance


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("config_class", "payload", "needle"),
    [
        (Flux3TextToVideoConfig, {}, "prompt"),
        (Flux3ImageToVideoConfig, {"prompt": "Animate the image."}, "image_url"),
        (Flux3ExtendVideoConfig, {"prompt": "Continue the video."}, "video_url"),
        (
            Flux3FirstLastFrameToVideoConfig,
            {
                "prompt": "Transition between frames.",
                "end_image_url": "https://example.com/end.png",
            },
            "start_image_url",
        ),
        (
            Flux3FirstLastFrameToVideoConfig,
            {
                "prompt": "Transition between frames.",
                "start_image_url": "https://example.com/start.png",
            },
            "end_image_url",
        ),
        (Flux3KeyframesToVideoConfig, {"prompt": "Interpolate the anchors."}, "keyframes"),
    ],
)
def test_flux_3_routes_require_route_specific_inputs(
    config_class: type[Any], payload: dict[str, object], needle: str
) -> None:
    """Flux 3 routes require route specific inputs."""
    with pytest.raises(ValidationError, match=needle):
        config_class.model_validate(payload)


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("payload", "needle"),
    [
        ({"resolution": "4k"}, "resolution"),
        ({"aspect_ratio": "3:2"}, "aspect_ratio"),
        ({"duration": 4}, "duration"),
        ({"duration": 21}, "duration"),
        ({"safety_tolerance": -1}, "safety_tolerance"),
        ({"safety_tolerance": 5}, "safety_tolerance"),
        ({"unexpected": True}, "unexpected"),
    ],
)
def test_flux_3_text_to_video_rejects_invalid_payloads(
    payload: dict[str, object], needle: str
) -> None:
    """Flux 3 text to video rejects invalid payloads."""
    with pytest.raises(ValidationError, match=needle):
        Flux3TextToVideoConfig.model_validate({"prompt": "A cinematic landscape.", **payload})


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("keyframes", "duration", "needle"),
    [
        ([], 5, "keyframes"),
        (
            [
                {"image_url": f"https://example.com/{index}.png", "frame_index": index}
                for index in range(11)
            ],
            5,
            "keyframes",
        ),
        (
            [
                {"image_url": "https://example.com/a.png", "frame_index": 12},
                {"image_url": "https://example.com/b.png", "frame_index": 12},
            ],
            5,
            "each value may appear only once",
        ),
        (
            [{"image_url": "https://example.com/a.png", "frame_index": 121}],
            5,
            "the last frame of a duration",
        ),
        ([{"image_url": "https://example.com/a.png", "frame_index": -1}], 5, "frame_index"),
    ],
)
def test_flux_3_keyframes_reject_invalid_positions(
    keyframes: list[dict[str, object]], duration: int, needle: str
) -> None:
    """Flux 3 keyframes reject invalid positions."""
    with pytest.raises(ValidationError, match=needle):
        Flux3KeyframesToVideoConfig.model_validate(
            {"prompt": "Interpolate the anchors.", "duration": duration, "keyframes": keyframes}
        )


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("app_id", "config_class"),
    [
        ("blackforestlabs/flux-3/text-to-video", Flux3TextToVideoConfig),
        ("blackforestlabs/flux-3/image-to-video", Flux3ImageToVideoConfig),
        ("blackforestlabs/flux-3/extend-video", Flux3ExtendVideoConfig),
        ("blackforestlabs/flux-3/first-last-frame-to-video", Flux3FirstLastFrameToVideoConfig),
        ("blackforestlabs/flux-3/keyframes-to-video", Flux3KeyframesToVideoConfig),
    ],
)
def test_flux_3_routes_are_registered(app_id: str, config_class: type[Any]) -> None:
    """Flux 3 routes are registered."""
    assert app_id in SUPPORTED_APP_IDS
    assert config_class_for_app_id(app_id) is config_class
