"""Public output modality metadata for provider models (core)."""

import json

import pytest

from gevanni.core import Model, default_registry, provider_credentials


@pytest.mark.req("SP-GEVANNI-226")
def test_output_modalities_are_available_without_credentials(monkeypatch, tmp_path):
    """Registered models expose known output kinds or None without credentials."""
    for name in (
        "GEMINI_API_KEY",
        "GOOGLE_APPLICATION_CREDENTIALS",
        "TOPAZ_API_KEY",
        "FAL_KEY",
        "OPENAI_API_KEY",
        "LITELLM_API_KEY",
        "HF_KEY",
        "RUNWAYML_API_SECRET",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("CLOUDSDK_CONFIG", str(tmp_path))
    assert not any(provider_credentials().values())

    assert Model.output_modalities is None
    allowed = {"image", "video", "audio", "3d", "text", "data"}
    for provider in default_registry().all():
        for model_id, model in provider.models.items():
            kinds = model.output_modalities
            if kinds is not None:
                assert isinstance(kinds, tuple), model_id
                assert kinds and set(kinds) <= allowed, model_id
                assert len(kinds) == len(set(kinds)), model_id


@pytest.mark.req("SP-GEVANNI-226")
@pytest.mark.parametrize(
    ("provider_name", "model_id", "expected"),
    [
        ("gemini", "gemini-nano-banana-2.1", {"image"}),
        ("gemini", "gemini-omni-1.2-flash", {"video"}),
        ("gemini", "lyria-3-pro-preview", {"audio"}),
        ("vertex-ai", "lyria-3-pro-preview", {"audio"}),
        ("litellm", "gemini-omni-1.2-flash", {"video"}),
        ("topaz", "topaz/proteus/express", {"video"}),
        ("topaz", "topaz/hyperion-3-bit-depth", {"video"}),
        ("topaz", "topaz/hyperion-3-bit-depth/express", {"video"}),
        ("topaz", "topaz/denoise-max", {"image"}),
        ("openai", "gpt-6-luna", {"text", "data"}),
        ("openai", "gpt-6.3-astra", {"text"}),
        ("openai", "gpt-transcribe", {"text"}),
        ("fal", "fal-ai/lyria3/pro", {"audio"}),
        ("fal", "meshy/v7.5/image-to-3d", {"3d"}),
        ("fal", "meshy/relief", {"image", "3d"}),
        ("fal", "speridlabs/iris-z", {"image", "data"}),
        ("fal", "speridlabs/iris-z/text-to-rgbd", {"image", "data"}),
        ("fal", "speridlabs/iris-z/text-to-image", {"image"}),
        ("fal", "openai/gpt-image-2.6/sunburst/text-to-image", {"image", "video"}),
        ("fal", "openai/gpt-image-2.6/flare/edit", {"image", "video"}),
        ("fal", "fal-ai/vidu/q4/image-to-video", {"video"}),
        ("fal", "fal-ai/sam-3-1/image", {"image"}),
        ("fal", "fal-ai/sam-3-1/image-rle", {"data"}),
        ("fal", "fal-ai/sam-3-1/video-rle", {"data"}),
        ("fal", "mureka/api/files/upload", {"data"}),
        ("fal", "mureka/v9.6/generate/song", {"audio"}),
        ("fal", "mureka/v9.6/generate/instrumental", {"audio"}),
        ("fal", "mirelo-ai/sfx2.1/text-to-audio", {"audio"}),
        ("fal", "mirelo-ai/sfx2.1/video-to-audio", {"audio"}),
        ("fal", "mirelo-ai/sfx2.1/video-to-video", {"video"}),
        ("fal", "topaz/bit-depth/video", {"video"}),
        ("fal", "kotoba-technologies/kotoba-stt/v1/speech-to-text", {"text"}),
        ("fal", "fal-ai/vggt-1b", {"data", "image", "3d"}),
        ("fal", "fal-ai/motion-to-code/gsap", {"text"}),
        ("higgs", "higgsfield/ads-studio/v1.0", {"image"}),
        ("runway", "recipes/ad_localization", {"image"}),
        ("runway", "recipes/product_ad", {"video"}),
        ("runway", "image_to_mesh/trellis_2", {"3d"}),
        ("runway", "text_to_mesh/tripo3d_h3_5", {"3d"}),
        ("runway", "image_to_mesh/tripo3d_h3_5", {"3d"}),
        ("runway", "speech_to_speech/eleven_multilingual_sts_v2", {"audio", "video"}),
        ("runway", "voice_dubbing/eleven_voice_dubbing", {"audio"}),
        ("runway", "text_to_image/gpt_image_2_6_sunburst", {"image", "video"}),
        ("runway", "text_to_image/gpt_image_2_6_flare", {"image", "video"}),
        ("runway", "text_to_image/gpt_image_2_5_flare", {"image"}),
    ],
)
def test_output_modalities_identify_intended_products(provider_name, model_id, expected):
    """Kinds describe the intended outputs, including multiple products and external delivery."""
    provider = next(p for p in default_registry().all() if p.name == provider_name)
    assert set(provider.model_for(model_id).output_modalities) == expected


@pytest.mark.req("SP-GEVANNI-226")
def test_output_modalities_are_not_job_parameters():
    """The metadata is outside the parameter fields and published parameter schema."""
    models = {model for provider in default_registry().all() for model in provider.models.values()}
    for model in models:
        assert "output_modalities" not in model.model_fields, model
        assert '"output_modalities"' not in json.dumps(model.parameter_schema()), model
