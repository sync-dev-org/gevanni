"""Parameter contracts adapted from falx 00425e8: test_grok_imagine_image_v2_0_edit.py."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from gevanni.core import Job, JobValidationError, Session
from gevanni.core.providers._fal_grok import GrokImagineImageV20EditConfig
from gevanni.core.providers.fal import FalProvider

SUPPORTED_APP_IDS = FalProvider.models
config_class_for_app_id = FalProvider.model_for
APP_ID = "xai/grok-imagine-image/v2.0/edit"
IMAGE_URL = "https://example.com/input.png"
ASPECT_RATIOS = [
    "auto",
    "2:1",
    "20:9",
    "19.5:9",
    "16:9",
    "4:3",
    "3:2",
    "1:1",
    "2:3",
    "3:4",
    "9:16",
    "9:19.5",
    "9:20",
    "1:2",
    "21:9",
    "5:2",
]


@pytest.mark.req("SP-GEVANNI-59")
def test_grok_imagine_image_v2_0_edit_accepts_schema_defaults() -> None:
    """Grok imagine image v2 0 edit accepts schema defaults."""
    config = GrokImagineImageV20EditConfig(
        prompt="Make the scene more realistic.", image_urls=[IMAGE_URL]
    )
    assert config.model_dump() == {
        "prompt": "Make the scene more realistic.",
        "aspect_ratio": "auto",
        "resolution": "1k",
        "quality": "medium",
        "num_images": 1,
        "output_format": "jpeg",
        "sync_mode": False,
        "enable_safety_checker": True,
        "image_urls": [IMAGE_URL],
    }


@pytest.mark.req("SP-GEVANNI-59")
def test_grok_imagine_image_v2_0_edit_accepts_all_fields() -> None:
    """Grok imagine image v2 0 edit accepts all fields."""
    config = GrokImagineImageV20EditConfig(
        prompt="Make the scene more realistic.",
        aspect_ratio="16:9",
        resolution="2k",
        quality="low",
        num_images=4,
        output_format="png",
        sync_mode=True,
        enable_safety_checker=False,
        image_urls=[f"https://example.com/source-{index}.png" for index in range(5)],
    )
    assert config.aspect_ratio == "16:9"
    assert config.resolution == "2k"
    assert config.quality == "low"
    assert config.num_images == 4
    assert config.output_format == "png"
    assert config.sync_mode is True
    assert config.enable_safety_checker is False
    assert len(config.image_urls or []) == 5


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("aspect_ratio", ASPECT_RATIOS)
def test_grok_imagine_image_v2_0_edit_accepts_aspect_ratio_enum(aspect_ratio: str) -> None:
    """Grok imagine image v2 0 edit accepts aspect ratio enum."""
    config = GrokImagineImageV20EditConfig(
        prompt="Edit the image.", image_urls=[IMAGE_URL], aspect_ratio=aspect_ratio
    )
    assert config.aspect_ratio == aspect_ratio


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("image_count", [1, 5])
def test_grok_imagine_image_v2_0_edit_accepts_one_to_five_reference_images(image_count):
    """Grok accepts the minimum and maximum number of reference images."""
    image_urls = [f"https://example.com/input-{index}.png" for index in range(image_count)]
    job = Job(app_id=APP_ID, parameters={"prompt": "Edit the image.", "image_urls": image_urls})
    assert Session("fal").validate(job).app_id == APP_ID


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    "parameters", [{}, {"image_urls": []}, {"image_urls": None}, {"image_urls": [IMAGE_URL] * 6}]
)
def test_grok_imagine_image_v2_0_edit_locates_invalid_reference_images(parameters):
    """Missing or invalid reference images identify image_urls in the job validation error.

    The 2026-12-15 fal API probe (#53 responses 044–046) returned 422 for
    omission, an empty array and null. The 2026-12-15 OpenAPI documented five
    as the maximum in the field description.
    """
    job = Job(app_id=APP_ID, parameters={"prompt": "Edit the image.", **parameters})

    with pytest.raises(JobValidationError) as rejected:
        Session("fal").validate(job)

    assert [issue.location for issue in rejected.value.issues] == [("image_urls",)]


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("parameters", "needle"),
    [
        ({}, "prompt"),
        ({"prompt": "x" * 8001}, "prompt"),
        ({"prompt": "Edit the image.", "aspect_ratio": "3:1"}, "aspect_ratio"),
        ({"prompt": "Edit the image.", "num_images": 0}, "num_images"),
        ({"prompt": "Edit the image.", "num_images": 11}, "num_images"),
        ({"prompt": "Edit the image.", "quality": "high"}, "quality"),
        ({"prompt": "Edit the image.", "resolution": "4k"}, "resolution"),
        ({"prompt": "Edit the image.", "enable_safety_checker": None}, "enable_safety_checker"),
        ({"prompt": "Edit the image.", "unexpected": True}, "unexpected"),
    ],
)
def test_grok_imagine_image_v2_0_edit_rejects_invalid_payloads(
    parameters: dict[str, object], needle: str
) -> None:
    """Grok imagine image v2 0 edit rejects invalid payloads."""
    with pytest.raises(ValidationError, match=needle):
        GrokImagineImageV20EditConfig.model_validate({"image_urls": [IMAGE_URL], **parameters})


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.req("SP-GEVANNI-165")
def test_grok_imagine_image_v2_0_edit_is_registered() -> None:
    """The registered Grok editor requires one to five reference images and has no seed."""
    assert APP_ID in SUPPORTED_APP_IDS
    model = config_class_for_app_id(APP_ID)
    assert model is GrokImagineImageV20EditConfig
    assert model.seed_field is None
    schema = model.parameter_schema()
    assert "image_urls" in schema["required"]
    assert schema["properties"]["image_urls"]["minItems"] == 1
    assert schema["properties"]["image_urls"]["maxItems"] == 5


@pytest.mark.req("SP-GEVANNI-59")
def test_grok_imagine_image_v2_0_edit_schema_describes_edited_image_quality() -> None:
    """Grok imagine image v2 0 edit schema describes edited image quality."""
    schema = GrokImagineImageV20EditConfig.model_json_schema()
    quality = schema["properties"]["quality"]
    assert "Quality level of the edited image." in quality["description"]
    assert "`auto`" in quality["description"]
    assert quality["default"] == "medium"
    assert quality["enum"] == ["low", "medium", "auto"]


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("field", "value"), [("resolution", "1.5k"), ("quality", "auto"), ("num_images", 10)]
)
def test_grok_imagine_image_v2_0_edit_accepts_current_image_options(
    field: str, value: str | int
) -> None:
    """Grok imagine image v2 0 edit accepts current image options."""
    config = GrokImagineImageV20EditConfig.model_validate(
        {"prompt": "Edit the image.", "image_urls": [IMAGE_URL], field: value}
    )
    assert config.model_dump(exclude={"app_id"})[field] == value
