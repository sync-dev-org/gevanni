from __future__ import annotations

import pytest
from _fal_video_support import SUPPORTED_APP_IDS, config_class_for_app_id

from gevanni.core.providers._fal_wan import (
    Wan30PrimeImageToVideoConfig,
    Wan30PrimeReferenceToVideoConfig,
    Wan30PrimeTextToVideoConfig,
)

APP_IDS = {
    "alibaba/wan-3.0-prime/text-to-video",
    "alibaba/wan-3.0-prime/image-to-video",
    "alibaba/wan-3.0-prime/reference-to-video",
}


@pytest.mark.req("SP-GEVANNI-59")
def test_wan_3_0_prime_app_ids_are_registered() -> None:
    """Wan 3 0 prime app ids are registered."""
    assert APP_IDS <= SUPPORTED_APP_IDS
    assert (
        config_class_for_app_id("alibaba/wan-3.0-prime/text-to-video")
        is Wan30PrimeTextToVideoConfig
    )
    assert (
        config_class_for_app_id("alibaba/wan-3.0-prime/image-to-video")
        is Wan30PrimeImageToVideoConfig
    )
    assert (
        config_class_for_app_id("alibaba/wan-3.0-prime/reference-to-video")
        is Wan30PrimeReferenceToVideoConfig
    )


@pytest.mark.req("SP-GEVANNI-59")
def test_wan_3_0_prime_configs_declare_seed_metadata() -> None:
    """Wan 3 0 prime configs declare seed metadata."""
    for app_id in APP_IDS:
        config_class = config_class_for_app_id(app_id)
        assert config_class is not None
        assert config_class.seed_field == "seed"
