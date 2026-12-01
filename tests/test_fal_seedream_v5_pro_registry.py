"""Parameter validation cases adapted from falx test_seedream_v5_pro_registry.py (00425e8)."""

from __future__ import annotations

import pytest

from gevanni.core.providers._fal_seedream import (
    SeedreamV5ProEditConfig,
    SeedreamV5ProLayerizeConfig,
    SeedreamV5ProTextToImageConfig,
)
from gevanni.core.providers.fal import FalProvider

APP_IDS = {
    "bytedance/seedream/v5/pro/edit",
    "bytedance/seedream/v5/pro/layerize",
    "bytedance/seedream/v5/pro/text-to-image",
}


@pytest.mark.req("SP-GEVANNI-59")
def test_seedream_v5_pro_app_ids_are_registered() -> None:
    """Seedream v5 pro app ids are registered."""
    assert FalProvider.models.keys() >= APP_IDS
    assert FalProvider.model_for("bytedance/seedream/v5/pro/edit") is SeedreamV5ProEditConfig
    assert (
        FalProvider.model_for("bytedance/seedream/v5/pro/layerize") is SeedreamV5ProLayerizeConfig
    )
    assert (
        FalProvider.model_for("bytedance/seedream/v5/pro/text-to-image")
        is SeedreamV5ProTextToImageConfig
    )


@pytest.mark.req("SP-GEVANNI-59")
def test_seedream_v5_pro_configs_declare_no_seed_metadata() -> None:
    """Seedream v5 pro configs declare no seed metadata."""
    for app_id in APP_IDS:
        config_class = FalProvider.model_for(app_id)
        assert config_class is not None
        assert config_class.seed_field is None
