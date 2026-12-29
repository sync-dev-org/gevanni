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
    "topaz/starlight-mini": {"output_frame_rate", "upscaling_factor"},
    "topaz/hyperion-3-hdr": {"video_encoder"},
    "topaz/hyperion-3-bit-depth": {"video_encoder", "quant_strength"},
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
        "topaz/denoise-max": {"source_path", "source_url", "source_id", "strength"},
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


def schema_media_hints(schema, path=()):
    if isinstance(schema, dict):
        ui = schema.get("ui", {})
        if "media" in ui:
            yield path, ui["media"]
        for key, child in schema.items():
            yield from schema_media_hints(child, (*path, key))
    elif isinstance(schema, list):
        for index, child in enumerate(schema):
            yield from schema_media_hints(child, (*path, index))


@pytest.fixture(scope="module")
def model_schemas():
    return {
        (provider.name, model): provider.model_for(model).parameter_schema()
        for provider in default_registry().all()
        for model in provider.models
    }


@pytest.mark.req("SP-GEVANNI-231")
def test_model_schema_marks_only_planned_media_fields(model_schemas):
    """The planned model fields advertise their permitted media, including nested inputs."""
    expected_fields = {
        ("openai", "gpt-transcribe"): {"file": ["audio", "video"]},
        ("fal", "alibaba/wan-3.0/reference-to-video"): {"file_url": ["document"]},
        ("fal", "alibaba/wan-3.0-prime/reference-to-video"): {"file_url": ["document"]},
        ("fal", "bria/video/erase/mask"): {"mask_video_url": ["video"]},
        ("fal", "mureka/api/files/upload"): {"file_url": ["audio", "image", "video"]},
        ("fal", "hyper3d/rigging"): {"model_url": ["3d"], "animation_urls": ["3d"]},
    }
    for model in (
        "hyper3d/lowpoly/mesh-to-3d",
        "meshy/n1/retexture",
        "meshy/rigging",
        "meshy/rigging/multi-animation",
        "meshy/v6-lite/retexture",
        "meshy/v6/retexture",
        "meshy/v7/retexture",
    ):
        expected_fields["fal", model] = {"model_url": ["3d"]}
    for model in (
        "bloom-2",
        "bloom-creative",
        "bloom-realism",
        "wonder-4",
        "standard-2",
        "denoise-max",
    ):
        expected_fields["topaz", f"topaz/{model}"] = {
            "source_path": ["image"],
            "source_url": ["image"],
        }
    for model in TOPAZ_VIDEO:
        expected_fields["topaz", model] = {"source_path": ["video"]}
        expected_fields["topaz", f"{model}/express"] = {"source_path": ["video"]}
    expected = {
        model: {("properties", field): kinds for field, kinds in fields.items()}
        for model, fields in expected_fields.items()
    }
    for model in ("minimax/h3-max/reference-to-video", "minimax/h3-max-turbo/reference-to-video"):
        key = ("fal", model)
        item = model_schemas[key]["properties"]["reference_conditions"]["items"]
        url_path = (*item["$ref"].removeprefix("#/").split("/"), "properties", "url")
        expected[key] = {url_path: ["image", "video", "audio"]}

    actual = {}
    for model, schema in model_schemas.items():
        if hints := dict(schema_media_hints(schema)):
            actual[model] = hints
    assert actual == expected


@pytest.mark.req("SP-GEVANNI-231")
def test_model_schema_media_hints_are_nonempty_lists_of_distinct_kinds(model_schemas):
    """Every media hint consists of one or more distinct supported media kinds."""
    hints = [
        (model, path, kinds)
        for model, schema in model_schemas.items()
        for path, kinds in schema_media_hints(schema)
    ]
    assert hints, "No model schema advertises media kinds"
    for model, path, kinds in hints:
        assert isinstance(kinds, list) and kinds, (model, path, kinds)
        assert all(kind in ("image", "video", "audio", "3d", "document") for kind in kinds), (
            model,
            path,
            kinds,
        )
        assert len(kinds) == len(set(kinds)), (model, path, kinds)
