"""The REST schema marks the string fields written on several lines with ui.field (server)."""

import httpx
import pytest
from fal_ui_support import COLLECTED, fal_ai_multi_line, fal_multi_line, fields, free_text
from server_fixtures import standard_app

from gevanni.core import default_registry

TestClient = pytest.importorskip("fastapi.testclient").TestClient
pytest.importorskip("python_multipart")

REGISTRY = {provider.name: provider for provider in default_registry().all()}


@pytest.fixture(scope="module")
def schema_service(tmp_path_factory):
    def no_requests(request):
        pytest.fail("Reading a model schema must not call a provider")

    app = standard_app(tmp_path_factory.mktemp("store"), transport=httpx.MockTransport(no_requests))
    with TestClient(app) as client:
        yield client


def rest_schema(client, provider, model):
    response = client.get(f"/api/providers/{provider}/schema", params={"model": model})
    assert response.status_code == 200
    return response.json()


def textarea_fields(schema):
    return {
        name for name, field in fields(schema) if field.get("ui", {}).get("field") == "textarea"
    }


@pytest.mark.req("SP-GEVANNI-162")
@pytest.mark.parametrize(
    ("model", "field"),
    [
        ("fal-ai/gemini-tts", "prompt"),
        ("fal-ai/gemini-tts", "style_instructions"),
        ("mureka/v8/generate/song", "lyrics"),
        ("heygen/heygen-voice", "text"),
    ],
)
def test_fal_prompts_and_the_sentences_fal_ai_shows_on_one_line_are_multi_line(
    schema_service, model, field
):
    """A fal prompt is multi-line as on fal.ai; so are style instructions, lyrics and text to speak.

    fal.ai's pages show the last three on one line; gevanni's author marks them, as they hold
    sentences or paragraphs.
    """
    properties = rest_schema(schema_service, "fal", model)["properties"]
    assert properties[field].get("ui", {}).get("field") == "textarea"


@pytest.mark.req("SP-GEVANNI-162")
def test_a_field_marked_important_and_multi_line_carries_both_in_one_ui_object(schema_service):
    """Happy Horse's prompt is shown first (SP-GEVANNI-161) and written on several lines."""
    properties = rest_schema(schema_service, "fal", "alibaba/happy-horse/text-to-video")[
        "properties"
    ]
    assert properties["prompt"]["ui"] == {"important": True, "field": "textarea"}


@pytest.mark.req("SP-GEVANNI-162")
def test_the_collection_covers_every_fal_model_with_input_fields_only():
    """Every fal model was read or recorded as a failure; fal marked no field of a nested type."""
    assert (
        COLLECTED["models"].keys() | COLLECTED["failures"].keys() == REGISTRY["fal"].models.keys()
    )
    assert not COLLECTED["models"].keys() & COLLECTED["failures"].keys()
    nested = {
        model: names for model, names in COLLECTED["models"].items() if any("." in n for n in names)
    }
    # fal names its nested types unlike gevanni's $defs, so a nested mark would need mapping here.
    assert nested == {}


@pytest.mark.req("SP-GEVANNI-162")
def test_gevanni_adds_only_free_text_fields_fal_ai_shows_on_one_line():
    """The author's additions are free-text fields of fal models that fal.ai shows on one line.

    A field fal.ai already writes on several lines, a list, a choice or an unknown name is not
    an addition.
    """
    fal = REGISTRY["fal"].models
    assert COLLECTED["author_selected"].keys() <= fal.keys()
    misplaced = {}
    for model_id, names in COLLECTED["author_selected"].items():
        schema = fal[model_id].model_json_schema()
        definitions = schema.get("$defs", {})
        one_line = {
            name for name, field in fields(schema) if free_text(field, definitions)
        } - fal_ai_multi_line(schema, model_id)
        if set(names) - one_line:
            misplaced[model_id] = sorted(set(names) - one_line)
    assert misplaced == {}


@pytest.mark.req("SP-GEVANNI-162")
def test_every_fal_model_marks_fal_ai_multi_line_fields_and_the_authors_additions():
    """Each fal model marks what fal.ai writes on several lines, plus the author's sentence fields.

    fal.ai writes `prompt`, names ending in it and the fields its page marks on several lines.
    """
    differences = {}
    for model_id, model in REGISTRY["fal"].models.items():
        schema = model.model_json_schema()
        expected = fal_multi_line(schema, model_id)
        actual = textarea_fields(schema)
        if expected != actual:
            differences[model_id] = {"expected": sorted(expected), "actual": sorted(actual)}
    assert differences == {}


GOOGLE_IMAGES = dict.fromkeys(
    (
        "gemini-nano-banana-2.1",
        "gemini-nano-banana-3",
        "gemini-3-pro-image",
        "gemini-3.1-flash-image",
        "gemini-3.1-flash-lite-image",
        "gemini-2.5-flash-image",
    ),
    {"prompt", "system_instruction"},
)
GOOGLE = {
    **GOOGLE_IMAGES,
    "gemini-omni-1.2-flash": {"prompt"},
    **dict.fromkeys(
        ("gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts"),
        {"prompt", "style", "TTSTurn.text", "TTSTurn.style"},
    ),
    "lyria-3-pro-preview": {"prompt"},
    "lyria-3-clip-preview": {"prompt"},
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
LITELLM_IMAGES = (
    "gemini-nano-banana-2.1",
    "gemini-nano-banana-3",
    "gemini-3-pro-image",
    "gemini-3.1-flash-lite-image",
    "gpt-image-2.6-sunburst",
    "gpt-image-2.6-flare",
    "gpt-image-2.5-sunburst",
    "gpt-image-2.5-flare",
    "gpt-image-2",
)
TOPAZ_VIDEO = (
    "topaz/proteus",
    "topaz/starlight-precise-2.5",
    "topaz/starlight-precise-2.6",
    "topaz/starlight-2.7",
    "topaz/starlight-fast-2",
    "topaz/starlight-fast-3",
    "topaz/starlight-hq",
    "topaz/starlight-mini",
    "topaz/starlight-sharp",
    "topaz/hyperion-3-hdr",
)
# The author's choice for the other providers (SP-GEVANNI-162): prompts, system instructions, text
# to read aloud, style text, text input to a text model and a decision question's instructions.
EXPECTED_TEXTAREA = {
    "gemini": {**GOOGLE, "lyria-3.5": {"prompt"}, "lyria-4": {"prompt"}},
    "vertex-ai": {**GOOGLE, "lyria-002": {"prompt", "negative_prompt"}},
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
            ),
            {"input"},
        ),
        "gpt-6-luna": {
            "input",
            "PredicateQuestion.instructions",
            "ChoiceQuestion.instructions",
            "ScoreQuestion.instructions",
        },
        "gpt-transcribe": set(),
        **dict.fromkeys(OPENAI_IMAGES, {"prompt"}),
        **dict.fromkeys((model + "/edit" for model in OPENAI_IMAGES), {"prompt"}),
    },
    "litellm": {
        **dict.fromkeys(LITELLM_IMAGES, {"prompt"}),
        **dict.fromkeys((model + "/edit" for model in LITELLM_IMAGES), {"prompt"}),
        "gemini-omni-1.2-flash": {"prompt"},
    },
    "topaz": {
        **dict.fromkeys(
            ("topaz/bloom-2", "topaz/bloom-creative", "topaz/bloom-realism"), {"prompt"}
        ),
        **dict.fromkeys(("topaz/astra-2", "topaz/astra-2/express"), {"prompt"}),
        **dict.fromkeys(("topaz/wonder-4", "topaz/standard-2"), set()),
        **dict.fromkeys(TOPAZ_VIDEO, set()),
        **dict.fromkeys((model + "/express" for model in TOPAZ_VIDEO), set()),
    },
}


@pytest.mark.req("SP-GEVANNI-162")
@pytest.mark.parametrize(
    ("provider", "model"),
    [
        pytest.param(provider, model, id=f"{provider}:{model}")
        for provider in EXPECTED_TEXTAREA
        for model in REGISTRY[provider].models
    ],
)
def test_other_providers_write_sentences_and_paragraphs_on_several_lines(
    schema_service, provider, model
):
    """Prompts, instructions, styles and text to read are multi-line; each model has a row."""
    assert (
        textarea_fields(rest_schema(schema_service, provider, model))
        == (EXPECTED_TEXTAREA[provider][model])
    )
