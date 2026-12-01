"""Parameter validation cases adapted from falx test_seedance_schema_updates.py (00425e8)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from gevanni.core.providers.fal import FalProvider
from gevanni.server import Job


def validate_parameters(app_id, parameters):
    return FalProvider.validate(Job(app_id=app_id, parameters=parameters))


SEEDANCE2_APP_IDS = tuple(
    f"bytedance/seedance-2.0/{tier}{mode}-to-video"
    for tier in ("", "fast/", "mini/")
    for mode in ("text", "image", "reference")
)
SEEDANCE25_APP_IDS = tuple(
    f"bytedance/seedance-2.5/{mode}-to-video" for mode in ("text", "image", "reference")
)
UPDATED_APP_IDS = SEEDANCE2_APP_IDS + SEEDANCE25_APP_IDS
REFERENCE_APP_ID = SEEDANCE25_APP_IDS[2]


def minimal_parameters(app_id: str) -> dict[str, object]:
    parameters: dict[str, object] = {"prompt": "A crane flies over a lake."}
    if app_id.endswith("/image-to-video"):
        parameters["image_url"] = "https://example.com/start.png"
    return parameters


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", SEEDANCE2_APP_IDS)
def test_seedance2_omits_unsupported_seed_from_request_and_randomization(app_id: str) -> None:
    """Seedance2 omits unsupported seed from request and randomization."""
    config = validate_parameters(app_id, minimal_parameters(app_id))
    assert "seed" not in config.model_dump(exclude={"app_id"}, exclude_none=True)
    assert type(config).seed_field is None
    with pytest.raises(ValidationError, match="seed"):
        validate_parameters(app_id, {**minimal_parameters(app_id), "seed": 42})


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", UPDATED_APP_IDS)
@pytest.mark.parametrize("codec", ["auto", "H264", "H265"])
def test_seedance_preserves_codec_and_last_frame_options(app_id: str, codec: str) -> None:
    """Seedance preserves codec and last frame options."""
    config = validate_parameters(
        app_id, {**minimal_parameters(app_id), "codec": codec, "return_last_frame": True}
    )
    arguments = config.model_dump(exclude={"app_id"}, exclude_none=True)
    assert arguments["codec"] == codec
    assert arguments["return_last_frame"] is True


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", UPDATED_APP_IDS)
@pytest.mark.parametrize(("field", "value"), [("codec", "AV1"), ("return_last_frame", None)])
def test_seedance_rejects_invalid_output_options(app_id: str, field: str, value: object) -> None:
    """Seedance rejects invalid output options."""
    with pytest.raises(ValidationError, match=field):
        validate_parameters(app_id, {**minimal_parameters(app_id), field: value})


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    "app_id", [app_id for app_id in SEEDANCE2_APP_IDS if "/reference-" in app_id]
)
@pytest.mark.parametrize("duration", ["auto", *(str(value) for value in range(4, 16))])
def test_seedance2_preserves_duration_strings_in_requests(app_id: str, duration: str) -> None:
    """Seedance2 preserves duration strings in requests."""
    config = validate_parameters(app_id, {**minimal_parameters(app_id), "duration": duration})
    assert config.model_dump()["duration"] == duration


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", SEEDANCE2_APP_IDS)
def test_seedance2_rejects_integer_durations(app_id: str) -> None:
    """Seedance2 rejects integer durations."""
    with pytest.raises(ValidationError, match="duration"):
        validate_parameters(app_id, {**minimal_parameters(app_id), "duration": 4})


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    "app_id", [app_id for app_id in SEEDANCE2_APP_IDS if "/reference-" in app_id]
)
@pytest.mark.parametrize("duration", ["3", "16"])
def test_seedance2_reference_rejects_out_of_range_durations(app_id: str, duration: str) -> None:
    """Seedance2 reference rejects out of range durations."""
    with pytest.raises(ValidationError, match="duration"):
        validate_parameters(app_id, {**minimal_parameters(app_id), "duration": duration})


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", SEEDANCE25_APP_IDS)
@pytest.mark.parametrize("output_format", ["mp4", "mov"])
def test_seedance25_preserves_4k_draft_and_output_format(app_id: str, output_format: str) -> None:
    """Seedance25 preserves 4k draft and output format."""
    config = validate_parameters(
        app_id,
        {
            **minimal_parameters(app_id),
            "resolution": "4k",
            "draft": True,
            "output_format": output_format,
        },
    )
    arguments = config.model_dump(exclude={"app_id"}, exclude_none=True)
    assert arguments["resolution"] == "4k"
    assert arguments["draft"] is True
    assert arguments["output_format"] == output_format


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", SEEDANCE25_APP_IDS)
@pytest.mark.parametrize(("field", "value"), [("draft", None), ("output_format", "webm")])
def test_seedance25_rejects_invalid_draft_and_format_options(
    app_id: str, field: str, value: object
) -> None:
    """Seedance25 rejects invalid draft and format options."""
    with pytest.raises(ValidationError, match=field):
        validate_parameters(app_id, {**minimal_parameters(app_id), field: value})


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", SEEDANCE25_APP_IDS[1:])
@pytest.mark.parametrize("parameters", [{}, {"prompt": None}])
def test_seedance25_image_and_reference_allow_omitted_or_null_prompt(
    app_id: str, parameters: dict[str, object]
) -> None:
    """Seedance25 image and reference allow omitted or null prompt."""
    if app_id.endswith("/image-to-video"):
        parameters = {**parameters, "image_url": "https://example.com/start.png"}
    config = validate_parameters(app_id, parameters)
    assert config.model_dump()["prompt"] is None
    assert "prompt" not in FalProvider.model_for(app_id).model_json_schema().get("required", [])


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("task", ["auto", "reference", "editing", "extension"])
@pytest.mark.parametrize("seed", [None, -1, 42, 2**40])
def test_seedance25_reference_preserves_task_and_nullable_seed(task: str, seed: int | None) -> None:
    """Seedance25 reference preserves task and nullable seed."""
    config = validate_parameters(REFERENCE_APP_ID, {"task": task, "seed": seed})
    assert config.model_dump()["task"] == task
    assert config.model_dump()["seed"] == seed
    assert type(config).seed_field == "seed"


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(("field", "value"), [("task", "extend"), ("seed", "invalid")])
def test_seedance25_reference_rejects_invalid_task_and_seed(field: str, value: object) -> None:
    """Seedance25 reference rejects invalid task and seed."""
    with pytest.raises(ValidationError, match=field):
        validate_parameters(REFERENCE_APP_ID, {field: value})
