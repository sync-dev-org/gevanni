"""CLI integration tests for stored inputs."""

import base64
import io
import json
import os

import httpx
import pytest
from test_cli import cli_app
from test_server_job_service import UPLOAD_CONFIG, fal_response, upload_token
from typer.testing import CliRunner


@pytest.fixture
def recorded_cli_service(monkeypatch, cli_service):
    """Record the CLI's requests to the real local service before passing them through."""
    posts = []
    send = httpx.AsyncHTTPTransport.handle_async_request

    async def record(transport, request):
        if request.url.host == "127.0.0.1" and request.method == "POST":
            body = await request.aread()
            if request.headers.get("content-type") == "application/json":
                body = json.loads(body)
            posts.append((request.url.path, body))
        return await send(transport, request)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", record)
    return cli_service, posts


@pytest.mark.req("SP-GEVANNI-187")
def test_cli_validates_symlink_inputs_using_the_written_paths(
    symlink_input_job, recorded_cli_service
):
    """CLI uploads the named PNG from the written job directory before validation."""
    job_file, expected = symlink_input_job
    create, posts = recorded_cli_service
    service = create()
    result = CliRunner().invoke(
        cli_app(), ["gemini", "validate", "-c", str(job_file), "--server", service.url]
    )
    assert result.exit_code == 0, result.output
    assert [path for path, _ in posts] == ["/api/uploads", "/api/providers/gemini/jobs/validate"]
    assert b"\r\n\r\n" + expected.read_bytes() + b"\r\n" in posts[0][1]
    descriptor = posts[1][1]["parameters"]["images"][0]
    assert descriptor["filename"] == expected.name
    assert descriptor["mime_type"] == "image/png"


@pytest.mark.req("SP-GEVANNI-210")
def test_cli_uploads_the_job_file_selected_by_the_written_path(
    local_path_job, recorded_cli_service
):
    """CLI validation uploads the selected file or names the field of an unknown home."""
    provider, job, directory, location, label, expected = local_path_job
    create, posts = recorded_cli_service
    job_file = directory / "job.json"
    job_file.write_text(json.dumps(job), encoding="utf-8")
    service = create()

    result = CliRunner().invoke(
        cli_app(), [provider, "validate", "-c", str(job_file), "--server", service.url]
    )
    if expected is None:
        assert result.exit_code != 0
        assert f"parameters.{label}:" in result.output
        assert not posts
        return

    assert result.exit_code == 0, result.output
    assert posts[-1][0] == f"/api/providers/{provider}/jobs/validate"
    descriptor = posts[-1][1]["parameters"]
    for part in location:
        descriptor = descriptor[part]
    assert descriptor["filename"] == expected.name
    uploads = [body for path, body in posts if path == "/api/uploads"]
    assert len(uploads) == (2 if len(location) == 2 else 1)
    assert b"\r\n\r\n" + expected.read_bytes() + b"\r\n" in uploads[-1]


@pytest.mark.req("SP-GEVANNI-44")
@pytest.mark.req("SP-GEVANNI-187")
def test_cli_uploads_an_input_written_only_in_a_matrix_axis(
    tmp_path, write_job, recorded_cli_service
):
    """CLI validation uploads an axis-only local file and sends it in the axis."""
    create, posts = recorded_cli_service
    local = tmp_path / "reference.png"
    local.write_bytes(b"reference")
    configuration = write_job(
        parameters={"prompt": "Bird"},
        matrix_axes={"mode": "cartesian", "axes": [{"field": "images", "values": [[local.name]]}]},
    )
    result = CliRunner().invoke(
        cli_app(), ["gemini", "validate", "-c", str(configuration), "--server", create().url]
    )
    assert result.exit_code == 0, result.output
    assert [path for path, _ in posts] == ["/api/uploads", "/api/providers/gemini/jobs/validate"]
    submitted = posts[-1][1]
    assert submitted["parameters"] == {"prompt": "Bird"}
    [[image]] = submitted["matrix_axes"]["axes"][0]["values"]
    assert image["filename"] == local.name
    assert image["cache_id"]


@pytest.mark.req("SP-GEVANNI-38")
@pytest.mark.req("SP-GEVANNI-187")
@pytest.mark.skipif(os.name == "nt", reason="Windows does not allow colons in filenames")
def test_url_like_local_input_path_is_uploaded(tmp_path, recorded_cli_service):
    """An existing relative path with a data prefix takes priority over URL handling."""
    create, posts = recorded_cli_service
    directory = tmp_path / "data:folder"
    directory.mkdir()
    (directory / "reference.png").write_bytes(b"image")
    job_file = tmp_path / "job.json"
    job_file.write_text(
        json.dumps(
            {
                "app_id": "gemini-nano-banana-2.1",
                "parameters": {"prompt": "A bird", "images": ["data:folder/reference.png"]},
            }
        ),
        encoding="utf-8",
    )
    service = create()
    result = CliRunner().invoke(
        cli_app(), ["gemini", "validate", "-c", str(job_file), "--server", service.url]
    )
    assert result.exit_code == 0, result.stderr
    assert [path for path, _ in posts] == ["/api/uploads", "/api/providers/gemini/jobs/validate"]
    assert posts[-1][1]["parameters"]["images"][0]["filename"] == "reference.png"


@pytest.mark.req("SP-GEVANNI-198")
@pytest.mark.req("SP-GEVANNI-209")
@pytest.mark.parametrize("scheme", ["HTTPS", "Https", "hTtP"])
@pytest.mark.parametrize(
    ("provider", "model", "field"),
    [
        ("fal", "kling/v4/flash/image-to-video", "start_image_url"),
        ("higgs", "bytedance/seedance-2.5/image-to-video", "image_url"),
    ],
)
def test_validate_preserves_public_url_spelling(
    write_job, recorded_cli_service, provider, model, field, scheme
):
    """Fal and Higgsfield validation send mixed-case HTTP(S) URLs unchanged."""
    create, posts = recorded_cli_service
    parameters = {"prompt": "A bird", field: f"{scheme}://images.example/Bird.png?q=Red%2BBlue"}
    config = write_job(model, parameters)
    service = create()

    result = CliRunner().invoke(
        cli_app(), [provider, "validate", "-c", str(config), "--server", service.url]
    )

    assert result.exit_code == 0, result.stderr
    assert posts == [
        (f"/api/providers/{provider}/jobs/validate", {"app_id": model, "parameters": parameters})
    ]


@pytest.mark.req("SP-GEVANNI-198")
@pytest.mark.req("SP-GEVANNI-209")
@pytest.mark.parametrize("axis_kind", ["none", "single", "grouped"])
@pytest.mark.parametrize(
    ("provider", "model", "field"),
    [
        ("fal", "kling/v4/flash/reference-to-video", "elements"),
        ("higgs", "xai/grok-imagine-image-2.0", "image_urls"),
    ],
)
def test_validate_preserves_nested_public_urls(
    write_job, recorded_cli_service, provider, model, field, axis_kind
):
    """Nested URLs keep their spelling in job parameters and in both matrix axis forms."""
    create, posts = recorded_cli_service
    scheme = "HTTPS" if axis_kind == "none" else "https"
    base_url = f"{scheme}://images.example/Base.png"
    matrix_url = "Https://images.example/Matrix.png?q=Red%2BBlue"
    base_value = [{"frontal_image_url": base_url}] if provider == "fal" else [base_url]
    matrix_value = [{"frontal_image_url": matrix_url}] if provider == "fal" else [matrix_url]
    parameters = {"prompt": "A bird", field: base_value}
    options = {}
    if axis_kind == "single":
        options["matrix_axes"] = {
            "mode": "cartesian",
            "axes": [{"field": field, "values": [matrix_value]}],
        }
    elif axis_kind == "grouped":
        options["matrix_axes"] = {
            "mode": "cartesian",
            "axes": [{"fields": [field, "prompt"], "value_set": [[matrix_value, "A crow"]]}],
        }
    config = write_job(model, parameters, **options)
    service = create()

    result = CliRunner().invoke(
        cli_app(), [provider, "validate", "-c", str(config), "--server", service.url]
    )

    assert result.exit_code == 0, result.stderr
    assert posts == [
        (
            f"/api/providers/{provider}/jobs/validate",
            {"app_id": model, "parameters": parameters, **options},
        )
    ]


@pytest.mark.req("SP-GEVANNI-187")
@pytest.mark.req("SP-GEVANNI-209")
@pytest.mark.skipif(os.name == "nt", reason="Windows does not allow colons in filenames")
def test_validate_uploads_explicit_relative_path_when_a_public_url_matches_it(
    tmp_path, write_job, recorded_cli_service
):
    """When a URL matches an existing file, only the explicitly relative path is uploaded."""
    create, posts = recorded_cli_service
    local = tmp_path / "https:" / "images.example" / "Bird.png"
    local.parent.mkdir(parents=True)
    local.write_bytes(b"image fixture")
    public_url = "https://images.example/Bird.png"
    config = write_job(
        "xai/grok-imagine-image-2.0",
        {"prompt": "A bird", "image_urls": [public_url, "./https:/images.example/Bird.png"]},
    )
    service = create()

    result = CliRunner().invoke(
        cli_app(), ["higgs", "validate", "-c", str(config), "--server", service.url]
    )

    assert result.exit_code == 0, result.stderr
    assert [path for path, _ in posts] == ["/api/uploads", "/api/providers/higgs/jobs/validate"]
    assert b"image fixture" in posts[0][1]
    url, uploaded = posts[1][1]["parameters"]["image_urls"]
    assert url == public_url
    assert uploaded["filename"] == local.name and uploaded["cache_id"]


@pytest.mark.req("SP-GEVANNI-38")
@pytest.mark.req("SP-GEVANNI-44")
@pytest.mark.req("SP-GEVANNI-106")
@pytest.mark.req("SP-GEVANNI-187")
@pytest.mark.req("SP-GEVANNI-188")
@pytest.mark.parametrize("axis_kind", ["single", "grouped"])
@pytest.mark.parametrize("operation", ["validate", "run"])
def test_local_inputs_are_uploaded_before_sending_a_job(
    tmp_path, monkeypatch, recorded_cli_service, operation, axis_kind
):
    """The CLI uploads each local file once and preserves ordinary text in the job."""
    from PIL import Image
    from test_library import image_response

    from gevanni.core import GeminiConfig

    cli_service, posts = recorded_cli_service
    job_dir = tmp_path / "jobs"
    job_dir.mkdir()
    local = job_dir / "reference.png"
    absolute = tmp_path / "second.png"
    Image.new("RGB", (2, 2), "red").save(local)
    Image.new("RGB", (2, 2), "blue").save(absolute)
    monkeypatch.chdir(tmp_path)
    prompt = local.name
    key = "values" if axis_kind == "single" else "value_set"
    axis = (
        {"field": "images", key: [[str(absolute), prompt]]}
        if axis_kind == "single"
        else {"fields": ["images", "prompt"], key: [[[str(absolute), prompt], None]]}
    )
    job = {
        "app_id": "gemini-nano-banana-2.1",
        "parameters": {"prompt": prompt, "images": [prompt, str(local)]},
        "matrix_axes": {"mode": "cartesian", "axes": [axis]},
        "client_metadata": {"route": "generation"},
    }
    configuration = job_dir / "job.json"
    configuration.write_text(json.dumps(job), encoding="utf-8")
    provider_calls = []

    def respond(request):
        provider_calls.append(request)
        return httpx.Response(200, json=image_response(data=local.read_bytes()))

    service = cli_service(
        root=tmp_path / "server",
        transport=httpx.MockTransport(respond),
        provider_config=lambda _: GeminiConfig(
            api_key="synthetic", base_url="https://provider.test"
        ),
    )
    args = ["gemini", operation, "-c", str(configuration), "--server", service.url]
    if operation == "run":
        args += ["--out", str(tmp_path / "output")]
    result = CliRunner().invoke(cli_app(), args)
    assert result.exit_code == 0, result.output
    route = "/api/providers/gemini/jobs"
    if operation == "validate":
        route += "/validate"
    assert [path for path, _ in posts] == ["/api/uploads", "/api/uploads", route]
    submitted = posts[-1][1]
    first, repeated = submitted["parameters"]["images"]
    assert first == repeated and first["filename"] == local.name
    assert submitted["parameters"]["prompt"] == prompt
    sent_axis = submitted["matrix_axes"]["axes"][0]
    sent_row = sent_axis[key][0]
    second, reused = sent_row if axis_kind == "single" else sent_row[0]
    assert second["filename"] == absolute.name and second["cache_id"] != first["cache_id"]
    assert reused == first
    assert submitted["client_metadata"] == job["client_metadata"]
    assert json.loads(configuration.read_text(encoding="utf-8")) == job
    if operation == "run":
        assert len(provider_calls) == 1
        job_id = json.loads(result.stdout)["id"]
        saved = (tmp_path / "output" / job_id / "job.json").read_text(encoding="utf-8")
        expected = submitted
        expected.pop("client_metadata")
        for descriptor in (first, repeated, second, reused):
            descriptor.pop("cache_id")
        assert json.loads(saved)["job"] == expected
        assert "cache_id" not in saved
        assert str(absolute) not in saved and str(local) not in saved
    else:
        assert provider_calls == []


@pytest.mark.req("SP-GEVANNI-187")
@pytest.mark.parametrize("operation", ["validate", "run"])
@pytest.mark.parametrize("exists", [False, True], ids=["missing", "unreadable"])
def test_local_file_error_prevents_upload_and_job_submission(
    tmp_path, monkeypatch, recorded_cli_service, operation, exists
):
    """A missing or unreadable input reports the parameter and prevents all POST requests."""
    cli_service, posts = recorded_cli_service
    (tmp_path / "valid.png").write_bytes(b"valid")
    unreadable = tmp_path / "unreadable.png"
    if exists:
        unreadable.write_bytes(b"unreadable")
        open_file = type(unreadable).open

        def open_path(path, *args, **kwargs):
            if path == unreadable:
                raise PermissionError("Permission denied")
            return open_file(path, *args, **kwargs)

        monkeypatch.setattr(type(unreadable), "open", open_path)
    configuration = tmp_path / "job.json"
    configuration.write_text(
        json.dumps(
            {
                "app_id": "gemini-nano-banana-2.1",
                "parameters": {"prompt": "A bird", "images": ["valid.png", unreadable.name]},
            }
        ),
        encoding="utf-8",
    )
    service = cli_service()
    result = CliRunner().invoke(
        cli_app(), ["gemini", operation, "-c", str(configuration), "--server", service.url]
    )
    assert result.exit_code == 1
    assert "images[1]" in result.stderr
    assert unreadable.name in result.stderr
    assert posts == []


@pytest.mark.req("SP-GEVANNI-187")
@pytest.mark.parametrize("operation", ["validate", "run"])
def test_model_urls_upload_descriptors_and_repeated_local_fields(
    tmp_path, recorded_cli_service, operation
):
    """The CLI uploads a file shared by two fields and preserves URLs and prior uploads."""
    cli_service, posts = recorded_cli_service

    def respond(request):
        if request.url.path.endswith("/storage/auth/token"):
            return upload_token()
        if request.url.host == "v3.fal.media":
            return httpx.Response(200, json={"access_url": "https://files.test/uploaded"})
        return fal_response(request)

    service = cli_service(
        transport=httpx.MockTransport(respond), provider_config=lambda _: UPLOAD_CONFIG
    )
    ref = service.client.post(
        "/api/uploads", files={"file": ("reference.png", b"image", "image/png")}
    ).json()["input"]
    path = tmp_path / "shared.png"
    path.write_bytes(b"shared")
    public_url = "https://public.test/image.png"
    data_uri = "data:image/png;base64," + base64.b64encode(b"image" * 80).decode()
    payload = {
        "app_id": "openai/gpt-image-2.5/flare/edit",
        "parameters": {
            "prompt": "A bird",
            "image_urls": [path.name, public_url, data_uri, ref],
            "mask_url": str(path),
        },
    }
    configuration = tmp_path / "job.json"
    configuration.write_text(json.dumps(payload), encoding="utf-8")
    args = ["fal", operation, "-c", str(configuration), "--server", service.url]
    if operation == "run":
        args += ["--out", str(tmp_path / "output")]
    result = CliRunner().invoke(cli_app(), args)
    assert result.exit_code == 0, result.output
    route = "/api/providers/fal/jobs"
    if operation == "validate":
        route += "/validate"
    assert [request_path for request_path, _ in posts] == ["/api/uploads", route]
    parameters = posts[-1][1]["parameters"]
    uploaded, url, inline_image, existing = parameters["image_urls"]
    assert uploaded == parameters["mask_url"]
    assert uploaded["filename"] == path.name
    assert url == public_url
    assert inline_image == data_uri
    assert existing == ref


@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.req("SP-GEVANNI-187")
@pytest.mark.req("SP-GEVANNI-188")
@pytest.mark.req("SP-GEVANNI-106")
@pytest.mark.parametrize("external", [False, True])
def test_exported_job_with_uploaded_input_requires_a_fresh_cache_id(
    tmp_path, monkeypatch, external, create_cli
):
    """An exported input identifies its bytes and requires an upload before resubmission."""
    from PIL import Image
    from test_library import image_response
    from typer.testing import CliRunner

    root = tmp_path / "root"
    root.mkdir()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    cache_dir = tmp_path / "shared" if external else root / "cache"
    content = io.BytesIO()
    Image.new("RGB", (8, 6), (12, 100, 75)).save(content, format="PNG")
    image = content.getvalue()
    sent = []

    def respond(request):
        if request.method == "POST":
            sent.append(json.loads(request.content))
        return httpx.Response(200, json=image_response(data=image))

    app = create_cli(root=root, cache_dir=cache_dir, transport=httpx.MockTransport(respond))
    ref = (
        create_cli.service()
        .client.post("/api/uploads", files={"file": ("reference.png", image, "image/png")})
        .json()["input"]
    )
    config = root / "exported.json"
    config.write_text(
        json.dumps(
            {"app_id": "gemini-nano-banana-2.1", "parameters": {"prompt": "Bird", "images": [ref]}}
        ),
        encoding="utf-8",
    )
    monkeypatch.chdir(elsewhere)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    validation = CliRunner().invoke(app, ["gemini", "validate", "-c", str(config)])
    assert validation.exit_code == 0, validation.output
    assert not sent
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic")
    result = CliRunner().invoke(app, ["gemini", "run", "-c", str(config)])
    assert result.exit_code == 0, result.output
    assert base64.b64decode(sent[0]["input"][0]["content"][1]["data"]) == image
    identifier = json.loads(result.stdout)["id"]
    fetched = CliRunner().invoke(app, ["gemini", "fetch", "--job-id", identifier])
    assert fetched.exit_code == 0, fetched.output
    assert len(sent) == 1
    artifact = json.loads(fetched.stdout)["tasks"][0]["artifacts"][0]
    with Image.open(
        io.BytesIO(create_cli.service().client.get(artifact["url"]).content)
    ) as generated:
        generated.load()
        record = json.loads(generated.info["gevanni"])
    permanent = {key: value for key, value in ref.items() if key != "cache_id"}
    assert record["parameters"]["images"] == [permanent]
    assert record["input_files"] == [{"input": permanent, "sha256": permanent["digest"][7:]}]

    exported = json.loads((elsewhere / identifier / "job.json").read_text(encoding="utf-8"))
    assert exported["job"]["parameters"]["images"] == [permanent]
    client = create_cli.service().client
    route = "/api/providers/gemini/jobs"
    for path in (f"{route}/validate", route):
        rejected = client.post(path, json=exported["job"])
        assert rejected.status_code == 422
        assert "Upload the input" in rejected.text
        assert "cache_id" in rejected.text
    assert len(sent) == 1

    uploaded = client.post("/api/uploads", files={"file": ("reference.png", image, "image/png")})
    assert uploaded.status_code == 201
    new_reference = uploaded.json()["input"]
    assert new_reference["cache_id"] != ref["cache_id"]
    exported["job"]["parameters"]["images"][0]["cache_id"] = new_reference["cache_id"]
    assert client.post(f"{route}/validate", json=exported["job"]).status_code == 200
    accepted = client.post(route, json=exported["job"])
    assert accepted.status_code == 202
    assert client.get(f"{accepted.json()['status_url']}/events").status_code == 200
    assert len(sent) == 2
    assert not (root / "out").exists()


@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.req("SP-GEVANNI-106")
@pytest.mark.parametrize("external", [False, True])
@pytest.mark.parametrize("valid_image", [False, True])
def test_topaz_estimate_reads_stored_image_dimensions_and_returns_the_borrow(
    tmp_path, monkeypatch, external, valid_image, create_cli
):
    """Image estimates use the chosen store and return borrowed paths even on decode failure."""
    from urllib.parse import parse_qs

    from PIL import Image
    from typer.testing import CliRunner

    root = tmp_path / "root"
    root.mkdir()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    cache_dir = tmp_path / "shared" if external else root / "cache"
    content = io.BytesIO()
    Image.new("RGB", (8, 6), (12, 100, 75)).save(content, format="PNG")
    data = content.getvalue() if valid_image else b"not an image"
    sent = []

    def respond(request):
        sent.append(request)
        assert request.url.path == "/image/v1/estimate-gen"
        fields = parse_qs(request.content.decode())
        assert (fields["input_width"], fields["input_height"]) == (["8"], ["6"])
        return httpx.Response(200, json={"credits": 2})

    monkeypatch.setenv("TOPAZ_API_KEY", "synthetic")
    monkeypatch.setenv("TOPAZ_BASE_URL", "https://topaz.test")
    monkeypatch.chdir(elsewhere)
    app = create_cli(root=root, cache_dir=cache_dir, transport=httpx.MockTransport(respond))
    ref = (
        create_cli.service()
        .client.post("/api/uploads", files={"file": ("reference.png", data, "image/png")})
        .json()["input"]
    )
    config = root / "estimate.json"
    config.write_text(
        json.dumps({"app_id": "topaz/bloom-2", "parameters": {"source_path": ref}}),
        encoding="utf-8",
    )
    result = CliRunner().invoke(
        app,
        ["topaz", "estimate", "-c", str(config)],
    )
    if valid_image:
        assert result.exit_code == 0, result.output
        assert json.loads(result.stdout) == {"credits": 2}
        assert len(sent) == 1
    else:
        assert result.exit_code == 1, result.output
        assert "Could not read source image dimensions" in result.output
        assert not sent
    key = ref["cache_id"]
    assert (cache_dir / key / key).read_bytes() == data


@pytest.mark.req("SP-GEVANNI-106")
@pytest.mark.req("SP-GEVANNI-187")
@pytest.mark.req("SP-GEVANNI-188")
@pytest.mark.req("SP-GEVANNI-97")
@pytest.mark.parametrize("axis_kind", ["single", "grouped"])
def test_uploaded_bytes_match_rest_sse_export_and_embedded_record(tmp_path, create_cli, axis_kind):
    """After the source changes, each record still identifies the upload sent to the provider."""
    from hashlib import sha256

    from PIL import Image
    from test_library import image_response
    from typer.testing import CliRunner

    from gevanni.core import GeminiConfig

    source = tmp_path / "reference.png"
    Image.new("RGB", (2, 2), "red").save(source)
    image = source.read_bytes()
    prompt = str(source.resolve())
    sent = []

    def supply(request):
        # Settings for an accepted task are resolved just before provider submission.
        if request.job_id:
            Image.new("RGB", (2, 2), "green").save(source)
        return GeminiConfig(api_key="synthetic", base_url="https://provider.test")

    def respond(request):
        content = json.loads(request.content)["input"][0]["content"]
        assert source.read_bytes() != image
        sent.append((content[0]["text"], base64.b64decode(content[1]["data"])))
        return httpx.Response(200, json=image_response(data=image))

    app = create_cli(transport=httpx.MockTransport(respond), provider_config=supply)
    client = create_cli.service().client
    ref = client.post("/api/uploads", files={"file": (source.name, image, "image/png")}).json()[
        "input"
    ]
    base = client.post(
        "/api/uploads", files={"file": ("base.png", b"other image", "image/png")}
    ).json()["input"]
    axis = (
        {"field": "images", "values": [[ref]]}
        if axis_kind == "single"
        else {"fields": ["images", "prompt"], "value_set": [[[ref], None]]}
    )
    payload = {
        "app_id": "gemini-nano-banana-2.1",
        "parameters": {"prompt": prompt, "images": [base]},
        "matrix_axes": {"mode": "cartesian", "axes": [axis]},
    }
    assert client.post("/api/providers/gemini/jobs/validate", json=payload).status_code == 200
    configuration = tmp_path / "original.json"
    configuration.write_text(json.dumps(payload), encoding="utf-8")
    output = tmp_path / "generated"
    result = CliRunner().invoke(
        app, ["gemini", "run", "-c", str(configuration), "--out", str(output)]
    )
    assert result.exit_code == 0, result.output
    assert sent == [(prompt, image)]
    digest = sha256(sent[0][1]).hexdigest()
    assert ref["digest"] == f"sha256:{digest}"
    identifier = json.loads(result.stdout)["id"]
    url = f"/api/jobs/{identifier}"
    status = client.get(url)
    events = client.get(f"{url}/events")
    exported = (output / identifier / "job.json").read_text(encoding="utf-8")
    keys = [ref.pop("cache_id"), base.pop("cache_id")]
    expected = [{"input": ref, "sha256": digest}]
    for text in (status.text, events.text, exported, result.stdout):
        assert "cache_id" not in text
        assert all(key not in text for key in keys)
    for snapshot in (
        status.json(),
        json.loads(events.text.split("data: ")[-1]),
        json.loads(exported),
    ):
        assert snapshot["job"] == payload
        task = snapshot["tasks"][0]
        assert task["parameters"]["images"] == [ref]
        assert task["parameters"]["prompt"] == prompt
        assert task["input_files"] == expected
    artifact = status.json()["tasks"][0]["artifacts"][0]
    with Image.open(io.BytesIO(client.get(artifact["url"]).content)) as generated:
        record = json.loads(generated.text["gevanni"])
    assert all(key not in json.dumps(record) for key in keys)
    assert record["parameters"]["images"] == [ref]
    assert record["parameters"]["prompt"] == prompt
    assert record["input_files"] == expected
