"""Input choice hints in parameter schemas and the job validation they describe."""

from itertools import product

import httpx
import pytest
from pydantic import ValidationError
from server_fixtures import standard_app

from gevanni.core import Job, default_registry, validation_error

HAPPY_WAN = "alibaba/happy-wan/image-to-video"
MESHY_N1 = "meshy/n1/retexture"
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
}
PROVIDERS = {provider.name: provider for provider in default_registry().all()}
OMITTED = object()
EMPTY_VALUES = (OMITTED, None, "", [])
IMAGE_URL = "https://input.test/frame.png"
MESHY_MESSAGE = (
    "Exactly one of image_style_url and multiview_image_urls must have a value. "
    "Write a value in one of them and leave the others empty."
)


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
    """The 24 models advertise the chosen fields in order and other models omit the hint."""
    schemas = (
        ((provider, model), PROVIDERS[provider].model_for(model).parameter_schema())
        for provider, model in model_keys()
    )
    assert advertised_choices(schemas) == CHOICES


@pytest.mark.req("SP-GEVANNI-232")
def test_rest_schemas_advertise_the_planned_input_choices(tmp_path):
    """Stored schemas obtained through REST contain the same hints, limited to the 24 models."""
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
        values = (str(video), {"presigned_url": "https://input.test/source.mp4"})
    elif model == MESHY_N1:
        required = {"model_url": "https://input.test/model.glb"}
        values = (IMAGE_URL, [IMAGE_URL])
    elif provider == "fal":
        required = {"prompt": "A bird takes flight."}
        values = (IMAGE_URL, IMAGE_URL)
    else:
        image = tmp_path / "frame.png"
        image.write_bytes(b"\x89PNG\r\n\x1a\n")
        required = {"prompt": "Change the background."}
        values = (str(image), [{"image_url": IMAGE_URL}])

    def validate(inputs):
        job = Job.from_mapping(
            {"app_id": model, "parameters": required | inputs}, base_dir=tmp_path
        )
        return PROVIDERS[provider].validate(job)

    fields = CHOICES[provider, model][0]["fields"]
    return validate, dict(zip(fields, values, strict=True))


def assert_field_errors(error, fields, message):
    issues = validation_error(error).issues
    assert [(issue.location, issue.message) for issue in issues] == [
        ((field,), message) for field in fields
    ]


@pytest.mark.req("SP-GEVANNI-232")
@pytest.mark.parametrize(("provider", "model"), CHOICES)
def test_job_rejects_empty_choices_and_reports_the_missing_fields(provider, model, choice_job):
    """Every combination of empty choices fails, and omitted choices keep their diagnostics."""
    validate, choices = choice_job
    for values in product(EMPTY_VALUES, repeat=len(choices)):
        inputs = {
            field: value
            for field, value in zip(choices, values, strict=True)
            if value is not OMITTED
        }
        with pytest.raises(ValidationError) as caught:
            validate(inputs)
        if not inputs:
            left, right = choices
            message = f"{left} or {right} is required. Write a value in one of them."
            assert_field_errors(
                caught.value, choices, MESHY_MESSAGE if model == MESHY_N1 else message
            )


@pytest.mark.req("SP-GEVANNI-232")
@pytest.mark.parametrize(("provider", "model"), CHOICES)
def test_job_accepts_either_choice_and_rejects_both_for_meshy(provider, model, choice_job):
    """Each single choice passes; Meshy N1 still rejects both and reports the same fields."""
    validate, choices = choice_job
    for field, value in choices.items():
        assert field in validate({field: value}).model_fields_set
    if model == MESHY_N1:
        with pytest.raises(ValidationError) as caught:
            validate(choices)
        assert_field_errors(caught.value, choices, MESHY_MESSAGE)
