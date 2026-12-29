"""REST publishes the input contracts fal documents for the adopted models."""

import json
from pathlib import Path

import pytest
from server_fixtures import standard_app

TestClient = pytest.importorskip("fastapi.testclient").TestClient

OPENAPI = json.loads(
    (Path(__file__).parent / "fixtures/fal/flux-muse-meshy-elevenlabs-openapi.json").read_text(
        encoding="utf-8"
    )
)
VISUAL_OPENAPI = json.loads(
    (Path(__file__).parent / "fixtures/fal/visual-models-2026-12-29-openapi.json").read_text(
        encoding="utf-8"
    )
)


def contract(schema, definitions):
    """Compare fields and their constraints without depending on generated titles or UI metadata."""
    result = {
        key: schema[key]
        for key in (
            "type",
            "enum",
            "const",
            "default",
            "minimum",
            "maximum",
            "exclusiveMinimum",
            "minLength",
            "maxLength",
            "pattern",
            "minItems",
            "maxItems",
            "deprecated",
        )
        if key in schema
    }
    if "$ref" in schema:
        result.update(contract(definitions[schema["$ref"].removeprefix("#/$defs/")], definitions))
    if "const" in result:
        result.pop("enum", None)
    if result.get("default", False) is None:
        result.pop("default")
    if "anyOf" in schema:
        # gevanni adds stored file references to fal's URL fields.
        branches = [
            contract(child, definitions)
            for child in schema["anyOf"]
            if child.get("properties", {}).keys() != {"digest", "filename", "mime_type"}
        ]
        if len(branches) == 1:
            result.update(branches[0])
        else:
            result["anyOf"] = sorted(branches, key=repr)
    if "items" in schema:
        result["items"] = contract(schema["items"], definitions)
    if "properties" in schema:
        result["properties"] = {
            name: contract(field, definitions)
            for name, field in sorted(schema["properties"].items())
        }
    if "required" in schema:
        result["required"] = sorted(schema["required"])
    return result


@pytest.fixture(scope="module")
def service(tmp_path_factory):
    with TestClient(standard_app(tmp_path_factory.mktemp("fal-schemas"))) as client:
        yield client


@pytest.mark.req("SP-GEVANNI-222")
@pytest.mark.parametrize("app_id", OPENAPI["models"])
def test_fal_model_schema_matches_public_openapi(service, app_id):
    """Each adopted endpoint exposes its input fields, types, constraints and defaults."""
    response = service.get("/api/providers/fal/schema", params={"model": app_id})
    assert response.status_code == 200, response.json()
    schema = response.json()
    expected = contract(OPENAPI["models"][app_id], OPENAPI["definitions"])
    if app_id == "meshy/v7.5/multi-image-to-3d":
        # fal documents that at least one image is required; extra views are truncated upstream.
        expected["properties"]["image_urls"]["minItems"] = 1
    assert contract(schema, schema.get("$defs", {})) == expected


@pytest.mark.req("SP-GEVANNI-167")
@pytest.mark.parametrize("app_id", OPENAPI["models"])
def test_new_fal_model_schema_marks_only_the_declared_seed(service, app_id):
    """Only the ElevenLabs seed fields carry the automatic seed marker, as the JSON value true."""
    response = service.get("/api/providers/fal/schema", params={"model": app_id})
    assert response.status_code == 200, response.json()
    fields = response.json()["properties"]
    seeded = {
        "elevenlabs/tts/eleven-v4",
        "elevenlabs/tts/eleven-v4-turbo",
        "elevenlabs/music/v2.5",
    }
    marked = {
        name: field["ui"]["seed"] for name, field in fields.items() if "seed" in field.get("ui", {})
    }
    assert set(marked) == ({"seed"} if app_id in seeded else set())
    assert all(value is True for value in marked.values())


@pytest.mark.req("SP-GEVANNI-64")
@pytest.mark.parametrize(
    "app_id",
    [
        pytest.param(
            model,
            marks=pytest.mark.req(
                "SP-GEVANNI-225" if model.startswith("kling/") else "SP-GEVANNI-222"
            ),
        )
        for model in VISUAL_OPENAPI["models"]
    ],
)
def test_visual_model_schema_matches_public_openapi(service, app_id):
    """REST exposes the input contract documented in fal's OpenAPI on 2026-12-29."""
    response = service.get("/api/providers/fal/schema", params={"model": app_id})
    assert response.status_code == 200, response.json()
    schema = response.json()
    expected = contract(VISUAL_OPENAPI["models"][app_id], {})
    if app_id == "bytedance/seedance-2.6/flash/reference-to-video":
        for name, maximum in {"image_urls": 10, "video_urls": 5, "audio_urls": 5}.items():
            expected["properties"][name]["maxItems"] = maximum
    assert contract(schema, schema.get("$defs", {})) == expected


@pytest.mark.req("SP-GEVANNI-167")
@pytest.mark.parametrize("app_id", VISUAL_OPENAPI["models"])
def test_visual_model_schema_marks_only_the_effective_seed(service, app_id):
    """REST identifies the one seed used for reproducibility when the model declares one."""
    response = service.get("/api/providers/fal/schema", params={"model": app_id})
    assert response.status_code == 200, response.json()
    marked = {
        name: field["ui"]["seed"]
        for name, field in response.json()["properties"].items()
        if "seed" in field.get("ui", {})
    }
    if app_id.startswith("tripo3d/"):
        assert marked == {"model_seed": True}
    elif app_id == "bytedance/seedance-2.6/flash/reference-to-video":
        assert marked == {"seed": True}
    else:
        assert marked == {}
