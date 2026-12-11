"""The REST schema marks the field each model declares as its seed with ui.seed (server)."""

import copy

import httpx
import pytest

from gevanni.core import default_registry
from gevanni.server import create_app

TestClient = pytest.importorskip("fastapi.testclient").TestClient
pytest.importorskip("python_multipart")

PROVIDERS = list(default_registry().all())


@pytest.fixture(scope="module")
def schema_service(tmp_path_factory):
    def no_requests(request):
        pytest.fail("Reading a model schema must not call a provider")

    app = create_app(tmp_path_factory.mktemp("store"), transport=httpx.MockTransport(no_requests))
    with TestClient(app) as client:
        yield client


def rest_schema(client, provider, model):
    response = client.get(f"/api/providers/{provider}/schema", params={"model": model})
    assert response.status_code == 200
    return response.json()


def seed_marks(schema):
    return {
        name
        for name, field in schema["properties"].items()
        if isinstance(field, dict) and "seed" in field.get("ui", {})
    }


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.req("SP-GEVANNI-64")
@pytest.mark.parametrize("provider", PROVIDERS, ids=lambda provider: provider.name)
def test_declared_seeds_are_optional_without_a_fixed_default(schema_service, provider):
    """Every declared seed can be omitted and advertises no fixed value in the REST schema."""
    mismatches = {}
    for model in provider.models:
        declared = provider.model_for(model)
        if declared.seed_field is None:
            continue
        schema = rest_schema(schema_service, provider.name, model)
        field = schema["properties"][declared.seed_field]
        if field.get("default") is not None or declared.seed_field in schema.get("required", []):
            mismatches[model] = field
    assert mismatches == {}


@pytest.mark.req("SP-GEVANNI-167")
@pytest.mark.parametrize("provider", PROVIDERS, ids=lambda provider: provider.name)
def test_only_the_field_a_model_declares_as_its_seed_carries_ui_seed(schema_service, provider):
    """The declared seed field carries ui.seed true, and no other field does.

    A field named seed that the model does not declare stays unmarked. The rest of the schema is
    the model's own parameter schema, unchanged.
    """
    mismatches = {}
    for model in provider.models:
        declared = provider.model_for(model)
        schema = rest_schema(schema_service, provider.name, model)
        expected = {declared.seed_field} if declared.seed_field is not None else set()
        marks = seed_marks(schema)
        if marks != expected or any(
            schema["properties"][name]["ui"]["seed"] is not True for name in marks
        ):
            mismatches[model] = sorted(marks)
            continue
        unmarked = copy.deepcopy(schema)
        for name in marks:
            ui = unmarked["properties"][name].pop("ui")
            del ui["seed"]
            if ui:
                unmarked["properties"][name]["ui"] = ui
        if unmarked != declared.model_json_schema():
            mismatches[model] = "schema differs beyond ui.seed"
    assert mismatches == {}
