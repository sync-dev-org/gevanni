from __future__ import annotations

import pytest
from _fal_video_support import (
    parameter_values,
    validate_parameters,
)
from pydantic import ValidationError

from gevanni.core.providers._fal_wan import Wan30PrimeImageToVideoConfig

APP_ID = "alibaba/wan-3.0-prime/image-to-video"


@pytest.mark.req("SP-GEVANNI-59")
def test_wan_3_0_prime_image_to_video_accepts_documented_defaults() -> None:
    """Wan 3 0 prime image to video accepts documented defaults."""
    config = Wan30PrimeImageToVideoConfig(start_image_url="https://example.com/start.png")
    assert config.model_dump() == parameter_values(
        {
            "app_id": APP_ID,
            "prompt": None,
            "resolution": "1080p",
            "aspect_ratio": "adaptive",
            "duration": 5,
            "audio": True,
            "enable_prompt_expansion": True,
            "enable_thinking": False,
            "seed": None,
            "enable_safety_checker": True,
            "start_image_url": "https://example.com/start.png",
            "end_image_url": None,
        }
    )


@pytest.mark.req("SP-GEVANNI-59")
def test_wan_3_0_prime_image_to_video_accepts_all_fields() -> None:
    """Wan 3 0 prime image to video accepts all fields."""
    config = Wan30PrimeImageToVideoConfig(
        prompt="The subject slowly turns toward the camera.",
        resolution="720p",
        aspect_ratio="4:3",
        duration=None,
        audio=False,
        enable_prompt_expansion=False,
        enable_thinking=True,
        seed=0,
        enable_safety_checker=False,
        start_image_url="https://example.com/start.webp",
        end_image_url="https://example.com/end.webp",
    )
    assert config.model_dump() == parameter_values(
        {
            "app_id": APP_ID,
            "prompt": "The subject slowly turns toward the camera.",
            "resolution": "720p",
            "aspect_ratio": "4:3",
            "duration": None,
            "audio": False,
            "enable_prompt_expansion": False,
            "enable_thinking": True,
            "seed": 0,
            "enable_safety_checker": False,
            "start_image_url": "https://example.com/start.webp",
            "end_image_url": "https://example.com/end.webp",
        }
    )


@pytest.mark.req("SP-GEVANNI-59")
def test_wan_3_0_prime_image_to_video_routes_through_registered_validator() -> None:
    """Wan 3 0 prime image to video routes through registered validator."""
    validated = validate_parameters(APP_ID, {"start_image_url": "https://example.com/start.png"})
    assert isinstance(validated, Wan30PrimeImageToVideoConfig)


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("resolution", ["480p", "720p", "1080p"])
def test_wan_3_0_prime_image_to_video_accepts_resolution_enum(resolution: str) -> None:
    """Wan 3 0 prime image to video accepts resolution enum."""
    config = Wan30PrimeImageToVideoConfig(
        start_image_url="https://example.com/start.png", resolution=resolution
    )
    assert config.resolution == resolution


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("aspect_ratio", ["adaptive", "16:9", "4:3", "1:1", "3:4", "9:16"])
def test_wan_3_0_prime_image_to_video_accepts_aspect_ratio_enum(aspect_ratio: str) -> None:
    """Wan 3 0 prime image to video accepts aspect ratio enum."""
    config = Wan30PrimeImageToVideoConfig(
        start_image_url="https://example.com/start.png", aspect_ratio=aspect_ratio
    )
    assert config.aspect_ratio == aspect_ratio


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("duration", [None, 2, 30])
def test_wan_3_0_prime_image_to_video_accepts_duration_boundaries(duration: int | None) -> None:
    """Wan 3 0 prime image to video accepts duration boundaries."""
    config = Wan30PrimeImageToVideoConfig(
        start_image_url="https://example.com/start.png", duration=duration
    )
    assert config.duration == duration


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("seed", [None, 0, 2147483647])
def test_wan_3_0_prime_image_to_video_accepts_seed_boundaries(seed: int | None) -> None:
    """Wan 3 0 prime image to video accepts seed boundaries."""
    config = Wan30PrimeImageToVideoConfig(
        start_image_url="https://example.com/start.png", seed=seed
    )
    assert config.seed == seed


@pytest.mark.req("SP-GEVANNI-59")
def test_wan_3_0_prime_image_to_video_accepts_empty_and_max_length_prompts() -> None:
    """Wan 3 0 prime image to video accepts empty and max length prompts."""
    empty = Wan30PrimeImageToVideoConfig(start_image_url="https://example.com/start.png", prompt="")
    maximum = Wan30PrimeImageToVideoConfig(
        start_image_url="https://example.com/start.png", prompt="x" * 20000
    )
    assert empty.prompt == ""
    assert maximum.prompt is not None
    assert len(maximum.prompt) == 20000


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("payload", "needle"),
    [
        ({"app_id": APP_ID}, "start_image_url"),
        (
            {
                "app_id": APP_ID,
                "start_image_url": "https://example.com/start.png",
                "prompt": "x" * 20001,
            },
            "prompt",
        ),
        (
            {
                "app_id": APP_ID,
                "start_image_url": "https://example.com/start.png",
                "resolution": "4k",
            },
            "resolution",
        ),
        (
            {
                "app_id": APP_ID,
                "start_image_url": "https://example.com/start.png",
                "aspect_ratio": "21:9",
            },
            "aspect_ratio",
        ),
        (
            {"app_id": APP_ID, "start_image_url": "https://example.com/start.png", "duration": 1},
            "duration",
        ),
        (
            {"app_id": APP_ID, "start_image_url": "https://example.com/start.png", "duration": 31},
            "duration",
        ),
        (
            {"app_id": APP_ID, "start_image_url": "https://example.com/start.png", "seed": -1},
            "seed",
        ),
        (
            {
                "app_id": APP_ID,
                "start_image_url": "https://example.com/start.png",
                "seed": 2147483648,
            },
            "seed",
        ),
        (
            {
                "app_id": APP_ID,
                "start_image_url": "https://example.com/start.png",
                "unexpected": True,
            },
            "unexpected",
        ),
    ],
)
def test_wan_3_0_prime_image_to_video_rejects_invalid_payloads(
    payload: dict[str, object], needle: str
) -> None:
    """Wan 3 0 prime image to video rejects invalid payloads."""
    with pytest.raises(ValidationError, match=needle):
        Wan30PrimeImageToVideoConfig.model_validate(parameter_values(payload))
