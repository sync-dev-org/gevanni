"""The REST schema carries the author's main controls for each non-fal model (server)."""

import httpx
import pytest
from server_fixtures import standard_app

from gevanni.core import default_registry

TestClient = pytest.importorskip("fastapi.testclient").TestClient
pytest.importorskip("python_multipart")

GOOGLE_IMAGES = {
    "gemini-nano-banana-2.1": {"images", "videos", "aspect_ratio", "image_size"},
    "gemini-nano-banana-3": {"images", "videos", "aspect_ratio", "image_size"},
    "gemini-3-pro-image": {"images", "aspect_ratio", "image_size"},
    "gemini-3.1-flash-image": {"images", "videos", "aspect_ratio", "image_size"},
    "gemini-3.1-flash-lite-image": {"images", "videos", "aspect_ratio"},
    "gemini-2.5-flash-image": {"images", "aspect_ratio"},
    "gemini-omni-1.2-flash": {"images", "videos", "aspect_ratio", "resolution", "duration"},
    "gemini-3.8-flash-tts": {"prompt", "voice"},
    "gemini-3.8-flash-lite-tts": {"prompt", "voice"},
    "lyria-3-pro-preview": {"images"},
    "lyria-3-clip-preview": {"images"},
}
OPENAI_IMAGES = (
    "gpt-image-2.6-sunburst",
    "gpt-image-2.6-flare",
    "gpt-image-2.5-sunburst",
    "gpt-image-2.5-flare",
    "gpt-image-2.5-sunburst-2026-09-08",
    "gpt-image-2.5-flare-2026-09-08",
    "gpt-image-2",
    "gpt-image-2-2026-04-21",
)
IMAGE_CONTROLS = {"n", "size", "quality"}
LITELLM_IMAGES = {
    "gemini-nano-banana-2.1": {"n", "aspect_ratio", "image_size"},
    "gemini-nano-banana-3": {"n", "aspect_ratio", "image_size"},
    "gemini-3-pro-image": {"n", "aspect_ratio", "image_size"},
    "gemini-3.1-flash-lite-image": {"n", "aspect_ratio"},
    "gpt-image-2.6-sunburst": IMAGE_CONTROLS,
    "gpt-image-2.6-flare": IMAGE_CONTROLS,
    "gpt-image-2.5-sunburst": IMAGE_CONTROLS,
    "gpt-image-2.5-flare": IMAGE_CONTROLS,
    "gpt-image-2": IMAGE_CONTROLS,
}
TOPAZ_VIDEO = {
    "topaz/proteus": {"output_frame_rate", "auto", "compression", "details", "noise"},
    "topaz/astra-2": {"output_frame_rate", "creativity", "realism", "sharp", "prompt"},
    "topaz/starlight-precise-2.5": {"output_frame_rate", "upscaling_factor"},
    "topaz/starlight-precise-2.6": {"output_frame_rate", "upscaling_factor", "sharpness"},
    "topaz/starlight-2.7": {"sharpness"},
    "topaz/starlight-fast-2": {"output_frame_rate", "upscaling_factor"},
    "topaz/starlight-fast-3": {"output_frame_rate"},
    "topaz/starlight-hq": {"output_frame_rate", "upscaling_factor"},
    "topaz/starlight-mini": {"output_frame_rate", "upscaling_factor"},
    "topaz/starlight-sharp": {"output_frame_rate", "upscaling_factor"},
    "topaz/hyperion-3-hdr": {"video_encoder"},
}
TOPAZ_IMAGE_CONTROLS = {"source_path", "source_url", "source_id", "output_width", "output_height"}
EXPECTED_IMPORTANT = {
    "gemini": {**GOOGLE_IMAGES, "lyria-3.5": {"images"}, "lyria-4": {"reference_audio"}},
    "vertex-ai": {**GOOGLE_IMAGES, "lyria-002": set()},
    "openai": {
        **dict.fromkeys(
            (
                "gpt-6.3-astra",
                "gpt-6.2-astra",
                "gpt-6.2-sol",
                "gpt-6.1-terra",
                "gpt-6-astra",
                "gpt-6-sol",
                "gpt-6.1-sol",
                "gpt-6-cyber",
                "gpt-transcribe",
            ),
            set(),
        ),
        "gpt-6-luna": {"questions"},
        **dict.fromkeys(OPENAI_IMAGES, IMAGE_CONTROLS),
        **dict.fromkeys(
            (model + "/edit" for model in OPENAI_IMAGES), IMAGE_CONTROLS | {"image", "images"}
        ),
    },
    "litellm": {
        **LITELLM_IMAGES,
        **{
            model + "/edit": controls | ({"image", "images"} if model.startswith("gpt-") else set())
            for model, controls in LITELLM_IMAGES.items()
        },
        "gemini-omni-1.2-flash": GOOGLE_IMAGES["gemini-omni-1.2-flash"],
    },
    "topaz": {
        **dict.fromkeys(
            ("topaz/bloom-2", "topaz/bloom-creative", "topaz/bloom-realism"),
            TOPAZ_IMAGE_CONTROLS | {"prompt", "creativity"},
        ),
        "topaz/wonder-4": TOPAZ_IMAGE_CONTROLS,
        "topaz/standard-2": TOPAZ_IMAGE_CONTROLS | {"sharpen", "fix_compression", "denoise"},
        **TOPAZ_VIDEO,
        **{
            model + "/express": controls | {"source_path", "source_external", "source_container"}
            for model, controls in TOPAZ_VIDEO.items()
        },
    },
}
PROVIDERS = {
    provider.name: provider
    for provider in default_registry().all()
    if provider.name in EXPECTED_IMPORTANT
}
MODELS = [
    pytest.param(provider.name, model, id=f"{provider.name}:{model}")
    for provider in PROVIDERS.values()
    for model in provider.models
]


@pytest.fixture
def schema_service(tmp_path):
    def no_requests(request):
        pytest.fail("Discovering main controls must not call a provider")

    with TestClient(standard_app(tmp_path, transport=httpx.MockTransport(no_requests))) as client:
        yield client


@pytest.mark.req("SP-GEVANNI-64")
@pytest.mark.req("SP-GEVANNI-160")
@pytest.mark.req("SP-GEVANNI-161")
@pytest.mark.parametrize(("provider", "model"), MODELS)
def test_model_schema_exposes_authored_main_controls(schema_service, provider, model):
    """Every non-fal model exposes its chosen controls, including conditional generation inputs."""
    response = schema_service.get(f"/api/providers/{provider}/schema", params={"model": model})
    assert response.status_code == 200
    schema = response.json()
    important = {
        name
        for name, field in schema["properties"].items()
        if field.get("ui", {}).get("important") is True
    }
    assert important == EXPECTED_IMPORTANT[provider][model]
    assert set(schema.get("required", ())) | important
    declared = PROVIDERS[provider].model_for(model).parameter_schema()
    assert schema == declared
