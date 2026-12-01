"""Parameter validation cases adapted from falx test_seedance25_flash.py (00425e8)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from gevanni.core.providers._fal_models import FalModel as BaseFalConfig
from gevanni.core.providers.fal import FalProvider
from gevanni.server import Job


def validate_parameters(app_id, parameters):
    return FalProvider.validate(Job(app_id=app_id, parameters=parameters))


TEXT_APP_ID = "bytedance/seedance-2.5/flash/text-to-video"
IMAGE_APP_ID = "bytedance/seedance-2.5/flash/image-to-video"
REFERENCE_APP_ID = "bytedance/seedance-2.5/flash/reference-to-video"
APP_IDS = [TEXT_APP_ID, IMAGE_APP_ID, REFERENCE_APP_ID]
MINIMAL_PARAMETERS = {
    TEXT_APP_ID: {"prompt": "A continuous tracking shot through a lantern-lit market."},
    IMAGE_APP_ID: {"image_url": "https://example.com/start.png"},
    REFERENCE_APP_ID: {},
}
COMMON_DEFAULTS = {
    "resolution": "720p",
    "duration": "auto",
    "aspect_ratio": "auto",
    "generate_audio": True,
    "bitrate_mode": "standard",
    "codec": "auto",
    "output_format": "mp4",
    "return_last_frame": False,
    "end_user_id": None,
}


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", APP_IDS)
def test_flash_endpoints_validate_minimal_inputs_with_documented_defaults(app_id: str) -> None:
    """Flash endpoints validate minimal inputs with documented defaults."""
    config = validate_parameters(app_id, MINIMAL_PARAMETERS[app_id])
    expected = {**COMMON_DEFAULTS, **MINIMAL_PARAMETERS[app_id]}
    if app_id == IMAGE_APP_ID:
        expected.update(prompt=None, end_image_url=None)
    elif app_id == REFERENCE_APP_ID:
        expected.update(
            prompt=None, task="reference", image_urls=[], video_urls=[], audio_urls=[], seed=None
        )
    assert isinstance(config, BaseFalConfig)
    assert config.model_dump() == expected
    assert (
        config.__class__.__name__
        == {
            TEXT_APP_ID: "Seedance25FlashTextToVideoConfig",
            IMAGE_APP_ID: "Seedance25FlashImageToVideoConfig",
            REFERENCE_APP_ID: "Seedance25FlashReferenceToVideoConfig",
        }[app_id]
    )


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", APP_IDS)
@pytest.mark.parametrize(
    ("field", "value"),
    [
        *(("duration", value) for value in ["auto", *(str(n) for n in range(4, 31))]),
        *(("resolution", value) for value in ["480p", "720p"]),
        *(("bitrate_mode", value) for value in ["standard", "high"]),
        *(("codec", value) for value in ["auto", "H264", "H265"]),
        *(("output_format", value) for value in ["mp4", "mov"]),
        ("generate_audio", False),
        ("return_last_frame", True),
        ("end_user_id", "user-123"),
    ],
)
def test_flash_endpoints_accept_documented_options(app_id: str, field: str, value: object) -> None:
    """Flash endpoints accept documented options."""
    config = validate_parameters(app_id, {**MINIMAL_PARAMETERS[app_id], field: value})
    assert isinstance(config, BaseFalConfig)
    assert config.model_dump()[field] == value


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", [TEXT_APP_ID, REFERENCE_APP_ID])
@pytest.mark.parametrize("aspect_ratio", ["auto", "21:9", "16:9", "4:3", "1:1", "3:4", "9:16"])
def test_flash_text_and_reference_accept_documented_aspect_ratios(
    app_id: str, aspect_ratio: str
) -> None:
    """Flash text and reference accept documented aspect ratios."""
    config = validate_parameters(
        app_id, {**MINIMAL_PARAMETERS[app_id], "aspect_ratio": aspect_ratio}
    )
    assert isinstance(config, BaseFalConfig)
    assert config.model_dump()["aspect_ratio"] == aspect_ratio


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", APP_IDS)
@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("duration", 4),
        ("duration", "3"),
        ("duration", "31"),
        ("aspect_ratio", "2:1"),
        ("resolution", "1080p"),
        ("resolution", "4k"),
        ("bitrate_mode", "lossless"),
        ("codec", "AV1"),
        ("output_format", "webm"),
        ("unexpected", True),
    ],
)
def test_flash_endpoints_reject_unsupported_options(app_id: str, field: str, value: object) -> None:
    """Flash endpoints reject unsupported options."""
    with pytest.raises(ValidationError, match=field):
        validate_parameters(app_id, {**MINIMAL_PARAMETERS[app_id], field: value})


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("app_id", "field"), [(TEXT_APP_ID, "prompt"), (IMAGE_APP_ID, "image_url")]
)
@pytest.mark.parametrize("parameters", [{}, {"prompt": None, "image_url": None}])
def test_flash_endpoints_reject_missing_or_null_required_inputs(
    app_id: str, field: str, parameters: dict[str, object]
) -> None:
    """Flash endpoints reject missing or null required inputs."""
    with pytest.raises(ValidationError, match=field):
        validate_parameters(app_id, parameters)


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", [IMAGE_APP_ID, REFERENCE_APP_ID])
@pytest.mark.parametrize("prompt", [None, "", "A slow camera orbit around the subject."])
def test_flash_image_and_reference_accept_nullable_optional_prompts(
    app_id: str, prompt: str | None
) -> None:
    """Flash image and reference accept nullable optional prompts."""
    config = validate_parameters(app_id, {**MINIMAL_PARAMETERS[app_id], "prompt": prompt})
    assert isinstance(config, BaseFalConfig)
    assert config.model_dump()["prompt"] == prompt


@pytest.mark.req("SP-GEVANNI-59")
def test_flash_image_accepts_end_frame_and_requires_auto_aspect_ratio() -> None:
    """Flash image accepts end frame and requires auto aspect ratio."""
    config = validate_parameters(
        IMAGE_APP_ID,
        {**MINIMAL_PARAMETERS[IMAGE_APP_ID], "end_image_url": "https://example.com/end.png"},
    )
    assert isinstance(config, BaseFalConfig)
    assert config.model_dump()["end_image_url"] == "https://example.com/end.png"
    with pytest.raises(ValidationError, match="aspect_ratio"):
        validate_parameters(
            IMAGE_APP_ID, {**MINIMAL_PARAMETERS[IMAGE_APP_ID], "aspect_ratio": "16:9"}
        )


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("task", ["auto", "reference", "editing", "extension"])
def test_flash_reference_accepts_documented_tasks(task: str) -> None:
    """Flash reference accepts documented tasks."""
    config = validate_parameters(
        REFERENCE_APP_ID, {"task": task, "video_urls": ["https://example.com/reference.mov"]}
    )
    assert isinstance(config, BaseFalConfig)
    assert config.model_dump()["task"] == task


@pytest.mark.req("SP-GEVANNI-59")
def test_flash_reference_rejects_unsupported_tasks() -> None:
    """Flash reference rejects unsupported tasks."""
    with pytest.raises(ValidationError, match="task"):
        validate_parameters(REFERENCE_APP_ID, {"task": "interpolation"})


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("field", "limit"), [("image_urls", 10), ("video_urls", 5), ("audio_urls", 5)]
)
def test_flash_reference_enforces_each_documented_media_limit(field: str, limit: int) -> None:
    """Flash reference enforces each documented media limit."""
    urls = [f"https://example.com/reference-{n}" for n in range(limit)]
    config = validate_parameters(REFERENCE_APP_ID, {field: urls})
    assert isinstance(config, BaseFalConfig)
    assert config.model_dump()[field] == urls
    with pytest.raises(ValidationError, match=field):
        validate_parameters(REFERENCE_APP_ID, {field: [*urls, "https://example.com/extra"]})


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("field", ["image_urls", "video_urls", "audio_urls"])
@pytest.mark.parametrize("value", [None, [42]])
def test_flash_reference_rejects_null_lists_and_non_string_media(field: str, value: object) -> None:
    """Flash reference rejects null lists and non string media."""
    with pytest.raises(ValidationError, match=field):
        validate_parameters(REFERENCE_APP_ID, {field: value})


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("seed", [None, -1, 42, 2**40])
def test_flash_reference_accepts_nullable_integer_seed(seed: int | None) -> None:
    """Flash reference accepts nullable integer seed."""
    config = validate_parameters(REFERENCE_APP_ID, {"seed": seed})
    assert isinstance(config, BaseFalConfig)
    assert config.model_dump()["seed"] == seed


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", [TEXT_APP_ID, IMAGE_APP_ID])
def test_flash_text_and_image_reject_seed_input(app_id: str) -> None:
    """Flash text and image reject seed input."""
    with pytest.raises(ValidationError, match="seed"):
        validate_parameters(app_id, {**MINIMAL_PARAMETERS[app_id], "seed": 42})
