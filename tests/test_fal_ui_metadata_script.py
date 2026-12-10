"""Developer metadata collection uses public HTML, without submitting generations."""

import json
import runpy
from pathlib import Path

import httpx
import pytest


@pytest.fixture
def collector():
    return runpy.run_path(str(Path(__file__).parents[1] / "scripts" / "collect_fal_ui_metadata.py"))


def page(properties):
    payload = "1:" + json.dumps({"inputTypeMetadata": {"properties": properties}})
    # Flight text can be split inside a JSON key, across multiple script elements.
    middle = payload.index("properties") + 4
    return (
        "<html>"
        + "".join(
            f"<script>self.__next_f.push({json.dumps([1, text])})</script>"
            for text in (payload[:middle], payload[middle:])
        )
        + "</html>"
    )


@pytest.mark.req("SP-GEVANNI-161")
def test_collects_only_input_field_importance_from_split_flight_data(collector):
    """Script data preserves true, false and absent flags, ignoring visible form text."""
    properties = {
        "prompt": {"type": "string", "ui": {}},
        "voice": {"type": "string", "ui": {"important": True}},
        "seed": {"type": "integer", "ui": {"important": False}},
    }
    html = '<div>"inputTypeMetadata":{"properties":{"wrong":{"ui":{"important":true}}}}</div>'
    assert collector["extract_metadata"](html + page(properties)) == {
        "prompt": False,
        "voice": True,
        "seed": False,
    }


@pytest.mark.req("SP-GEVANNI-161")
def test_valid_metadata_with_no_important_fields_is_a_success(collector):
    """A model with no important flags is distinct from a missing metadata response."""
    assert collector["extract_metadata"](page({"prompt": {"type": "string"}})) == {"prompt": False}


@pytest.mark.req("SP-GEVANNI-161")
@pytest.mark.parametrize("html", ["<html>Loading</html>", page({}), page({"prompt": None})])
def test_incomplete_input_metadata_is_reported_as_a_failure(collector, html):
    """Missing or incomplete field metadata cannot replace previously collected values."""
    with pytest.raises(ValueError, match="inputTypeMetadata"):
        collector["extract_metadata"](html)


@pytest.mark.req("SP-GEVANNI-161")
def test_retries_incomplete_html_and_keeps_failed_models_out_of_updates(collector):
    """A valid retry updates its model; HTTP and extraction failures retain prior values."""
    calls = []

    def respond(request):
        calls.append(request)
        assert request.method == "GET"
        assert request.url.host == "fal.ai"
        assert request.url.path.startswith("/models/")
        if request.url.path.endswith("retry"):
            text = page({"voice": {"ui": {"important": True}}})
            return httpx.Response(200, text="Loading" if len(calls) == 1 else text)
        if request.url.path.endswith("empty"):
            return httpx.Response(200, text=page({"prompt": {}}))
        if request.url.path.endswith("missing"):
            return httpx.Response(404)
        return httpx.Response(200, text="Loading")

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        result = collector["collect_metadata"](
            ["test/retry", "test/empty", "test/missing", "test/incomplete"],
            client=client,
            workers=1,
            attempts=2,
        )
    assert result["models"] == {"test/retry": {"voice": True}, "test/empty": {"prompt": False}}
    assert set(result["failures"]) == {"test/missing", "test/incomplete"}
    assert "404" in result["failures"]["test/missing"]
    assert "inputTypeMetadata" in result["failures"]["test/incomplete"]
    previous = {"test/missing": {"voice": True}, "test/incomplete": {"seed": True}}
    updated = previous | result["models"]
    assert all(updated[model] == value for model, value in previous.items())


@pytest.mark.req("SP-GEVANNI-161")
def test_enumerates_registered_fal_models_through_the_public_catalog(collector):
    """Collection covers exactly the registered fal models through the core interface."""
    from gevanni.core import default_registry

    expected = next(provider for provider in default_registry().all() if provider.name == "fal")
    assert collector["model_ids"]() == sorted(expected.models)


def typed_page(properties, types):
    """A page whose metadata also lists the types its input fields refer to, as fal.ai's do."""
    payload = "1:" + json.dumps(
        {"metadata": {"types": types}, "inputTypeMetadata": {"properties": properties}}
    )
    middle = payload.index("properties") + 4
    return "".join(
        f"<script>self.__next_f.push({json.dumps([1, text])})</script>"
        for text in (payload[:middle], payload[middle:])
    )


SHOTS = {"kind": "list", "elementType": {"kind": "type", "name": "Shot"}}


@pytest.mark.req("SP-GEVANNI-162")
def test_collects_the_input_fields_and_nested_fields_fal_marks_textarea(collector):
    """Only `ui.field: "textarea"` counts, in the input and the types it refers to."""
    properties = {
        "prompt": {"type": "string", "ui": {}},
        "notes": {"type": "string", "ui": {"field": "textarea"}},
        "mode": {"type": "string", "ui": {"field": "presets", "important": True}},
        "shots": {"type": SHOTS, "ui": {}},
    }
    types = {
        "Shot": {"properties": {"prompt": {"ui": {}}, "caption": {"ui": {"field": "textarea"}}}},
        "Output": {"properties": {"text": {"ui": {"field": "textarea"}}}},
    }
    assert collector["extract_textarea"](typed_page(properties, types)) == ["Shot.caption", "notes"]


@pytest.mark.req("SP-GEVANNI-162")
def test_a_referred_type_missing_from_the_page_is_a_failure(collector):
    """Fields of a type the page does not describe are not guessed as one line."""
    with pytest.raises(ValueError, match="Shot"):
        collector["extract_textarea"](typed_page({"shots": {"type": SHOTS, "ui": {}}}, {}))


@pytest.mark.req("SP-GEVANNI-162")
def test_collection_returns_textarea_fields_of_the_models_it_read(collector):
    """Each model read records its textarea fields, and a failed page records no value."""

    def respond(request):
        if request.url.path.endswith("missing"):
            return httpx.Response(404)
        return httpx.Response(200, text=typed_page({"notes": {"ui": {"field": "textarea"}}}, {}))

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        result = collector["collect_metadata"](
            ["test/read", "test/missing"], client=client, workers=1, attempts=1
        )
    assert result["textarea"] == {"test/read": ["notes"]}
    assert result["models"] == {"test/read": {"notes": False}}
    assert set(result["failures"]) == {"test/missing"}
