"""The REST schema marks the field each model declares as its seed with ui.seed (server)."""

from typing import ClassVar

import httpx
import pytest
from server_fixtures import standard_app
from test_server_jobs import ServiceProvider

from gevanni.core import Model, default_registry

TestClient = pytest.importorskip("fastapi.testclient").TestClient
pytest.importorskip("python_multipart")

PROVIDERS = list(default_registry().all())


class _CustomSchemaModel(Model):
    app_id = "custom"
    seed_field: ClassVar[str | None] = "random_seed"

    random_seed: int | None = None

    @classmethod
    def model_json_schema(cls, **kwargs):
        return {
            "type": "object",
            "properties": {
                "random_seed": {"type": ["integer", "null"], "ui": {"important": True}},
            },
        }


class _CustomSchemaProvider(ServiceProvider):
    name = "custom-schema"
    models = {_CustomSchemaModel.app_id: _CustomSchemaModel}


def no_requests(request):
    pytest.fail("Reading a model schema must not call a provider")


@pytest.fixture(scope="module")
def schema_service(tmp_path_factory):
    app = standard_app(tmp_path_factory.mktemp("store"), transport=httpx.MockTransport(no_requests))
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


@pytest.mark.req("SP-GEVANNI-167")
def test_rest_marks_the_seed_in_a_registered_models_custom_schema(tmp_path):
    """REST includes the seed mark when a registered model supplies a schema dictionary."""
    app = standard_app(
        tmp_path, providers=(_CustomSchemaProvider,), transport=httpx.MockTransport(no_requests)
    )
    with TestClient(app) as client:
        schema = rest_schema(client, _CustomSchemaProvider.name, _CustomSchemaModel.app_id)
    assert seed_marks(schema) == {"random_seed"}
    assert schema["properties"]["random_seed"]["ui"] == {"important": True, "seed": True}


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

    A field named seed that the model does not declare stays unmarked. The REST endpoint returns
    the complete schema supplied by the model.
    """
    mismatches = {}
    for model in provider.models:
        declared = provider.model_for(model)
        schema = rest_schema(schema_service, provider.name, model)
        expected = {declared.seed_field} if declared.seed_field is not None else set()
        branches = schema.get("oneOf") or schema.get("anyOf") or [schema]
        marked_fields = set()
        for number, branch in enumerate(branches, start=1):
            properties = branch["properties"]
            marks = seed_marks(branch)
            marked_fields.update(marks)
            if marks != expected.intersection(properties) or any(
                properties[name]["ui"]["seed"] is not True for name in marks
            ):
                mismatches[model, number] = sorted(marks)
        if expected - marked_fields:
            mismatches[model] = f"Missing seed mark for {declared.seed_field}"
        if schema != declared.parameter_schema():
            mismatches[model] = "REST schema differs from the model schema"
    assert mismatches == {}
