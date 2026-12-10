"""fal's author-selected primary controls are included in the stored model schemas."""

import json
from pathlib import Path

import pytest

from gevanni.core import default_registry

MODELS = next(provider for provider in default_registry().all() if provider.name == "fal").models


def important_fields(model_id):
    properties = MODELS[model_id].model_json_schema()["properties"]
    return {
        name for name, field in properties.items() if field.get("ui", {}).get("important") is True
    }


@pytest.mark.req("SP-GEVANNI-161")
@pytest.mark.parametrize(
    ("model_id", "expected"),
    [
        ("fal-ai/gemini-tts", {"voice"}),
        (
            "minimax/h3-max/reference-to-video",
            {
                "reference_image_urls",
                "reference_video_urls",
                "reference_audio_urls",
                "image_url",
                "middle_image_url",
                "middle_frame_time",
                "end_image_url",
                "duration",
                "resolution",
                "prompt_expansion_mode",
                "aspect_ratio",
            },
        ),
    ],
)
def test_primary_controls_match_the_recorded_fal_playground(model_id, expected):
    """Gemini's voice and MiniMax's reference controls match fal's author metadata."""
    assert important_fields(model_id) == expected


@pytest.mark.req("SP-GEVANNI-161")
def test_each_fal_model_has_required_or_author_selected_primary_controls():
    """Models without required controls have explicit primary controls in their definitions."""
    missing = [
        model_id
        for model_id, model in MODELS.items()
        if not model.model_json_schema().get("required") and not important_fields(model_id)
    ]
    assert missing == []


@pytest.mark.req("SP-GEVANNI-161")
def test_all_fal_field_flags_match_the_collected_values_and_author_selections():
    """All stored flags match the offline collection, including models sharing base fields."""
    recorded = json.loads((Path(__file__).parent / "fixtures/fal_ui_important.json").read_text())
    assert recorded["models"].keys() == MODELS.keys()
    differences = {}
    for model_id, fields in recorded["models"].items():
        expected = set(fields) | set(recorded["author_selected"].get(model_id, []))
        actual = important_fields(model_id)
        if expected != actual:
            differences[model_id] = {"expected": sorted(expected), "actual": sorted(actual)}
    assert differences == {}
