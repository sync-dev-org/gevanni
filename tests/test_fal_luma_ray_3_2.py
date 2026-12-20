from __future__ import annotations

import pytest
from _fal_video_support import (
    BaseFalConfig,
    config_class_for_app_id,
    parameter_values,
)
from pydantic import ValidationError

from gevanni.core import Job, JobValidationError, Session
from gevanni.core.providers._fal_luma import (
    LumaRay32EditControls,
    LumaRay32EditDepthControl,
    LumaRay32EditFaceControl,
    LumaRay32EditNormalsControl,
    LumaRay32EditPoseControl,
    LumaRay32EditTrajectoryControl,
    LumaRay32ImageToVideoConfig,
    LumaRay32ReframeConfig,
    LumaRay32ReframeSourcePosition,
    LumaRay32TextToVideoConfig,
    LumaRay32VideoToVideoConfig,
)


@pytest.mark.req("SP-GEVANNI-59")
def test_luma_ray_3_2_text_to_video_accepts_schema_defaults() -> None:
    """Luma ray 3 2 text to video accepts schema defaults."""
    config = LumaRay32TextToVideoConfig(
        prompt="A herd of wild horses galloping across a dusty desert plain."
    )
    assert config.model_dump() == parameter_values(
        {
            "app_id": "luma/agent/ray/v3.2/text-to-video",
            "prompt": "A herd of wild horses galloping across a dusty desert plain.",
            "aspect_ratio": "16:9",
            "resolution": "540p",
            "duration": "5s",
            "loop": False,
            "hdr": False,
            "exr_export": False,
            "enable_safety_checker": True,
        }
    )


@pytest.mark.req("SP-GEVANNI-59")
def test_luma_ray_3_2_text_to_video_accepts_all_fields() -> None:
    """Luma ray 3 2 text to video accepts all fields."""
    config = LumaRay32TextToVideoConfig(
        prompt="A macro shot of frost spreading over glass.",
        aspect_ratio="21:9",
        resolution="1080p",
        duration="5s",
        hdr=True,
        exr_export=True,
        enable_safety_checker=False,
    )
    assert config.hdr is True
    assert config.exr_export is True
    assert config.enable_safety_checker is False


@pytest.mark.req("SP-GEVANNI-59")
def test_luma_ray_3_2_image_to_video_accepts_first_frame_defaults() -> None:
    """Luma ray 3 2 image to video accepts first frame defaults."""
    config = LumaRay32ImageToVideoConfig(
        prompt="A majestic tiger prowls through a snowy landscape.",
        image_url="https://example.com/start.png",
    )
    assert config.model_dump() == parameter_values(
        {
            "app_id": "luma/agent/ray/v3.2/image-to-video",
            "prompt": "A majestic tiger prowls through a snowy landscape.",
            "image_url": "https://example.com/start.png",
            "end_image_url": None,
            "aspect_ratio": "16:9",
            "resolution": "540p",
            "duration": "5s",
            "loop": False,
            "hdr": False,
            "exr_export": False,
            "enable_safety_checker": True,
            "keyframes": None,
            "keyframe_indexes": None,
        }
    )


@pytest.mark.req("SP-GEVANNI-59")
def test_luma_ray_3_2_image_to_video_accepts_multi_keyframes() -> None:
    """Luma ray 3 2 image to video accepts multi keyframes."""
    config = LumaRay32ImageToVideoConfig(
        prompt="Interpolate a precise product turntable.",
        duration="10s",
        resolution="720p",
        hdr=True,
        keyframes=[
            "https://example.com/frame-0.png",
            "https://example.com/frame-120.png",
            "https://example.com/frame-240.png",
        ],
        keyframe_indexes=[0, 120, 240],
    )
    assert config.image_url is None
    assert config.duration == "10s"
    assert config.keyframe_indexes == [0, 120, 240]


@pytest.mark.req("SP-GEVANNI-59")
def test_luma_ray_3_2_video_to_video_accepts_controls() -> None:
    """Luma ray 3 2 video to video accepts controls."""
    config = LumaRay32VideoToVideoConfig(
        prompt="Restyle the footage as hand-painted watercolor animation.",
        video_url="https://example.com/source.mp4",
        resolution="720p",
        hdr=True,
        controls=LumaRay32EditControls(
            pose=LumaRay32EditPoseControl(strength="precise"),
            depth=LumaRay32EditDepthControl(blur=0.25),
            normals=LumaRay32EditNormalsControl(augmentation=0.3),
            trajectory=LumaRay32EditTrajectoryControl(sparsity=0.6),
            face=LumaRay32EditFaceControl(enabled=False),
        ),
    )
    assert config.model_dump()["controls"] == {
        "pose": {"enabled": True, "strength": "precise"},
        "depth": {"enabled": True, "blur": 0.25},
        "normals": {"enabled": True, "augmentation": 0.3},
        "trajectory": {"enabled": True, "sparsity": 0.6},
        "face": {"enabled": False},
    }


@pytest.mark.req("SP-GEVANNI-59")
def test_luma_ray_3_2_reframe_accepts_source_position() -> None:
    """Luma ray 3 2 reframe accepts source position."""
    config = LumaRay32ReframeConfig(
        prompt="Extend the scene into cinematic widescreen.",
        video_url="https://example.com/source.mp4",
        aspect_ratio="21:9",
        source_position=LumaRay32ReframeSourcePosition(
            x_norm=-0.1, y_norm=0.0, w_norm=1.2, h_norm=1.0
        ),
    )
    assert config.model_dump() == parameter_values(
        {
            "app_id": "luma/agent/ray/v3.2/reframe",
            "prompt": "Extend the scene into cinematic widescreen.",
            "video_url": "https://example.com/source.mp4",
            "aspect_ratio": "21:9",
            "resolution": "540p",
            "duration": None,
            "source_position": {"x_norm": -0.1, "y_norm": 0.0, "w_norm": 1.2, "h_norm": 1.0},
            "enable_safety_checker": True,
        }
    )


LUMA_INPUTS = [
    {"app_id": "luma/agent/ray/v3.2/text-to-video"},
    {"app_id": "luma/agent/ray/v3.2/image-to-video", "image_url": "https://example.com/start.png"},
    {"app_id": "luma/agent/ray/v3.2/video-to-video", "video_url": "https://example.com/source.mp4"},
    {
        "app_id": "luma/agent/ray/v3.2/reframe",
        "video_url": "https://example.com/source.mp4",
        "aspect_ratio": "16:9",
    },
]


def luma_config(payload: dict[str, str], **parameters: object) -> BaseFalConfig:
    return config_class_for_app_id(payload["app_id"]).model_validate(
        parameter_values({"prompt": "Animate the scene.", **payload, **parameters})
    )


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("payload", LUMA_INPUTS)
@pytest.mark.parametrize("length", [1, 6000])
def test_luma_ray_3_2_accepts_prompt_length_boundaries(
    payload: dict[str, str], length: int
) -> None:
    """Luma ray 3 2 accepts prompt length boundaries."""
    assert luma_config(payload, prompt="p" * length).model_dump()["prompt"] == "p" * length


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("payload", LUMA_INPUTS)
@pytest.mark.parametrize("length", [0, 6001])
def test_luma_ray_3_2_rejects_prompt_outside_length_bounds(
    payload: dict[str, str], length: int
) -> None:
    """Luma ray 3 2 rejects prompt outside length bounds."""
    with pytest.raises(ValidationError, match="prompt"):
        luma_config(payload, prompt="p" * length)


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("payload", LUMA_INPUTS)
def test_luma_ray_3_2_sends_default_and_explicit_screening_settings(
    payload: dict[str, str],
) -> None:
    """Luma ray 3 2 sends default and explicit screening settings."""
    assert luma_config(payload).model_dump()["enable_safety_checker"] is True
    assert (
        luma_config(payload, enable_safety_checker=False).model_dump()["enable_safety_checker"]
        is False
    )
    with pytest.raises(ValidationError, match="enable_safety_checker"):
        luma_config(payload, enable_safety_checker=None)


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("payload", LUMA_INPUTS[1:])
def test_luma_ray_3_2_requires_nonempty_source_url(payload: dict[str, str]) -> None:
    """Luma ray 3 2 requires nonempty source url."""
    field = "image_url" if "image_url" in payload else "video_url"
    assert (
        luma_config(payload, **{field: "https://example.com/x"}).model_dump()[field]
        == "https://example.com/x"
    )
    with pytest.raises(ValidationError, match="public http or https URL"):
        luma_config(payload, **{field: ""})


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("payload", LUMA_INPUTS[:2])
def test_luma_ray_3_2_generation_does_not_send_unsupported_reference_images(
    payload: dict[str, str],
) -> None:
    """Luma ray 3 2 generation does not send unsupported reference images."""
    config = luma_config(payload)
    assert "reference_image_urls" not in config.model_dump(exclude_none=True)
    assert "reference_image_urls" not in config.model_json_schema()["properties"]
    with pytest.raises(ValidationError, match="reference_image_urls"):
        luma_config(payload, reference_image_urls=["https://example.com/reference.png"])


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("duration", [None, "5s", "10s"])
def test_luma_ray_3_2_reframe_accepts_optional_duration(duration: str | None) -> None:
    """Luma ray 3 2 reframe accepts optional duration."""
    assert luma_config(LUMA_INPUTS[3], duration=duration).model_dump()["duration"] == duration


@pytest.mark.req("SP-GEVANNI-59")
def test_luma_ray_3_2_reframe_omits_unspecified_duration_and_rejects_invalid_duration() -> None:
    """Luma ray 3 2 reframe omits unspecified duration and rejects invalid duration."""
    assert "duration" not in luma_config(LUMA_INPUTS[3]).model_dump(exclude_none=True)
    with pytest.raises(ValidationError, match="duration"):
        luma_config(LUMA_INPUTS[3], duration="15s")


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("user", [None, "", "customer-123"])
def test_luma_ray_3_2_video_edit_accepts_optional_user(user: str | None) -> None:
    """Luma ray 3 2 video edit accepts optional user."""
    assert luma_config(LUMA_INPUTS[2], user=user).model_dump()["user"] == user


@pytest.mark.req("SP-GEVANNI-59")
def test_luma_ray_3_2_video_edit_omits_unspecified_user_and_rejects_nonstring_user() -> None:
    """Luma ray 3 2 video edit omits unspecified user and rejects nonstring user."""
    assert "user" not in luma_config(LUMA_INPUTS[2]).model_dump(exclude_none=True)
    with pytest.raises(ValidationError, match="user"):
        luma_config(LUMA_INPUTS[2], user=42)


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("payload", "needle"),
    [
        ({"app_id": "luma/agent/ray/v3.2/text-to-video"}, "prompt"),
        (
            {
                "app_id": "luma/agent/ray/v3.2/text-to-video",
                "prompt": "A quiet city park.",
                "resolution": "4k",
            },
            "resolution",
        ),
        (
            {
                "app_id": "luma/agent/ray/v3.2/text-to-video",
                "prompt": "A quiet city park.",
                "resolution": "540p",
                "hdr": True,
            },
            "hdr requires resolution",
        ),
        (
            {
                "app_id": "luma/agent/ray/v3.2/text-to-video",
                "prompt": "A quiet city park.",
                "duration": "10s",
                "loop": True,
            },
            "loop requires duration",
        ),
        (
            {
                "app_id": "luma/agent/ray/v3.2/text-to-video",
                "prompt": "A quiet city park.",
                "loop": True,
                "hdr": True,
            },
            "loop and hdr cannot both be true",
        ),
        (
            {
                "app_id": "luma/agent/ray/v3.2/text-to-video",
                "prompt": "A quiet city park.",
                "exr_export": True,
            },
            "exr_export requires hdr",
        ),
        (
            {
                "app_id": "luma/agent/ray/v3.2/text-to-video",
                "prompt": "A quiet city park.",
                "reference_image_urls": [
                    "https://example.com/1.png",
                    "https://example.com/2.png",
                    "https://example.com/3.png",
                    "https://example.com/4.png",
                    "https://example.com/5.png",
                ],
            },
            "reference_image_urls",
        ),
    ],
)
def test_luma_ray_3_2_text_to_video_rejects_invalid_payloads(
    payload: dict[str, object], needle: str
) -> None:
    """Luma ray 3 2 text to video rejects invalid payloads."""
    with pytest.raises(ValidationError, match=needle):
        LumaRay32TextToVideoConfig.model_validate(parameter_values(payload))


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("payload", "needle"),
    [
        (
            {"app_id": "luma/agent/ray/v3.2/image-to-video", "prompt": "Animate the frame."},
            "image_url or keyframes",
        ),
        (
            {
                "app_id": "luma/agent/ray/v3.2/image-to-video",
                "prompt": "Animate the frame.",
                "end_image_url": "https://example.com/end.png",
            },
            "end_image_url requires image_url",
        ),
        (
            {
                "app_id": "luma/agent/ray/v3.2/image-to-video",
                "prompt": "Animate the frame.",
                "image_url": "https://example.com/start.png",
                "keyframes": ["https://example.com/frame.png"],
                "keyframe_indexes": [0],
            },
            "image_url cannot be combined with keyframes",
        ),
        (
            {
                "app_id": "luma/agent/ray/v3.2/image-to-video",
                "prompt": "Animate the frame.",
                "image_url": "https://example.com/start.png",
                "duration": "10s",
            },
            '"10s" requires keyframes',
        ),
        (
            {
                "app_id": "luma/agent/ray/v3.2/image-to-video",
                "prompt": "Animate the frame.",
                "keyframes": ["https://example.com/frame.png"],
            },
            "keyframes and keyframe_indexes",
        ),
        (
            {
                "app_id": "luma/agent/ray/v3.2/image-to-video",
                "prompt": "Animate the frame.",
                "keyframes": ["https://example.com/frame-0.png", "https://example.com/frame-1.png"],
                "keyframe_indexes": [0],
            },
            "must have the same number of entries",
        ),
        (
            {
                "app_id": "luma/agent/ray/v3.2/image-to-video",
                "prompt": "Animate the frame.",
                "keyframes": ["https://example.com/frame-0.png", "https://example.com/frame-1.png"],
                "keyframe_indexes": [0, 0],
            },
            "each value may appear only once",
        ),
        (
            {
                "app_id": "luma/agent/ray/v3.2/image-to-video",
                "prompt": "Animate the frame.",
                "keyframes": ["https://example.com/frame.png"],
                "keyframe_indexes": [-1],
            },
            "greater than or equal to 0",
        ),
        (
            {
                "app_id": "luma/agent/ray/v3.2/image-to-video",
                "prompt": "Animate the frame.",
                "image_url": "https://example.com/start.png",
                "loop": True,
                "end_image_url": "https://example.com/end.png",
            },
            "loop cannot be true when end_image_url is set",
        ),
    ],
)
def test_luma_ray_3_2_image_to_video_rejects_invalid_payloads(
    payload: dict[str, object], needle: str
) -> None:
    """Luma ray 3 2 image to video rejects invalid payloads."""
    with pytest.raises(ValidationError, match=needle):
        LumaRay32ImageToVideoConfig.model_validate(parameter_values(payload))


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("payload", "needle"),
    [
        (
            {"app_id": "luma/agent/ray/v3.2/video-to-video", "prompt": "Restyle the clip."},
            "video_url",
        ),
        (
            {
                "app_id": "luma/agent/ray/v3.2/video-to-video",
                "prompt": "Restyle the clip.",
                "video_url": "https://example.com/source.mp4",
                "resolution": "540p",
                "hdr": True,
            },
            "hdr requires resolution",
        ),
        (
            {
                "app_id": "luma/agent/ray/v3.2/video-to-video",
                "prompt": "Restyle the clip.",
                "video_url": "https://example.com/source.mp4",
                "exr_export": True,
            },
            "exr_export requires hdr",
        ),
        (
            {
                "app_id": "luma/agent/ray/v3.2/video-to-video",
                "prompt": "Restyle the clip.",
                "video_url": "https://example.com/source.mp4",
                "edit_strength": "flex_2",
                "auto_controls": True,
            },
            "edit_strength cannot be set when auto_controls is true",
        ),
        (
            {
                "app_id": "luma/agent/ray/v3.2/video-to-video",
                "prompt": "Restyle the clip.",
                "video_url": "https://example.com/source.mp4",
                "auto_controls": True,
                "controls": {"pose": {"strength": "coarse"}},
            },
            "controls cannot be set when auto_controls is true",
        ),
        (
            {
                "app_id": "luma/agent/ray/v3.2/video-to-video",
                "prompt": "Restyle the clip.",
                "video_url": "https://example.com/source.mp4",
                "start_image_url": "https://example.com/start.png",
                "keyframes": ["https://example.com/frame.png"],
                "keyframe_indexes": [0],
            },
            "start_image_url cannot be combined with keyframes",
        ),
    ],
)
def test_luma_ray_3_2_video_to_video_rejects_invalid_payloads(
    payload: dict[str, object], needle: str
) -> None:
    """Luma ray 3 2 video to video rejects invalid payloads."""
    with pytest.raises(ValidationError, match=needle):
        LumaRay32VideoToVideoConfig.model_validate(parameter_values(payload))


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("payload", "needle"),
    [
        (
            {
                "app_id": "luma/agent/ray/v3.2/reframe",
                "prompt": "Extend the scene.",
                "video_url": "https://example.com/source.mp4",
            },
            "aspect_ratio",
        ),
        (
            {
                "app_id": "luma/agent/ray/v3.2/reframe",
                "prompt": "Extend the scene.",
                "video_url": "https://example.com/source.mp4",
                "aspect_ratio": "2:1",
            },
            "aspect_ratio",
        ),
        (
            {
                "app_id": "luma/agent/ray/v3.2/reframe",
                "prompt": "Extend the scene.",
                "video_url": "https://example.com/source.mp4",
                "aspect_ratio": "21:9",
                "source_position": {"x_norm": 0, "y_norm": 0, "w_norm": 0, "h_norm": 1},
            },
            "w_norm",
        ),
        (
            {
                "app_id": "luma/agent/ray/v3.2/reframe",
                "prompt": "Extend the scene.",
                "video_url": "https://example.com/source.mp4",
                "aspect_ratio": "21:9",
                "source_position": {"x_norm": -2.1, "y_norm": 0, "w_norm": 1, "h_norm": 1},
            },
            "x_norm",
        ),
    ],
)
def test_luma_ray_3_2_reframe_rejects_invalid_payloads(
    payload: dict[str, object], needle: str
) -> None:
    """Luma ray 3 2 reframe rejects invalid payloads."""
    with pytest.raises(ValidationError, match=needle):
        LumaRay32ReframeConfig.model_validate(parameter_values(payload))


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("has_keyframes", [False, True])
def test_luma_end_frame_guidance_distinguishes_start_image_and_keyframes(has_keyframes):
    """Use a starting image for an end frame, or use keyframes without an end frame."""
    app_id = "luma/agent/ray/v3.2/image-to-video"
    url = "https://example.com/frame.png"
    base = {"prompt": "Animate the boat.", "duration": "10s", "loop": True}
    keyframes = {"keyframes": [url], "keyframe_indexes": [0]}
    invalid = base | {"end_image_url": url}
    if has_keyframes:
        invalid |= keyframes
    session = Session("fal")
    with pytest.raises(JobValidationError) as caught:
        session.validate(Job(app_id=app_id, parameters=invalid))

    fields = {"end_image_url", "image_url", "keyframes", "loop"}
    if not has_keyframes:
        fields |= {"duration", "keyframe_indexes"}
    assert {issue.location for issue in caught.value.issues} == {(field,) for field in fields}
    (message,) = {issue.message for issue in caught.value.issues}
    assert all(field in message for field in fields)
    assert "Set loop to false" in message
    assert "Leave end_image_url empty" in message
    valid = [base | keyframes | {"loop": False}]
    if not has_keyframes:
        assert "5s" in message
        valid.append(invalid | {"image_url": url, "duration": "5s", "loop": False})
    for repair in valid:
        assert session.validate(Job(app_id=app_id, parameters=repair)).status == "valid"
