"""Exercise input declarations at the standard REST boundary."""

import json

import httpx
import pytest
from pydantic import Field, HttpUrl, Json, field_serializer, model_validator
from server_fixtures import standard_app, upload_input, use_rest_providers
from test_server_job_service import UPLOAD_CONFIG, upload_token

from gevanni.core import (
    InputFile,
    Job,
    JobValidationError,
    LocalFile,
    Model,
    Session,
    TopazConfig,
    default_registry,
)

TestClient = pytest.importorskip("fastapi.testclient").TestClient
pytest.importorskip("python_multipart")

HTTPS = "https://images.test/image.png"
DATA = "data:image/png;base64,YQ=="
KLING = "kling/v4/flash/reference-to-video"
FAL = next(provider for provider in default_registry().all() if provider.name == "fal")


class RemoteOrUpload(Model):
    app_id = "shared"
    prompt: str
    reference: HttpUrl | InputFile

    @field_serializer("reference")
    def serialize_reference(self, value):
        return str(value) if isinstance(value, HttpUrl) else value


class UploadOnly(Model):
    app_id = "shared"
    prompt: str
    reference: LocalFile


class Catalog(Model):
    app_id = "catalog"
    catalog: dict[str, LocalFile]


class RemoteProvider(FAL):
    name = "remote"
    models = {"shared": RemoteOrUpload, KLING: FAL.model_for(KLING), "catalog": Catalog}


class LocalProvider(FAL):
    name = "local"
    models = {"shared": UploadOnly}


def _payload(app_id, parameters, *axes):
    payload = {"app_id": app_id, "parameters": parameters}
    if axes:
        payload["matrix_axes"] = {"mode": "cartesian", "axes": list(axes)}
    return payload


def _check_issue(response, location):
    assert response.status_code == 422, response.text
    (issue,) = response.json()["error"]["issues"]
    assert issue["location"] == location
    name = "".join(f"[{part}]" if isinstance(part, int) else f".{part}" for part in location)
    message = issue["message"]
    assert name.lstrip(".") in message
    assert "URL" in message and "POST /api/uploads" in message and "input object" in message


@pytest.fixture
def inputs(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    source = tmp_path / "image.png"
    source.write_bytes(b"image")
    return source


def _upload_app(tmp_path, inputs, providers, sent):
    def respond(request):
        if request.url.path.endswith("/storage/auth/token"):
            return upload_token()
        if request.url.host == "v3.fal.media":
            assert request.content == inputs.read_bytes()
            return httpx.Response(200, json={"access_url": "https://files.test/uploaded"})
        if request.method == "POST":
            sent.append(json.loads(request.content))
            return httpx.Response(200, json={"request_id": "r1", "status": "COMPLETED"})
        return httpx.Response(200, json={"value": "ok"})

    return standard_app(
        tmp_path,
        providers=providers,
        transport=httpx.MockTransport(respond),
        provider_config=lambda _: UPLOAD_CONFIG,
    )


def _accept(client, job):
    route = "/api/providers/remote/jobs"
    validation = client.post(route + "/validate", json=job)
    assert validation.status_code == 200, validation.text
    accepted = client.post(route, json=job)
    assert accepted.status_code == 202, accepted.text
    url = accepted.json()["status_url"]
    client.get(url + "/events")
    state = client.get(url).json()
    assert state["status"] == "completed", state


@pytest.mark.req("SP-GEVANNI-26")
@pytest.mark.req("SP-GEVANNI-65")
@pytest.mark.req("SP-GEVANNI-69")
@pytest.mark.req("SP-GEVANNI-187")
@pytest.mark.req("SP-GEVANNI-191")
@pytest.mark.parametrize("reverse", [False, True])
def test_standard_jobs_use_the_selected_providers_input_declaration(tmp_path, inputs, reverse):
    """A shared model ID accepts HTTPS only on the route declaring URL or upload."""
    providers = (LocalProvider, RemoteProvider) if reverse else (RemoteProvider, LocalProvider)
    sent = []

    app = _upload_app(tmp_path, inputs, providers, sent)
    with TestClient(app) as client:
        uploaded = upload_input(client, inputs)
        prompt = str(inputs)
        payload = _payload("shared", {"prompt": prompt, "reference": HTTPS})

        _accept(client, payload)
        assert sent.pop() == {"reference": HTTPS, "prompt": prompt}
        _accept(
            client,
            _payload("shared", payload["parameters"], {"field": "prompt", "values": [prompt]}),
        )
        assert sent.pop() == {"reference": HTTPS, "prompt": prompt}
        for suffix in ("/validate", ""):
            response = client.post(f"/api/providers/local/jobs{suffix}", json=payload)
            _check_issue(response, ["reference"])
        assert sent == []

        _accept(
            client,
            _payload(
                "shared",
                {"prompt": prompt, "reference": uploaded},
                {"field": "reference", "values": [None, HTTPS, uploaded]},
            ),
        )
        assert sorted(item["reference"] for item in sent) == sorted(
            [HTTPS, "https://files.test/uploaded", "https://files.test/uploaded"]
        )
        sent.clear()
        _accept(
            client,
            _payload(
                "shared",
                payload["parameters"],
                {
                    "fields": ["prompt", "reference"],
                    "value_set": [[prompt, uploaded], [prompt, HTTPS]],
                },
            ),
        )
        assert sorted(item["reference"] for item in sent) == sorted(
            [HTTPS, "https://files.test/uploaded"]
        )
        sent.clear()
        _accept(client, _payload(KLING, {"prompt": prompt, "elements": [{"video_url": DATA}]}))
        assert sent[0]["elements"] == [{"video_url": DATA}]


@pytest.mark.req("SP-GEVANNI-26")
@pytest.mark.req("SP-GEVANNI-65")
@pytest.mark.req("SP-GEVANNI-69")
@pytest.mark.req("SP-GEVANNI-187")
@pytest.mark.req("SP-GEVANNI-197")
@pytest.mark.parametrize("matrix", [False, True])
def test_uploaded_file_keys_are_independent_of_job_metadata(tmp_path, inputs, matrix):
    """A catalog entry named client_metadata sends the same uploaded file as any other key."""
    sent = []
    with TestClient(_upload_app(tmp_path, inputs, (RemoteProvider,), sent)) as client:
        uploaded = upload_input(client, inputs)
        for key in ("sample", "client_metadata"):
            catalog = {key: uploaded}
            if matrix:
                job = _payload(
                    "catalog", {"catalog": {}}, {"field": "catalog", "values": [catalog]}
                )
            else:
                job = _payload("catalog", {"catalog": catalog})
            # This ID must never be associated with the real upload of the same content.
            job["client_metadata"] = {"attachment": {**uploaded, "cache_id": "unrelated"}}
            _accept(client, job)
            assert sent == [{"catalog": {key: "https://files.test/uploaded"}}]
            sent.clear()


@pytest.fixture
def catalog_operations(tmp_path, monkeypatch):
    from gevanni.server import JobService
    from gevanni.server.cache import DiskCache
    from gevanni.server.standard import _StandardOperations

    use_rest_providers(monkeypatch, RemoteProvider)
    cache = DiskCache(tmp_path / "cache", max_bytes=10000, artifact_url=str)
    operations = _StandardOperations(tmp_path, cache)
    operations.service = JobService(result_sink=cache, on_attempt=operations.attempt)
    return operations


@pytest.mark.req("SP-GEVANNI-187")
@pytest.mark.req("SP-GEVANNI-195")
@pytest.mark.req("SP-GEVANNI-197")
@pytest.mark.parametrize("suffix", ["/validate", ""])
def test_only_job_metadata_is_excluded_from_input_authorization(catalog_operations, suffix):
    """The route requests access to both catalog files, including the matrix replacement."""
    from gevanni.server import create_app, standard_authenticate

    requested = []

    def authorize(principal, target):
        if target.operation == "use_input":
            requested.append(target.input_id)
        return target.input_id != "replacement"

    def catalog(identifier):
        return {"client_metadata": {"cache_id": identifier}}

    job = _payload(
        "catalog",
        {"catalog": catalog("original")},
        {"field": "catalog", "values": [catalog("replacement")]},
    )
    job = {"client_metadata": {"attachment": {"cache_id": "unrelated"}}, **job}
    app = create_app(
        job_service=catalog_operations.service,
        operations=catalog_operations,
        authenticate=standard_authenticate,
        authorize=authorize,
    )
    with TestClient(app) as client:
        response = client.post("/api/providers/remote/jobs" + suffix, json=job)
    assert requested == ["original", "replacement"]
    assert response.status_code == 403


@pytest.mark.req("SP-GEVANNI-187")
@pytest.mark.req("SP-GEVANNI-197")
def test_preparing_uploads_preserves_the_metadata_object(catalog_operations):
    """Only the file in the catalog loses its cache ID before provider validation."""
    descriptor = {"digest": "sha256:" + "a" * 64, "filename": "a.png", "mime_type": "image/png"}
    uploaded = {**descriptor, "cache_id": "uploaded"}
    job = _payload("catalog", {"catalog": {"client_metadata": uploaded}})
    job["client_metadata"] = {"attachment": uploaded}
    with catalog_operations.prepare_inputs(job, principal="local") as prepared:
        assert prepared.payload["client_metadata"] == {
            "attachment": {**descriptor, "cache_id": "uploaded"}
        }
        assert prepared.payload["parameters"]["catalog"] == {"client_metadata": descriptor}


@pytest.mark.req("SP-GEVANNI-65")
@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-187")
@pytest.mark.parametrize("suffix", ["/validate", ""])
def test_rejected_references_name_each_original_or_matrix_location(tmp_path, inputs, suffix):
    """Direct files and unsupported URIs get upload guidance even when every task replaces them."""
    sent = []

    def respond(request):
        sent.append(request)
        return httpx.Response(400)

    app = standard_app(
        tmp_path,
        providers=(RemoteProvider,),
        transport=httpx.MockTransport(respond),
        provider_config=lambda _: UPLOAD_CONFIG,
    )
    with TestClient(app) as client:
        uploaded = upload_input(client, inputs)

        def reject(payload, location):
            response = client.post("/api/providers/remote/jobs" + suffix, json=payload)
            _check_issue(response, location)

        def elements(value):
            return [{"reference_image_urls": [uploaded, value]}]

        missing = tmp_path / "missing.png"
        for value in (inputs.name, str(inputs), missing.name, str(missing), DATA):
            params = {"prompt": value, "reference": value}
            reject(_payload("shared", params), ["reference"])
            reject(
                _payload("shared", params, {"field": "reference", "values": [uploaded]}),
                ["reference"],
            )
        for value in (inputs.name, str(inputs), missing.name, str(missing)):
            params = {"prompt": value, "elements": elements(uploaded)}
            tail = [0, "reference_image_urls", 1]
            reject(_payload(KLING, {**params, "elements": elements(value)}), ["elements", *tail])
            reject(
                _payload(KLING, params, {"field": "elements", "values": [None, elements(value)]}),
                ["matrix_axes", "axes", 0, "values", 1, *tail],
            )
            reject(
                _payload(
                    KLING,
                    params,
                    {"fields": ["prompt", "elements"], "value_set": [[value, elements(value)]]},
                ),
                ["matrix_axes", "axes", 0, "value_set", 0, 1, *tail],
            )
    assert sent == []


@pytest.mark.req("SP-GEVANNI-61")
@pytest.mark.req("SP-GEVANNI-65")
@pytest.mark.req("SP-GEVANNI-187")
def test_topaz_validates_width_for_actual_tasks_and_estimates_only_the_original(tmp_path):
    """An estimate uses the original width, while task validation uses the replacement width."""
    from PIL import Image

    source = tmp_path / "source.png"
    Image.new("RGB", (4, 4)).save(source)
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json={"estimate": 10})

    config = TopazConfig(api_key="synthetic", base_url="https://provider.test")
    app = standard_app(
        tmp_path, transport=httpx.MockTransport(respond), provider_config=lambda _: config
    )
    with TestClient(app) as client:
        uploaded = upload_input(client, source)
        route = "/api/providers/topaz/jobs/"

        def widths(original, replacement):
            return _payload(
                "topaz/bloom-2",
                {"source_path": uploaded, "output_width": original},
                {"field": "output_width", "values": [replacement]},
            )

        assert client.post(route + "validate", json=widths(0, 40)).status_code == 200
        assert client.post(route + "estimate", json=widths(0, 40)).status_code == 422
        assert client.post(route + "validate", json=widths(0, None)).status_code == 422
        assert client.post(route + "validate", json=widths(40, 0)).status_code == 422
        estimate = client.post(route + "estimate", json=widths(40, 0))
        assert estimate.status_code == 200, estimate.text
        assert estimate.json() == {"estimate": 10}
    assert len(requests) == 1 and b"output_width=40" in requests[0].content


@pytest.mark.req("SP-GEVANNI-65")
@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("axis", [None, "values"])
@pytest.mark.parametrize("value", [["clip.mp4"], 5])
def test_topaz_source_of_the_wrong_type_is_a_field_error(tmp_path, axis, value):
    """A Topaz source that is neither text nor a file is rejected at source_path, not as a 500."""
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(500)

    source = tmp_path / "source.mp4"
    source.write_bytes(b"video")
    config = TopazConfig(api_key="synthetic", base_url="https://provider.test")
    app = standard_app(
        tmp_path, transport=httpx.MockTransport(respond), provider_config=lambda _: config
    )
    with TestClient(app) as client:
        uploaded = upload_input(client, source, "video/mp4")
        parameters = {
            "source_path": value if axis is None else uploaded,
            "source_container": "mp4",
            "source_size": 5,
            "duration": 1,
            "frame_count": 24,
            "frame_rate": 24,
            "input_width": 32,
            "input_height": 24,
            "output_width": 64,
            "output_height": 48,
        }
        axes = [] if axis is None else [{"field": "source_path", "values": [value]}]
        response = client.post(
            "/api/providers/topaz/jobs/validate",
            json=_payload("topaz/proteus", parameters, *axes),
        )
    assert response.status_code == 422, response.text
    field = ["source_path"] if axis is None else ["cells", 1, "source_path"]
    issues = response.json()["error"]["issues"]
    assert issues and all(issue["location"][: len(field)] == field for issue in issues)
    assert requests == []


@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.req("SP-GEVANNI-65")
@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-187")
@pytest.mark.parametrize(
    ("field", "reference"),
    [
        pytest.param("source_path", "loop.png", id="symlink-loop"),
        pytest.param("source_path", "a" * 300 + ".png", id="overlong"),
        pytest.param(
            "source_path", "~gevanni-nonexistent-test-user-q24/ref.png", id="unknown-user"
        ),
        pytest.param("source_path", "missing.png", id="missing"),
        ("source_url", "https://images.test:abc/photo.png"),
        ("source_url", "https://invalid host.test/photo.png"),
        ("source_external", "https://storage.test:abc/clip.mp4"),
        ("source_external", "https://invalid host.test/clip.mp4"),
        *(
            (field, url)
            for field in ("source_url", "source_external")
            for url in (
                "",
                "https:/media.test/input",
                "https://media.test/input file",
                "https://media.test/%ZZ",
                "https://media.test/input?signature=%ZZ",
                "https://media.test/input#broken fragment",
            )
        ),
    ],
)
def test_topaz_source_diagnostics_reach_embedded_and_standard_validation(
    tmp_path, field, reference
):
    """Both server entry points identify the source field and explain how to correct it."""
    from gevanni.server import JobService

    (tmp_path / "loop.png").symlink_to("loop.png")
    location = (field,)
    if field == "source_external":
        location += ("presigned_url",)
        payload = _payload(
            "topaz/proteus/express",
            {
                field: {"presigned_url": reference},
                "source_container": "mp4",
                "output_width": 64,
                "output_height": 48,
            },
        )
    else:
        payload = _payload("topaz/bloom-2", {field: reference})

    with pytest.raises(JobValidationError) as embedded:
        JobService(result_sink=None).validate_job("topaz", payload, base_dir=tmp_path)
    with pytest.raises(JobValidationError) as core:
        Session("topaz").validate(Job.from_mapping(payload, base_dir=tmp_path))
    (issue,) = embedded.value.issues
    assert core.value.issues == (issue,)
    assert issue.location == location

    def respond(request):
        pytest.fail(f"Unexpected provider request: {request.method} {request.url}")

    app = standard_app(tmp_path, transport=httpx.MockTransport(respond))
    route = "/api/providers/topaz/jobs"
    with TestClient(app) as client:
        for suffix in ("/validate", ""):
            response = client.post(route + suffix, json=payload)
            assert response.status_code == 422, response.text
            (rest_issue,) = response.json()["error"]["issues"]
            assert rest_issue["location"] == list(location)
            if field == "source_path":
                assert field in rest_issue["message"]
                assert "POST /api/uploads" in rest_issue["message"]
            else:
                assert rest_issue["message"] == issue.message


@pytest.mark.req("SP-GEVANNI-195")
@pytest.mark.parametrize("suffix", ["/validate", "", "/estimate"])
def test_denied_input_is_never_inspected(suffix):
    """The route waits for permission to use each upload before inspecting the job."""
    from gevanni.server import JobService, standard_authenticate
    from gevanni.server.app import create_app

    def forbidden(*args):
        pytest.fail("An unauthorized job reached input inspection or execution")

    app = create_app(
        job_service=JobService(result_sink=forbidden),
        operations=None,
        authenticate=standard_authenticate,
        authorize=lambda _, target: target.operation != "use_input",
        check_inputs=forbidden,
    )
    payload = _payload("topaz/bloom-2", {"source_path": {"cache_id": "private"}})
    with TestClient(app) as client:
        assert client.post("/api/providers/topaz/jobs" + suffix, json=payload).status_code == 403


@pytest.mark.req("SP-GEVANNI-26")
@pytest.mark.req("SP-GEVANNI-65")
@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-187")
@pytest.mark.req("SP-GEVANNI-195")
@pytest.mark.parametrize("suffix", ["/validate", ""])
@pytest.mark.parametrize("axis", [None, "values", "value_set"])
@pytest.mark.parametrize(
    "field,value,tail",
    [
        ("source", "one.png", []),
        ("sequence", ["two.png"], [0]),
        ("catalog", {"sample": "three.png"}, ["sample"]),
        ("ordinary", ["four.png"], [0]),
    ],
)
def test_standard_jobs_locate_declared_files_before_resolution(
    tmp_path, suffix, axis, field, value, tail
):
    """Validation and submission name the original file or matrix entry before resolving it."""
    calls = []

    class Shape(Model):
        app_id = "shape"
        image: LocalFile = Field(alias="source")
        sequence: tuple[LocalFile, ...]
        catalog: dict[str, LocalFile]
        ordinary: list[LocalFile]
        caption: str

        @model_validator(mode="before")
        @classmethod
        def resolve(cls, data):
            calls.append("resolve")
            return data

    class Example(FAL):
        name = "example"
        models = {Shape.app_id: Shape}

    def respond(request):
        calls.append(request)
        return httpx.Response(400)

    app = standard_app(
        tmp_path,
        providers=(Example,),
        transport=httpx.MockTransport(respond),
        provider_config=lambda _: UPLOAD_CONFIG,
    )
    parameters = {field: value if axis is None else None, "caption": "Example"}
    if axis == "values":
        job = _payload("shape", parameters, {"field": field, "values": [value]})
        location = ["matrix_axes", "axes", 0, "values", 0]
    elif axis == "value_set":
        job = _payload(
            "shape",
            parameters,
            {"fields": ["caption", field], "value_set": [["Example", value]]},
        )
        location = ["matrix_axes", "axes", 0, "value_set", 0, 1]
    else:
        job = _payload("shape", parameters)
        location = [field]
    with TestClient(app) as client:
        response = client.post("/api/providers/example/jobs" + suffix, json=job)
    _check_issue(response, [*location, *tail])
    assert calls == []


@pytest.mark.req("SP-GEVANNI-26")
@pytest.mark.req("SP-GEVANNI-187")
@pytest.mark.req("SP-GEVANNI-195")
def test_unaddressable_input_is_a_server_error_before_validation_or_submission(tmp_path):
    """A provider declaration error must not present a partial list of upload issues."""

    class Encoded(Model):
        app_id = "encoded"
        image: LocalFile
        packed: Json[LocalFile]

    class Example(FAL):
        name = "example"
        models = {Encoded.app_id: Encoded}

    job = _payload("encoded", {"image": "cover.png", "packed": '"photo.png"'})
    with TestClient(
        standard_app(tmp_path, providers=(Example,)), raise_server_exceptions=False
    ) as client:
        for suffix in ("/validate", ""):
            response = client.post("/api/providers/example/jobs" + suffix, json=job)
            assert response.status_code == 500
            assert response.json()["error"]["type"] == "internal_error"


@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("reference", ["loop.png", "https://images.test:abc/photo.png"])
def test_embedded_job_validation_preserves_the_media_issue(tmp_path, reference):
    """The embedded job service reports the same input issue as the core session."""
    from gevanni.server import JobService

    (tmp_path / "loop.png").symlink_to("loop.png")
    payload = _payload(
        "alibaba/qwen-image-3/edit", {"prompt": "Bird", "image_urls": [HTTPS, reference]}
    )
    with pytest.raises(JobValidationError) as embedded:
        JobService(result_sink=None).validate_job("fal", payload, base_dir=tmp_path)
    with pytest.raises(JobValidationError) as core:
        Session("fal").validate(Job.from_mapping(payload, base_dir=tmp_path))
    assert embedded.value.issues == core.value.issues
    (issue,) = embedded.value.issues
    assert issue.location == ("image_urls", 1)


@pytest.mark.req("SP-GEVANNI-65")
@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-187")
@pytest.mark.parametrize("suffix", ["/validate", ""])
@pytest.mark.parametrize("axis", [None, "values", "value_set"])
@pytest.mark.parametrize(
    "provider,model,reference",
    [
        ("fal", "alibaba/qwen-image-3/edit", "https://images.test:abc/photo.png"),
        ("higgs", "xai/grok-imagine-image-2.0", "HTTPS://invalid host.test/photo.png"),
    ],
)
def test_invalid_remote_media_has_url_guidance_at_its_written_location(
    tmp_path, provider, model, reference, axis, suffix
):
    """A bad URL has URL guidance at its job or matrix position before any provider request."""

    def respond(request):
        pytest.fail(f"Unexpected provider request: {request.method} {request.url}")

    app = standard_app(tmp_path, transport=httpx.MockTransport(respond))
    good = {"prompt": "Bird", "image_urls": [HTTPS]}
    bad = [HTTPS, reference]
    if axis is None:
        payload = _payload(model, {**good, "image_urls": bad})
        location, name = ["image_urls", 1], "image_urls[1]"
    elif axis == "values":
        payload = _payload(model, good, {"field": "image_urls", "values": [[HTTPS], bad]})
        location = ["matrix_axes", "axes", 0, "values", 1, 1]
        name = "matrix_axes.axes[0].values[1][1]"
    else:
        payload = _payload(
            model,
            good,
            {"fields": ["prompt", "image_urls"], "value_set": [["Bird", [HTTPS]], ["Owl", bad]]},
        )
        location = ["matrix_axes", "axes", 0, "value_set", 1, 1, 1]
        name = "matrix_axes.axes[0].value_set[1][1][1]"

    with TestClient(app) as client:
        response = client.post(f"/api/providers/{provider}/jobs{suffix}", json=payload)
    assert response.status_code == 422, response.text
    (issue,) = response.json()["error"]["issues"]
    assert issue["location"] == location
    assert name in issue["message"]
    assert "valid" in issue["message"] and "URL" in issue["message"]
    assert "POST /api/uploads" not in issue["message"]
