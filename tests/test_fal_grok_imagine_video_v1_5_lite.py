"""Parameter contracts adapted from falx 00425e8: test_grok_imagine_video_v1_5_lite.py."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from gevanni.core.providers._fal_grok import (
    GrokImagineVideoV15ImageToVideoConfig,
    GrokImagineVideoV15LiteImageToVideoConfig,
    GrokImagineVideoV15LiteTextToVideoConfig,
)

ROUTES = [
    (GrokImagineVideoV15LiteTextToVideoConfig, "text-to-video", {}),
    (
        GrokImagineVideoV15LiteImageToVideoConfig,
        "image-to-video",
        {"image_url": "https://example.com/a.png"},
    ),
]


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(("config_class", "route", "inputs"), ROUTES)
def test_grok_lite_defaults(config_class: type[Any], route: str, inputs: dict[str, Any]) -> None:
    """Grok lite defaults."""
    config = config_class.model_validate({"prompt": "A forest.", **inputs})
    assert config.model_dump() == {
        "prompt": "A forest.",
        "duration": 6,
        "resolution": "720p",
        "generate_audio": None,
        "enable_safety_checker": True,
        **(
            {"aspect_ratio": "16:9"}
            if route == "text-to-video"
            else {"end_image_url": None, "keyframes": None}
        ),
        **inputs,
    }


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(("config_class", "route", "inputs"), ROUTES)
@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("duration", 1),
        ("duration", 15),
        ("prompt", ""),
        ("prompt", "x" * 4096),
        *[("resolution", value) for value in ["480p", "720p", "1080p"]],
        ("generate_audio", True),
        ("generate_audio", False),
        ("generate_audio", None),
        ("enable_safety_checker", False),
    ],
)
def test_grok_lite_accepts_options(
    config_class: type[Any], route: str, inputs: dict[str, Any], field: str, value: Any
) -> None:
    """Grok lite accepts options."""
    config = config_class.model_validate({"prompt": "A forest.", **inputs, field: value})
    assert getattr(config, field) == value


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(("config_class", "route", "inputs"), ROUTES)
@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("duration", 0),
        ("duration", 16),
        ("prompt", "x" * 4097),
        ("resolution", "4k"),
        ("seed", 1),
        ("unexpected", True),
    ],
)
def test_grok_lite_rejects_invalid_options(
    config_class: type[Any], route: str, inputs: dict[str, Any], field: str, value: Any
) -> None:
    """Grok lite rejects invalid options."""
    with pytest.raises(ValidationError, match=field):
        config_class.model_validate({"prompt": "A forest.", **inputs, field: value})


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(("config_class", "route", "inputs"), ROUTES)
def test_grok_lite_requires_prompt_and_route_inputs(
    config_class: type[Any], route: str, inputs: dict[str, Any]
) -> None:
    """Grok lite requires prompt and route inputs."""
    payload = {"prompt": "A forest.", **inputs}
    for field in ["prompt", *inputs]:
        with pytest.raises(ValidationError, match=field):
            config_class.model_validate(
                {key: value for (key, value) in payload.items() if key != field}
            )


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    "aspect_ratio", ["16:9", "4:3", "3:2", "1:1", "2:3", "3:4", "9:16", "21:9", "5:2"]
)
def test_grok_lite_text_to_video_accepts_aspect_ratios(aspect_ratio: str) -> None:
    """Grok lite text to video accepts aspect ratios."""
    config = GrokImagineVideoV15LiteTextToVideoConfig(prompt="A forest.", aspect_ratio=aspect_ratio)
    assert config.aspect_ratio == aspect_ratio


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(("config_class", "route", "inputs"), ROUTES)
def test_grok_lite_rejects_aspect_ratio_outside_route_schema(
    config_class: type[Any], route: str, inputs: dict[str, Any]
) -> None:
    """Grok lite rejects aspect ratio outside route schema."""
    with pytest.raises(ValidationError, match="aspect_ratio"):
        config_class.model_validate({"prompt": "A forest.", **inputs, "aspect_ratio": "auto"})


@pytest.mark.req("SP-GEVANNI-59")
def test_grok_lite_image_to_video_refuses_anchors_that_only_grok_15_takes() -> None:
    """Lite refuses end_image_url and keyframes, and 1.5 takes them.

    fal's 422 on 2026-12-10 refused each on Lite: end_image_url alone (probe 3) and keyframes
    alone, "`keyframes` is only supported by Grok Imagine Video 1.5." (probe 27).
    """
    frames = [{"image_url": "https://example.com/a.png", "timestamp": i + 0.5} for i in range(4)]
    anchors = {"end_image_url": "https://example.com/end.png", "keyframes": frames}
    inputs = {"prompt": "Move between anchors.", "image_url": "https://example.com/start.png"}
    with pytest.raises(ValidationError, match="Grok Imagine Video 1.5 Lite"):
        GrokImagineVideoV15LiteImageToVideoConfig(**inputs, **anchors)
    config = GrokImagineVideoV15ImageToVideoConfig(**inputs, **anchors)
    assert config.end_image_url == "https://example.com/end.png"
    assert config.model_dump()["keyframes"] == frames


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    "frames",
    [
        [{"image_url": "https://example.com/a.png", "timestamp": 0}],
        [{"image_url": "https://example.com/a.png", "timestamp": -0.1}],
        [{"image_url": "https://example.com/a.png", "timestamp": 6}],
        [{"image_url": "https://example.com/a.png", "timestamp": 6.1}],
        [{"image_url": "https://example.com/a.png", "timestamp": 1}] * 5,
        [{"image_url": "https://example.com/a.png"}],
        [{"timestamp": 1}],
        [{"image_url": "https://example.com/a.png", "timestamp": 1, "extra": 1}],
    ],
)
def test_grok_15_image_to_video_rejects_invalid_anchors(frames: list[dict[str, Any]]) -> None:
    """Grok 1.5 image to video rejects invalid anchors (Lite takes none, 2026-12-10)."""
    with pytest.raises(ValidationError):
        GrokImagineVideoV15ImageToVideoConfig(
            prompt="Move between anchors.",
            image_url="https://example.com/start.png",
            keyframes=frames,
        )


@pytest.mark.req("SP-GEVANNI-59")
def test_grok_15_keyframe_timestamp_uses_requested_duration() -> None:
    """Grok 1.5 keyframe timestamp uses requested duration (Lite takes none, 2026-12-10)."""
    with pytest.raises(ValidationError, match="duration"):
        GrokImagineVideoV15ImageToVideoConfig(
            prompt="Move between anchors.",
            image_url="https://example.com/start.png",
            duration=1,
            keyframes=[{"image_url": "https://example.com/a.png", "timestamp": 1}],
        )
