import json

import httpx
import pytest
from task_support import reject_delivery

from gevanni.core import GeminiConfig, JobValidationError, default_registry
from gevanni.server import JobService

TestClient = pytest.importorskip("fastapi.testclient").TestClient
pytest.importorskip("python_multipart")
MODEL = "gemini-nano-banana-2.1"


def job(**updates):
    return {"app_id": MODEL, "parameters": {"prompt": "A bird"}, **updates}


@pytest.fixture
def service(tmp_path, monkeypatch):
    from server_fixtures import standard_app

    for key in ("GEMINI_API_KEY", "FAL_KEY", "TOPAZ_API_KEY", "GOOGLE_CLOUD_PROJECT"):
        monkeypatch.delenv(key, raising=False)

    def no_requests(request):
        raise AssertionError(f"Validation must not call a provider: {request.method}")

    with TestClient(standard_app(tmp_path, transport=httpx.MockTransport(no_requests))) as client:
        yield client


@pytest.mark.req("SP-GEVANNI-176")
@pytest.mark.req("SP-GEVANNI-192")
@pytest.mark.parametrize("operation", ["run", "recover"])
def test_standard_server_publishes_partial_output_urls(
    tmp_path, monkeypatch, raw_response, operation
):
    """Run and recovery expose the same incomplete bytes, and recovery makes no creation request."""
    from server_fixtures import standard_app

    monkeypatch.setenv("GEMINI_API_KEY", "example")
    payload = raw_response("image_create")
    payload["status"] = "incomplete"
    requests = []

    def respond(request):
        requests.append(request.method)
        return httpx.Response(200, json=payload)

    with TestClient(standard_app(tmp_path, transport=httpx.MockTransport(respond))) as client:
        if operation == "run":
            accepted = client.post("/api/providers/gemini/jobs", json=job()).raise_for_status()
            status_url = accepted.json()["status_url"]
            client.get(f"{status_url}/events").raise_for_status()
            snapshot = client.get(status_url).raise_for_status().json()
            assert snapshot["status"] == "failed"
            [task] = snapshot["tasks"]
            assert task["status"] == "incomplete"
            provider_result = task["provider_result"]
            artifacts = task["artifacts"]
        else:
            response = (
                client.post(
                    "/api/providers/gemini/recover", json={"reference": {"request_id": "image-001"}}
                )
                .raise_for_status()
                .json()
            )
            provider_result = response["result"]
            artifacts = response["artifacts"]
        assert provider_result["status"] == "incomplete"
        (artifact,) = artifacts
        assert client.get(artifact["url"]).raise_for_status().content == b"generated image"
    assert requests == (["POST"] if operation == "run" else ["GET"])


@pytest.mark.req("SP-GEVANNI-64")
def test_lists_and_schemas_use_registered_models_without_credentials(service):
    """All providers expose their own model identifiers and parameter schemas."""
    response = service.get("/api/providers")
    assert response.status_code == 200
    assert response.json()["providers"] == [p.name for p in default_registry().all()]
    for provider in default_registry().all():
        response = service.get(f"/api/providers/{provider.name}/models")
        assert response.json() == {"models": list(provider.models)}
        model = next(iter(provider.models))
        schema = service.get(f"/api/providers/{provider.name}/schema", params={"model": model})
        assert schema.status_code == 200
        assert schema.json() == provider.model_for(model).parameter_schema()
    assert service.get("/api/providers/missing/models").status_code == 404
    assert (
        service.get("/api/providers/fal/schema", params={"model": "unknown/model"}).status_code
        == 404
    )


@pytest.mark.req("SP-GEVANNI-64")
@pytest.mark.req("SP-GEVANNI-77")
def test_openai_lists_gpt_63_astra_with_the_same_question_schema_as_gpt_62_astra(service):
    """The OpenAI model list exposes GPT-6.3 Astra with the same text fields and rules."""
    model = "gpt-6.3-astra"
    models = service.get("/api/providers/openai/models")
    assert models.status_code == 200
    assert model in models.json()["models"]

    route = "/api/providers/openai/schema"
    current = service.get(route, params={"model": model})
    previous = service.get(route, params={"model": "gpt-6.2-astra"})
    assert current.status_code == previous.status_code == 200
    current_schema, previous_schema = current.json(), previous.json()
    current_schema.pop("title")
    previous_schema.pop("title")
    assert current_schema == previous_schema


@pytest.mark.req("SP-GEVANNI-64")
@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("model", "required", "bound", "count"),
    [
        ("google/nano-banana-lite/edit", True, "minItems", 1),
        ("google/nano-banana-2.1/edit", False, "maxItems", 14),
    ],
)
def test_fal_nano_banana_edit_schema_declares_model_specific_image_counts(
    service, model, required, bound, count
):
    """Lite edit requires at least one image and 2.1 edit declares a maximum of 14."""
    response = service.get("/api/providers/fal/schema", params={"model": model})
    assert response.status_code == 200, response.text
    schema = response.json()
    assert ("image_urls" in schema["required"]) == required
    assert schema["properties"]["image_urls"][bound] == count


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("model", "parameters"),
    [
        pytest.param("google/nano-banana-lite/edit", {}, id="lite-missing"),
        pytest.param("google/nano-banana-lite/edit", {"image_urls": []}, id="lite-empty"),
        pytest.param(
            "google/nano-banana-2.1/edit",
            {"image_urls": ["https://input.test/image.png"] * 15},
            id="2.1-over-limit",
        ),
    ],
)
def test_fal_nano_banana_edit_invalid_image_counts_name_the_field(service, model, parameters):
    """Validation rejects missing or empty Lite images and the fifteenth 2.1 image at image_urls."""
    response = service.post(
        "/api/providers/fal/jobs/validate",
        json={"app_id": model, "parameters": {"prompt": "Edit the image", **parameters}},
    )
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["type"] == "job_validation"
    (issue,) = error["issues"]
    assert issue["location"] == ["image_urls"]


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("model", "count"),
    [
        ("google/nano-banana-lite/edit", 1),
        ("google/nano-banana-lite/edit", 15),
        ("google/nano-banana-2.1/edit", 1),
        ("google/nano-banana-2.1/edit", 14),
        pytest.param("google/nano-banana-3/edit", 15, marks=pytest.mark.req("SP-GEVANNI-206")),
    ],
)
def test_fal_nano_banana_edit_accepts_supported_image_counts(service, model, count):
    """Each edit endpoint accepts its supported counts, including 15 images for Lite and 3."""
    response = service.post(
        "/api/providers/fal/jobs/validate",
        json={
            "app_id": model,
            "parameters": {
                "prompt": "Edit the image",
                "image_urls": ["https://input.test/image.png"] * count,
            },
        },
    )
    assert response.status_code == 200, response.text


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("model", ["fal-ai/nano-banana-pro/edit", "fal-ai/nano-banana-2/edit"])
def test_fal_nano_banana_edit_pro_and_2_limit_the_combined_image_count(service, model):
    """Pro and 2 edit count the image in context together with the image URLs."""
    route = "/api/providers/fal/jobs/validate"
    parameters = {
        "prompt": "Edit the image",
        "image_urls": ["https://input.test/image.png"] * 13,
        "context": [{"type": "image", "image_url": "https://input.test/context.png"}],
    }
    accepted = service.post(route, json={"app_id": model, "parameters": parameters})
    assert accepted.status_code == 200, accepted.text

    parameters["image_urls"].append("https://input.test/extra.png")
    rejected = service.post(route, json={"app_id": model, "parameters": parameters})
    assert rejected.status_code == 422, rejected.text
    assert {tuple(issue["location"]) for issue in rejected.json()["error"]["issues"]} == {
        ("image_urls",),
        ("context",),
        ("history",),
    }


@pytest.mark.req("SP-GEVANNI-65")
@pytest.mark.req("SP-GEVANNI-187")
@pytest.mark.req("SP-GEVANNI-44")
@pytest.mark.parametrize("operation", ["validate", "submit"])
@pytest.mark.parametrize(
    "case",
    ["absolute", "relative", "symlink", "overridden", "overridden_group", "axis", "group"],
)
def test_standard_jobs_require_uploads_before_matrix_expansion(
    tmp_path, monkeypatch, operation, case
):
    """Even a fully replaced local input blocks the whole job before any provider request."""
    from server_fixtures import standard_app

    monkeypatch.setenv("GEMINI_API_KEY", "synthetic")
    source = tmp_path / "source.png"
    source.write_bytes(b"source")
    link = tmp_path / "alias.png"
    link.symlink_to(source)
    sent = []

    def respond(request):
        sent.append(request)
        return httpx.Response(400)

    with TestClient(standard_app(tmp_path, transport=httpx.MockTransport(respond))) as client:
        ref = client.post(
            "/api/uploads", files={"file": ("alternate.png", b"alternate", "image/png")}
        ).json()["input"]
        local = str(source) if case in {"absolute", "overridden"} else source.name
        if case == "symlink":
            local = link.name
        payload = job(parameters={"prompt": "Bird", "images": [local]})
        if case in {"overridden", "overridden_group", "axis", "group"}:
            replacement = ref
            if case in {"axis", "group"}:
                payload["parameters"]["images"] = [ref]
                replacement = local
            if case in {"overridden_group", "group"}:
                axis = {"fields": ["prompt", "images"], "value_set": [["Nest", [replacement]]]}
            else:
                axis = {"field": "images", "values": [[replacement]]}
            if case == "axis":
                axis["values"].insert(0, None)
            payload["matrix_axes"] = {"mode": "cartesian", "axes": [axis]}

        route = "/api/providers/gemini/jobs"
        response = client.post(
            f"{route}/validate" if operation == "validate" else route, json=payload
        )
        assert response.status_code == 422, response.text
        error = response.json()["error"]
        assert error["type"] == "job_validation"
        issue = error["issues"][0]
        expected = {
            "axis": ["matrix_axes", "axes", 0, "values", 1, 0],
            "group": ["matrix_axes", "axes", 0, "value_set", 0, 1, 0],
        }
        assert issue["location"] == expected.get(case, ["images", 0])
        assert "POST /api/uploads" in issue["message"] and "input" in issue["message"]
        assert local not in response.text
        assert not (tmp_path / "output").exists()
    assert sent == []


@pytest.mark.req("SP-GEVANNI-65")
@pytest.mark.req("SP-GEVANNI-74")
@pytest.mark.parametrize(
    "payload,location",
    [
        ({"parameters": {"prompt": "Bird"}}, ["app_id"]),
        (job(parameters={"prompt": "Bird", "image_size": "8K"}), ["image_size"]),
        (
            job(
                parameters={"prompt": "Bird", "image_size": "1K"},
                matrix_axes={
                    "mode": "cartesian",
                    "axes": [{"field": "image_size", "values": ["1K", "8K"]}],
                },
            ),
            ["cells", 2, "image_size"],
        ),
    ],
)
def test_invalid_jobs_report_library_validation_issues(service, payload, location):
    """Missing destinations and invalid later matrix cells fail as job validation errors."""
    response = service.post("/api/providers/gemini/jobs/validate", json=payload)
    assert response.status_code == 422
    assert response.json()["error"]["type"] == "job_validation"
    assert location in [issue["location"] for issue in response.json()["error"]["issues"]]


@pytest.mark.req("SP-GEVANNI-44")
@pytest.mark.req("SP-GEVANNI-74")
def test_unknown_matrix_field_is_rejected_at_its_cell_location(service):
    """Job validation and REST locate a misspelled model field before sending the job."""
    payload = job(
        matrix_axes={"mode": "cartesian", "axes": [{"field": "imag_size", "values": ["1K"]}]}
    )
    location = ("cells", 1, "imag_size")
    with pytest.raises(JobValidationError) as caught:
        JobService(result_sink=reject_delivery).validate_job("gemini", payload)
    assert [issue.location for issue in caught.value.issues] == [location]
    for route in ("/jobs/validate", "/jobs"):
        response = service.post(f"/api/providers/gemini{route}", json=payload)
        assert response.status_code == 422, response.text
        error = response.json()["error"]
        assert error["type"] == "job_validation"
        assert [issue["location"] for issue in error["issues"]] == [list(location)]


@pytest.mark.req("SP-GEVANNI-44")
def test_null_matrix_value_sends_the_same_request_as_an_omitted_field(tmp_path):
    """A null axis value for an omitted image size leaves it out of the provider request."""
    from server_fixtures import standard_app
    from test_library import image_response

    requests = []

    def respond(request):
        requests.append(json.loads(request.content))
        return httpx.Response(200, json=image_response())

    base = {"app_id": "gemini-3.1-flash-image", "parameters": {"prompt": "Bird", "seed": 17}}
    matrix = {"mode": "cartesian", "axes": [{"field": "image_size", "values": [None]}]}
    app = standard_app(
        tmp_path,
        transport=httpx.MockTransport(respond),
        provider_config=lambda _: GeminiConfig(
            api_key="synthetic", base_url="https://provider.test"
        ),
    )
    with TestClient(app) as client:
        for payload in (base, {**base, "matrix_axes": matrix}):
            accepted = client.post("/api/providers/gemini/jobs", json=payload)
            assert accepted.status_code == 202, accepted.text
            client.get(f"{accepted.json()['status_url']}/events").raise_for_status()
    plain, cell = requests
    assert cell == plain
    assert "image_size" not in cell["response_format"]


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("matrix", [False, True], ids=["job", "matrix-cell"])
def test_rest_validation_reports_rule_kind_for_conflicting_fields(service, matrix):
    """REST includes the field rule kind with each location, including a matrix cell's index."""
    parameters = {
        "prompt": "Use Audio 1 as the voice.",
        "prompt_expansion_mode": "balanced",
        "reference_image_urls": ["https://input.test/reference.png"],
        "target_audio_url": "https://input.test/target.wav",
        "reference_audio_urls": ["https://input.test/reference.wav"],
    }
    payload = {"app_id": "minimax/h3-max/reference-to-video", "parameters": parameters}
    prefix = []
    if matrix:
        payload["matrix_axes"] = {
            "mode": "cartesian",
            "axes": [
                {
                    "field": "reference_audio_urls",
                    "values": [[], parameters["reference_audio_urls"]],
                }
            ],
        }
        prefix = ["cells", 2]
    response = service.post("/api/providers/fal/jobs/validate", json=payload)
    assert response.status_code == 422, response.text
    message = (
        "target_audio_url cannot be combined with reference_audio_urls. "
        "Leave target_audio_url or reference_audio_urls empty."
    )
    assert response.json()["error"] == {
        "type": "job_validation",
        "issues": [
            {"location": [*prefix, field], "message": message, "rule_kind": "conflict"}
            for field in ("target_audio_url", "reference_audio_urls")
        ],
    }


@pytest.mark.req("SP-GEVANNI-165")
def test_rest_validation_omits_rule_kind_for_a_missing_field(service):
    """A field that is simply required has the original two keys in the REST issue."""
    response = service.post("/api/providers/gemini/jobs/validate", json={"parameters": {}})
    assert response.status_code == 422, response.text
    assert response.json()["error"] == {
        "type": "job_validation",
        "issues": [{"location": ["app_id"], "message": "Field required"}],
    }


@pytest.mark.req("SP-GEVANNI-187")
@pytest.mark.parametrize("provider", ["fal", "topaz"])
def test_standard_inputs_accept_urls_and_reject_paths_including_nested_fal_media(
    service, tmp_path, provider
):
    """Topaz sources and fal nested inputs reject paths and accept public URLs."""
    outside = tmp_path.parent / f"{tmp_path.name}-outside.mp4"
    outside.write_bytes(b"private video")
    if provider == "fal":
        payload = job(
            app_id="kling/v4/flash/reference-to-video",
            parameters={"prompt": "Move", "elements": [{"video_url": str(outside)}]},
        )
    else:
        payload = job(app_id="topaz/bloom-2", parameters={"source_path": str(outside)})
    response = service.post(f"/api/providers/{provider}/jobs/validate", json=payload)
    assert response.status_code == 422
    assert "POST /api/uploads" in response.text
    if provider == "fal":
        payload["parameters"]["elements"][0]["video_url"] = "https://input.test/video.mp4"
    else:
        payload["parameters"] = {"source_url": "https://input.test/image.png"}
    assert service.post(f"/api/providers/{provider}/jobs/validate", json=payload).status_code == 200


@pytest.mark.req("SP-GEVANNI-69")
@pytest.mark.req("SP-GEVANNI-70")
def test_uploads_return_reusable_descriptors_and_preserve_file_bytes(service, tmp_path):
    """Uploads retain image, video and PDF metadata and bytes and validate as stored inputs."""
    inputs = {}
    digests = []
    for field, filename, mime in (
        ("images", "reference.png", "image/png"),
        ("videos", "reference.mp4", "video/mp4"),
        ("documents", "reference.pdf", "application/pdf"),
        ("images", "reference.png", "image/png"),
    ):
        content = f"original {field} {len(digests)}".encode()
        response = service.post("/api/uploads", files={"file": (filename, content, mime)})
        assert response.status_code == 201
        ref = response.json()["input"]
        digests.append(ref["digest"])
        assert ref["filename"] == filename
        assert ref["mime_type"] == mime
        assert response.json()["size_bytes"] == len(content)
        key = ref["cache_id"]
        assert (tmp_path / "cache" / key / key).read_bytes() == content
        inputs.setdefault(field, []).append(ref)
    assert len(set(digests)) == 4
    response = service.post(
        "/api/providers/gemini/jobs/validate", json=job(parameters={"prompt": "Bird", **inputs})
    )
    assert response.status_code == 200


@pytest.mark.req("SP-GEVANNI-69")
@pytest.mark.parametrize("filename", ["..", "/escaped.png", "../escaped.png", "..\\escaped.png"])
def test_upload_filename_cannot_choose_a_destination(service, tmp_path, filename):
    """Client filenames cannot write outside root or overwrite another upload."""
    response = service.post("/api/uploads", files={"file": (filename, b"upload", "image/png")})
    assert response.status_code == 201
    ref = response.json()["input"]
    key = ref["cache_id"]
    assert (tmp_path / "cache" / key / key).read_bytes() == b"upload"
    assert not (tmp_path / "escaped.png").exists()


@pytest.mark.req("SP-GEVANNI-174")
@pytest.mark.req("SP-GEVANNI-187")
@pytest.mark.parametrize("operation", ["validate", "submit", "estimate"])
@pytest.mark.parametrize("local", ["base", "axis"])
def test_topaz_requires_uploaded_sources_before_contacting_provider(
    tmp_path, monkeypatch, operation, local
):
    """Topaz jobs and estimates reject local source paths, including axis replacements."""
    from PIL import Image
    from server_fixtures import standard_app

    monkeypatch.setenv("TOPAZ_API_KEY", "synthetic")
    source = tmp_path / "source.png"
    Image.new("RGB", (4, 4)).save(source)
    calls = []

    def respond(request):
        calls.append(request)
        return httpx.Response(400)

    with TestClient(standard_app(tmp_path, transport=httpx.MockTransport(respond))) as client:
        ref = client.post(
            "/api/uploads", files={"file": (source.name, source.read_bytes(), "image/png")}
        ).json()["input"]
        payload = job(app_id="topaz/bloom-2", parameters={"source_path": source.name})
        if local == "axis":
            payload["parameters"]["source_path"] = ref
            payload["matrix_axes"] = {
                "mode": "cartesian",
                "axes": [{"field": "source_path", "values": [str(source)]}],
            }
        suffix = "" if operation == "submit" else f"/{operation}"
        response = client.post(f"/api/providers/topaz/jobs{suffix}", json=payload)
        assert response.status_code == 422, response.text
        assert "POST /api/uploads" in response.text
        assert ("source_path" if local == "base" else "values") in response.text
    assert calls == []


@pytest.mark.req("SP-GEVANNI-191")
@pytest.mark.req("SP-GEVANNI-195")
def test_embedded_application_can_resolve_its_own_local_inputs(tmp_path):
    """Embedded operations choose the directory used for relative paths during validation."""
    from contextlib import nullcontext

    from gevanni.server import (
        JobService,
        RestInputs,
        create_app,
        standard_authenticate,
        standard_authorize,
    )

    class LocalInputs:
        def prepare_inputs(self, payload, *, principal):
            return nullcontext(RestInputs(payload, base_dir=tmp_path))

    async def receive(delivery):
        pytest.fail("Validation should not produce results")

    app = create_app(
        job_service=JobService(result_sink=receive),
        operations=LocalInputs(),
        authenticate=standard_authenticate,
        authorize=standard_authorize,
    )
    source = tmp_path / "local.png"
    source.write_bytes(b"image")
    payload = job(parameters={"prompt": "Bird", "images": [source.name]})
    with TestClient(app) as client:
        route = "/api/providers/gemini/jobs/validate"
        assert client.post(route, json=payload).status_code == 200
        payload["parameters"]["images"] = ["unknown.png"]
        assert client.post(route, json=payload).status_code == 422
