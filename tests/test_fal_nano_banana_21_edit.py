from __future__ import annotations

import pytest
from pydantic import ValidationError

from gevanni.core.models import Model
from gevanni.core.providers.fal import FalProvider
from gevanni.server import Job

APP_ID = "google/nano-banana-2.1/edit"


def parse(**parameters: object) -> Model:
    config_class = FalProvider.model_for(APP_ID)
    assert config_class is not None, f"{APP_ID} must be registered"
    return FalProvider.validate(
        Job(
            app_id=APP_ID,
            parameters={"prompt": "make the scene look like golden hour", **parameters},
        )
    )


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.req("SP-GEVANNI-2")
def test_nano_banana_2_1_edit_accepts_image_context(tmp_path) -> None:
    """Nano banana 2 1 edit accepts image context."""
    local = tmp_path / "local-input.png"
    local.write_bytes(b"PNG")
    urls = ["https://example.com/input.png", str(local)]

    assert parse(image_urls=urls).image_urls == urls


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.req("SP-GEVANNI-2")
@pytest.mark.parametrize("field_name", ["video_url", "pdf_url"])
def test_nano_banana_2_1_edit_accepts_non_image_context(field_name: str) -> None:
    """Nano banana 2 1 edit accepts non image context."""
    url = "https://example.com/context"
    config = parse(**{field_name: url})

    assert not config.image_urls
    assert getattr(config, field_name) == url


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.req("SP-GEVANNI-2")
def test_nano_banana_2_1_edit_accepts_empty_images_with_video_context() -> None:
    """Nano banana 2 1 edit accepts empty images with video context."""
    config = parse(image_urls=[], video_url="https://example.com/context.mp4")

    assert config.image_urls == []
    assert config.video_url == "https://example.com/context.mp4"


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.req("SP-GEVANNI-2")
@pytest.mark.parametrize(
    "parameters",
    [
        {},
        {"image_urls": []},
        {"video_url": None, "pdf_url": None},
        {"image_urls": [], "video_url": "", "pdf_url": ""},
    ],
)
def test_nano_banana_2_1_edit_requires_input_context(parameters: dict[str, object]) -> None:
    """Nano banana 2 1 edit requires input context."""
    with pytest.raises(ValidationError):
        parse(**parameters)


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.req("SP-GEVANNI-2")
@pytest.mark.parametrize("images", [None, "https://example.com/input.png", [42]])
def test_nano_banana_2_1_edit_requires_an_image_url_array(images: object) -> None:
    """Nano banana 2 1 edit requires an image url array."""
    with pytest.raises(ValidationError):
        parse(image_urls=images, pdf_url="https://example.com/context.pdf")


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.req("SP-GEVANNI-2")
def test_nano_banana_2_1_edit_rejects_audio_context() -> None:
    """Nano banana 2 1 edit rejects audio context."""
    with pytest.raises(ValidationError, match="audio_url"):
        parse(
            image_urls=["https://example.com/input.png"], audio_url="https://example.com/audio.mp3"
        )
