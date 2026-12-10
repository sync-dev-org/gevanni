"""The fields fal models write on several lines, for fal model tests (SP-GEVANNI-162)."""

import json
from pathlib import Path

# `models`: the fields fal.ai's model pages mark with `ui.field: "textarea"`, collected from the
# public pages by scripts/collect_fal_ui_metadata.py. A page that could not be read records a
# failure, no fields. `author_selected`: the one list of the fields fal.ai's pages show on one line
# that gevanni's author marks because they hold sentences or paragraphs, by gevanni's field names.
COLLECTED = json.loads((Path(__file__).parent / "fixtures/fal_ui_textarea.json").read_text())


def fields(schema):
    """Every field of the schema: top-level names, and `Definition.name` for nested objects."""
    yield from schema.get("properties", {}).items()
    for definition, nested in schema.get("$defs", {}).items():
        for name, field in nested.get("properties", {}).items():
            yield f"{definition}.{name}", field


def free_text(field, definitions):
    """Whether a field takes one string of free text: no list, object, choice or constant."""

    def resolve(option):
        return definitions[option["$ref"].rsplit("/", 1)[-1]] if "$ref" in option else option

    options = [resolve(option) for option in field.get("anyOf", [field])]
    values = [option for option in options if option.get("type") != "null"]
    return (
        bool(values)
        and all(option.get("type") == "string" for option in values)
        and not any("enum" in option or "const" in option for option in [field, *values])
    )


def fal_name_rule(schema):
    """The fields fal.ai's model page writes on several lines by name: `prompt` and `*prompt`.

    The rule covers fields of nested objects and list items too. Source: KB
    fal-playground-text-widgets (fal.ai's docs and public client bundle, 2026-12-09).
    """
    definitions = schema.get("$defs", {})
    return {
        name
        for name, field in fields(schema)
        if name.rsplit(".", 1)[-1].endswith("prompt") and free_text(field, definitions)
    }


def fal_ai_multi_line(schema, model_id):
    """The fields fal.ai's model page writes on several lines: the name rule and its marks."""
    return fal_name_rule(schema) | set(COLLECTED["models"].get(model_id, []))


def fal_multi_line(schema, model_id):
    """The fields a fal model marks textarea: fal.ai's, plus the sentences gevanni's author adds."""
    return fal_ai_multi_line(schema, model_id) | set(COLLECTED["author_selected"].get(model_id, []))
