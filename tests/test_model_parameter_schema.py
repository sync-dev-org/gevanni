"""Parameter schema for provider models (core)."""

from typing import Any, ClassVar

import pytest
from pydantic import Field, TypeAdapter

from gevanni.core import Model


class _SeededModel(Model):
    seed_field: ClassVar[str | None] = "random_seed"

    random_seed: int | None = Field(default=None, json_schema_extra={"ui": {"important": True}})
    seed: int | None = None


class _AdapterSchemaModel(_SeededModel):
    @classmethod
    def model_json_schema(cls, *args, **kwargs):
        schema = TypeAdapter(cls).json_schema(*args, **kwargs)
        schema["title"] = "Custom schema"
        return schema


class _DirectSchemaModel(_SeededModel):
    schema: ClassVar[dict[str, Any]] = {
        "type": "object",
        "title": "Direct schema",
        "properties": {
            "random_seed": {"type": ["integer", "null"], "ui": {"important": True}},
            "seed": {"type": ["integer", "null"]},
        },
    }

    @classmethod
    def model_json_schema(cls, **kwargs):
        return cls.schema


class _UnseededModel(_SeededModel):
    seed_field: ClassVar[str | None] = None


class _OmittedSeedSchemaModel(_SeededModel):
    @classmethod
    def model_json_schema(cls, **kwargs):
        return {"type": "object", "properties": {"seed": {"type": ["integer", "null"]}}}


@pytest.mark.req("SP-GEVANNI-167")
@pytest.mark.parametrize(
    ("model", "title"),
    [
        (_SeededModel, "_SeededModel"),
        (_DirectSchemaModel, "Direct schema"),
        (_AdapterSchemaModel, "Custom schema"),
    ],
)
def test_parameter_schema_marks_only_the_declared_seed(model, title):
    """The parameter schema adds the seed mark and preserves the model's schema metadata."""
    schema = model.parameter_schema()
    assert schema["title"] == title
    assert schema["properties"]["random_seed"]["ui"] == {"important": True, "seed": True}
    assert "seed" not in schema["properties"]["seed"].get("ui", {})
    assert model.model_json_schema()["properties"]["random_seed"]["ui"] == {"important": True}


@pytest.mark.req("SP-GEVANNI-167")
@pytest.mark.parametrize("model", [_UnseededModel, _OmittedSeedSchemaModel])
def test_parameter_schema_leaves_fields_unmarked_when_no_seed_field_is_exposed(model):
    """An absent seed declaration or schema property leaves all fields unmarked."""
    schema = model.parameter_schema()
    assert schema == model.model_json_schema()
    assert all("seed" not in field.get("ui", {}) for field in schema["properties"].values())
