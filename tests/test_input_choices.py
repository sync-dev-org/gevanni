"""Input choice hints in parameter schemas and the job validation they describe."""

from itertools import product

import httpx
import pytest
from pydantic import ValidationError
from server_fixtures import standard_app

from gevanni.core import Job, default_registry, validation_error

HAPPY_WAN = "alibaba/happy-wan/image-to-video"
MESHY_N1 = "meshy/n1/retexture"
LUMA = "luma/agent/ray/v3.2/image-to-video"
PIXVERSE = "pixverse/v7/reference-to-video"
H3_MAX = "minimax/h3-max/reference-to-video"
RUNWAY_NANO_BANANA = "text_to_image/nano_banana_3"
RUNWAY_ELEVEN_MUSIC = "text_to_music/eleven_music_v2_5"
GPT_EDIT = (
    "gpt-image-2.6-sunburst",
    "gpt-image-2.6-flare",
    "gpt-image-2.5-sunburst",
    "gpt-image-2.5-flare",
    "gpt-image-2",
)
DATED_GPT_EDIT = (
    "gpt-image-2.5-sunburst-2026-09-08",
    "gpt-image-2.5-flare-2026-09-08",
    "gpt-image-2-2026-04-21",
)
TOPAZ_EXPRESS = (
    "proteus",
    "astra-2",
    "starlight-precise-2.5",
    "starlight-precise-2.6",
    "starlight-2.7",
    "starlight-fast-2",
    "starlight-fast-3",
    "starlight-mini",
    "hyperion-3-hdr",
)
IMAGE_CHOICE = [{"rule_kind": "at_least_one_of", "fields": ["image", "images"]}]
EXPRESS_CHOICE = [{"rule_kind": "at_least_one_of", "fields": ["source_path", "source_external"]}]
ADDITIONAL_CHOICES = (
    (
        "fal",
        ("fal-ai/nano-banana-2/edit", "fal-ai/gemini-3.1-flash-image-preview/edit"),
        "at_least_one_of",
        ("image_urls", "video_url", "audio_url", "pdf_url", "history", "context"),
    ),
    (
        "fal",
        ("fal-ai/nano-banana-pro/edit", "fal-ai/gemini-3-pro-image-preview/edit"),
        "at_least_one_of",
        ("image_urls", "history", "context"),
    ),
    (
        "fal",
        ("google/nano-banana-2.1/edit", "google/nano-banana-3/edit"),
        "at_least_one_of",
        ("image_urls", "video_url", "pdf_url"),
    ),
    (
        "fal",
        ("blackforestlabs/flux-3.1/reference-to-video",),
        "at_least_one_of",
        ("image_urls", "video_urls", "audio_urls"),
    ),
    ("fal", (PIXVERSE,), "at_least_one_of", ("image_references", "video_references")),
    ("fal", (LUMA,), "at_least_one_of", ("image_url", "keyframes")),
    (
        "fal",
        (H3_MAX,),
        "at_least_one_of",
        (
            "reference_image_urls",
            "reference_video_urls",
            "reference_audio_urls",
            "reference_conditions",
        ),
    ),
    (
        "fal",
        ("fal-ai/motion-to-code/glsl", "fal-ai/motion-to-code/gsap"),
        "at_least_one_of",
        ("prompt", "video_url", "image_url"),
    ),
    (
        "fal",
        ("mureka/v8/generate/song", "mureka/v9/generate/song", "mureka/v9.6/generate/song"),
        "at_least_one_of",
        ("prompt", "lyrics"),
    ),
    (
        "fal",
        ("mureka/v8/generate/soundtrack", "mureka/v9/generate/soundtrack"),
        "exactly_one_of",
        ("image_id", "video_id"),
    ),
    (
        "fal",
        (
            "mureka/v8/generate/instrumental",
            "mureka/v9/generate/instrumental",
            "mureka/v9.6/generate/instrumental",
        ),
        "exactly_one_of",
        ("prompt", "instrumental_id"),
    ),
    (
        "fal",
        ("mureka/v8/song/extend", "mureka/v8/song/remix", "mureka/v8/generate/track"),
        "exactly_one_of",
        ("song_id", "upload_audio_id"),
    ),
    (
        "higgs",
        (
            "alibaba/happy-wan/reference-to-video",
            "alibaba/happy-wan-prime/reference-to-video",
            "bytedance/seedance-2.5/reference-to-video",
            "meta/muse-video-2.0/reference-to-video",
        ),
        "at_least_one_of",
        ("image_urls", "video_urls", "audio_urls"),
    ),
    (
        "higgs",
        (HAPPY_WAN, "alibaba/happy-wan-prime/image-to-video"),
        "at_least_one_of",
        ("image_url", "end_image_url"),
    ),
    (
        "higgs",
        (
            "minimax/h3/reference-to-video",
            "wan/v2.7/reference-to-video",
            "bytedance/seedance-2.0/reference-to-video",
        ),
        "at_least_one_of",
        ("image_urls", "video_urls"),
    ),
    (
        "runway",
        (RUNWAY_ELEVEN_MUSIC,),
        "exactly_one_of",
        ("promptText", "compositionPlan"),
    ),
    ("runway", (RUNWAY_NANO_BANANA,), "at_least_one_of", ("ratio", "maskUri")),
)
CHOICES = {
    ("fal", HAPPY_WAN): [
        {"rule_kind": "at_least_one_of", "fields": ["start_image_url", "end_image_url"]}
    ],
    ("fal", MESHY_N1): [
        {"rule_kind": "exactly_one_of", "fields": ["image_style_url", "multiview_image_urls"]}
    ],
    **{("openai", f"{name}/edit"): IMAGE_CHOICE for name in GPT_EDIT + DATED_GPT_EDIT},
    **{("litellm", f"{name}/edit"): IMAGE_CHOICE for name in GPT_EDIT},
    **{("topaz", f"topaz/{name}/express"): EXPRESS_CHOICE for name in TOPAZ_EXPRESS},
    **{
        (provider, name): [{"rule_kind": kind, "fields": list(fields)}]
        for provider, models, kind, fields in ADDITIONAL_CHOICES
        for name in models
    },
}
PROVIDERS = {provider.name: provider for provider in default_registry().all()}
OMITTED = object()
EMPTY_VALUES = (OMITTED, None, "", [])
IMAGE_URL = "https://input.test/frame.png"
VIDEO_URL = "https://input.test/clip.mp4"
AUDIO_URL = "https://input.test/clip.wav"
PROMPT = "A bird takes flight."
SINGLE_CHOICES = {
    "start_image_url": IMAGE_URL,
    "end_image_url": IMAGE_URL,
    "image_url": IMAGE_URL,
    "image_urls": [IMAGE_URL],
    "video_url": VIDEO_URL,
    "video_urls": [VIDEO_URL],
    "audio_url": AUDIO_URL,
    "audio_urls": [AUDIO_URL],
    "pdf_url": "https://input.test/document.pdf",
    "history": [{"role": "user", "parts": [{"type": "text", "text": PROMPT}]}],
    "context": [{"type": "text", "text": PROMPT}],
    "image_references": [{"image_url": IMAGE_URL}],
    "video_references": [{"video_url": VIDEO_URL}],
    "reference_image_urls": [IMAGE_URL],
    "reference_video_urls": [VIDEO_URL],
    "reference_audio_urls": [AUDIO_URL],
    "reference_conditions": [{"type": "image", "url": IMAGE_URL}],
    "image_style_url": IMAGE_URL,
    "multiview_image_urls": [IMAGE_URL],
    "keyframes": [IMAGE_URL],
    "prompt": PROMPT,
    "lyrics": "A bird sings.",
    "image_id": "image-1",
    "video_id": "video-1",
    "instrumental_id": "instrumental-1",
    "song_id": "song-1",
    "upload_audio_id": "audio-1",
    "promptText": PROMPT,
    "compositionPlan": {
        "chunks": [{"text": "A bird sings.", "durationMs": 3000, "positiveStyles": ["piano"]}],
    },
    "ratio": "1024:1024",
    "maskUri": IMAGE_URL,
}
ADDITIONAL_FIELDS = {
    (LUMA, "keyframes"): {"keyframe_indexes": [0]},
    (RUNWAY_NANO_BANANA, "maskUri"): {"referenceImages": [{"uri": IMAGE_URL}]},
}
CUSTOM_MISSING_MESSAGES = {
    PIXVERSE: (
        "A visual reference is required. Add an entry to image_references or video_references."
    ),
    H3_MAX: (
        "reference_image_urls, reference_video_urls, reference_audio_urls or reference_conditions "
        "needs a value, because this model generates from references. Write a value in one of them."
    ),
    RUNWAY_NANO_BANANA: (
        "ratio is required without maskUri. Choose a size in ratio or supply a mask in maskUri."
    ),
}


def model_keys():
    for provider, adapter in PROVIDERS.items():
        for model in adapter.models:
            yield provider, model


def advertised_choices(schemas):
    choices = {}
    for key, schema in schemas:
        ui = schema.get("ui", {})
        if "input_choices" in ui:
            choices[key] = ui["input_choices"]
            for choice in choices[key]:
                assert set(choice["fields"]) <= schema["properties"].keys(), key
    return choices


@pytest.mark.req("SP-GEVANNI-232")
def test_parameter_schemas_advertise_the_planned_input_choices():
    """The 58 models advertise the chosen fields in order and other models omit the hint."""
    schemas = (
        ((provider, model), PROVIDERS[provider].model_for(model).parameter_schema())
        for provider, model in model_keys()
    )
    assert advertised_choices(schemas) == CHOICES


@pytest.mark.req("SP-GEVANNI-232")
def test_rest_schemas_advertise_the_planned_input_choices(tmp_path):
    """Stored schemas obtained through REST contain the same hints, limited to the 58 models."""
    test_client = pytest.importorskip("fastapi.testclient").TestClient
    pytest.importorskip("python_multipart")

    def reject_outbound(request):
        pytest.fail(f"Unexpected outbound request: {request.url}")

    with test_client(
        standard_app(tmp_path, transport=httpx.MockTransport(reject_outbound))
    ) as client:
        schemas = {}
        for provider, model in model_keys():
            response = client.get(f"/api/providers/{provider}/schema", params={"model": model})
            assert response.status_code == 200, (provider, model, response.text)
            schemas[provider, model] = response.json()
    assert advertised_choices(schemas.items()) == CHOICES


@pytest.fixture
def choice_job(provider, model, tmp_path):
    fields = CHOICES[provider, model][0]["fields"]
    if provider == "topaz":
        video = tmp_path / "source.mp4"
        video.write_bytes(b"test video")
        required = {
            "output_width": 32,
            "output_height": 24,
            "source_container": "mp4",
            "frame_count": 24,
            "frame_rate": 24,
            "input_width": 32,
            "input_height": 24,
            "duration": 1,
            "source_size": video.stat().st_size,
        }
        values = {
            "source_path": str(video),
            "source_external": {"presigned_url": "https://input.test/source.mp4"},
        }
    elif provider in {"openai", "litellm"}:
        image = tmp_path / "frame.png"
        image.write_bytes(b"\x89PNG\r\n\x1a\n")
        required = {"prompt": "Change the background."}
        values = {"image": str(image), "images": [{"image_url": IMAGE_URL}]}
    else:
        values = {field: SINGLE_CHOICES[field] for field in fields}
        required = {"prompt": PROMPT}
        if model == MESHY_N1:
            required = {"model_url": "https://input.test/model.glb"}
        elif model == RUNWAY_NANO_BANANA:
            required = {"promptText": PROMPT}
        elif model == "mureka/v8/song/extend":
            required = {"lyrics": "A bird sings.", "extend_at": 1}
        elif model == "mureka/v8/song/remix":
            required = {"prompt": PROMPT, "lyrics": "A bird sings."}
        elif model == "mureka/v8/generate/track":
            required = {"prompt": PROMPT, "generate_type": "Vocals"}
        elif {"prompt", "promptText", "image_id"} & set(fields) or model.startswith(
            "bytedance/seedance-2."
        ):
            required = {}

    def validate(inputs):
        job = Job.from_mapping(
            {"app_id": model, "parameters": required | inputs}, base_dir=tmp_path
        )
        return PROVIDERS[provider].validate(job)

    return validate, values


def assert_field_errors(error, fields, message, rule_kind):
    issues = validation_error(error).issues
    assert [(issue.location, issue.message, issue.rule_kind) for issue in issues] == [
        ((field,), message, rule_kind) for field in fields
    ]


def empty_choice_values(count):
    if count <= 4:
        yield from product(EMPTY_VALUES, repeat=count)
        return
    # Vary each field against every uniform background of empty values.
    for background in EMPTY_VALUES:
        yield (background,) * count
        for index in range(count):
            for value in EMPTY_VALUES:
                if value is not background:
                    yield (background,) * index + (value,) + (background,) * (count - index - 1)


def exclusive_choice_message(fields):
    left, right = fields
    return (
        f"Exactly one of {left} and {right} must have a value. "
        "Write a value in one of them and leave the others empty."
    )


@pytest.mark.req("SP-GEVANNI-232")
@pytest.mark.parametrize(("provider", "model"), CHOICES)
def test_job_rejects_empty_choices_and_reports_the_missing_fields(provider, model, choice_job):
    """Empty choices fail, and omitted choices keep their field diagnostics."""
    validate, choices = choice_job
    rule_kind = CHOICES[provider, model][0]["rule_kind"]
    for values in empty_choice_values(len(choices)):
        inputs = {
            field: value
            for field, value in zip(choices, values, strict=True)
            if value is not OMITTED
        }
        with pytest.raises(ValidationError) as caught:
            validate(inputs)
        if not inputs:
            if model in CUSTOM_MISSING_MESSAGES:
                assert_field_errors(caught.value, choices, CUSTOM_MISSING_MESSAGES[model], None)
            elif rule_kind == "exactly_one_of":
                assert_field_errors(
                    caught.value, choices, exclusive_choice_message(choices), rule_kind
                )
            else:
                *first, last = choices
                names = (
                    " or ".join(choices) if len(first) == 1 else f"{', '.join(first)}, or {last}"
                )
                message = f"{names} is required. Write a value in one of them."
                assert_field_errors(caught.value, choices, message, rule_kind)


@pytest.mark.req("SP-GEVANNI-232")
@pytest.mark.parametrize(("provider", "model"), CHOICES)
def test_job_accepts_each_choice_and_rejects_two_exclusive_choices(provider, model, choice_job):
    """Every single choice passes and exclusive pairs keep rejecting two values."""
    validate, choices = choice_job
    for field, value in choices.items():
        inputs = {field: value} | ADDITIONAL_FIELDS.get((model, field), {})
        assert field in validate(inputs).model_fields_set
    rule_kind = CHOICES[provider, model][0]["rule_kind"]
    if rule_kind == "exactly_one_of":
        with pytest.raises(ValidationError) as caught:
            validate(choices)
        if model == RUNWAY_ELEVEN_MUSIC:
            assert_field_errors(
                caught.value,
                ("compositionPlan", "promptText"),
                "compositionPlan cannot be combined with promptText. "
                "To use compositionPlan, leave promptText empty. "
                "For prompt-based generation, leave compositionPlan empty and provide promptText.",
                None,
            )
        else:
            assert_field_errors(caught.value, choices, exclusive_choice_message(choices), rule_kind)
