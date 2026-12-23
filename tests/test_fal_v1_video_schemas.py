"""Public schemas for fal video models added in v1.0.0 and v1.2.0."""

import json
from copy import deepcopy
from pathlib import Path

import httpx
import pytest
from pydantic import TypeAdapter
from server_fixtures import standard_app

from gevanni.core import InputFile

SNAPSHOT = Path(__file__).with_name("fixtures") / "fal" / "video-v1-openapi.json"
OPENAPI = json.loads(SNAPSHOT.read_text(encoding="utf-8"))["models"]
KLING_PREVIEW = json.loads(
    SNAPSHOT.with_name("kling-v45-preview-openapi.json").read_text(encoding="utf-8")
)["models"]
ANNOTATIONS = {"additionalProperties", "description", "title", "ui", "examples"}
UPLOAD_FIELDS = set(TypeAdapter(InputFile).json_schema()["required"])

# These limits are given in the respective OpenAPI field descriptions.
DESCRIBED_LIMITS = {
    "bytedance/seedance-2.6/reference-to-video": {
        "image_urls": ("maxItems", 30),
        "video_urls": ("maxItems", 10),
        "audio_urls": ("maxItems", 10),
    },
    **{
        f"pixverse/v7/{mode}-to-video": {"prompt": ("maxLength", 20_000)}
        for mode in ("text", "image", "reference")
    },
}


def schema_contract(schema, definitions):
    """Compare JSON Schema semantics independently of generated names and annotations."""
    if "$ref" in schema:
        return schema_contract(definitions[schema["$ref"].removeprefix("#/$defs/")], definitions)
    contract = {key: value for key, value in schema.items() if key not in ANNOTATIONS}
    if "properties" in schema:
        contract["properties"] = {
            name: schema_contract(field, definitions)
            for name, field in schema["properties"].items()
        }
    if "items" in schema:
        contract["items"] = schema_contract(schema["items"], definitions)
    if "anyOf" in schema:
        # Gevanni allows uploaded-file objects wherever fal expects media URLs.
        branches = [
            schema_contract(branch, definitions)
            for branch in schema["anyOf"]
            if set(branch.get("required", ())) != UPLOAD_FIELDS
        ]
        if len(branches) == 1:
            del contract["anyOf"]
            contract.update(branches[0])
        else:
            contract["anyOf"] = sorted(branches, key=lambda branch: branch["type"])
    for key in ("required", "enum"):
        if key in contract:
            contract[key] = sorted(contract[key])
    return contract


@pytest.fixture(scope="module")
def schema_service(tmp_path_factory):
    test_client = pytest.importorskip("fastapi.testclient").TestClient
    pytest.importorskip("python_multipart")

    def no_provider_requests(request):
        pytest.fail("Reading a model schema must not call fal")

    app = standard_app(
        tmp_path_factory.mktemp("fal-video"), transport=httpx.MockTransport(no_provider_requests)
    )
    with test_client(app) as client:
        yield client


@pytest.mark.req("SP-GEVANNI-222")
@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-167")
@pytest.mark.parametrize("model", OPENAPI)
def test_fal_video_schema_matches_openapi(schema_service, model):
    """The REST schema agrees with fal's 2026-12-21 OpenAPI and its described limits.

    On 2026-12-21, HappyWan text-to-video with resolution 1080p returned HTTP 200
    and a video/mp4 artifact (request 01a297d5-1827-7af1-be57-eabb203880c6).
    The endpoint schema includes 1080p, while fal's introductory HappyWan guide
    lists resolutions through 720p.
    """
    response = schema_service.get("/api/providers/fal/schema", params={"model": model})
    assert response.status_code == 200, response.text
    schema = response.json()
    definitions = schema.pop("$defs", {})
    expected = deepcopy(OPENAPI[model])
    for field, (keyword, limit) in DESCRIBED_LIMITS.get(model, {}).items():
        target = expected["properties"][field]
        if "anyOf" in target:
            target = next(branch for branch in target["anyOf"] if branch["type"] != "null")
        target[keyword] = limit
    assert schema_contract(schema, definitions) == schema_contract(expected, {})
    seeded = {
        name for name, field in schema["properties"].items() if field.get("ui", {}).get("seed")
    }
    assert seeded == expected["properties"].keys() & {"seed"}


@pytest.mark.req("SP-GEVANNI-225")
@pytest.mark.parametrize("model", KLING_PREVIEW)
def test_kling_preview_schema_matches_openapi(schema_service, model):
    """All three public REST schemas agree with the 2026-12-23 OpenAPI."""
    response = schema_service.get("/api/providers/fal/schema", params={"model": model})
    assert response.status_code == 200, response.text
    schema = response.json()
    definitions = schema.pop("$defs", {})
    assert schema_contract(schema, definitions) == schema_contract(KLING_PREVIEW[model], {})
