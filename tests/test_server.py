import os
import socket
import subprocess
import sys
import time
from urllib.parse import quote

import httpx
import pytest
from digestore import Store
from typer.testing import CliRunner

from gevanni.core.providers import default_registry
from gevanni.server import Job, Session

TestClient = pytest.importorskip("fastapi.testclient").TestClient
pytest.importorskip("python_multipart")
MODEL = "gemini-nano-banana-2.1"


def job(**updates):
    return {"app_id": MODEL, "parameters": {"prompt": "A bird"}, **updates}


@pytest.fixture
def service(tmp_path, monkeypatch):
    from gevanni.server import create_app

    for key in ("GEMINI_API_KEY", "FAL_KEY", "TOPAZ_API_KEY", "GOOGLE_CLOUD_PROJECT"):
        monkeypatch.delenv(key, raising=False)

    def no_requests(request):
        raise AssertionError(f"Validation must not call a provider: {request.method}")

    with TestClient(create_app(tmp_path, transport=httpx.MockTransport(no_requests))) as client:
        yield client


@pytest.mark.req("SP-GEVANNI-64")
def test_lists_and_schemas_use_registered_models_without_credentials(service):
    """All providers expose their own model identifiers and unchanged parameter schemas."""
    response = service.get("/api/providers")
    assert response.status_code == 200
    assert response.json() == {"providers": [p.name for p in default_registry().all()]}
    for provider in default_registry().all():
        response = service.get(f"/api/providers/{provider.name}/models")
        assert response.json() == {"models": list(provider.models)}
        model = next(iter(provider.models))
        schema = service.get(f"/api/providers/{provider.name}/schema", params={"model": model})
        assert schema.status_code == 200
        assert schema.json() == provider.model_for(model).model_json_schema()
    assert service.get("/api/providers/missing/models").status_code == 404
    assert (
        service.get("/api/providers/fal/schema", params={"model": "unknown/model"}).status_code
        == 404
    )


@pytest.mark.req("SP-GEVANNI-65")
def test_validation_uses_root_without_creating_outputs(service, tmp_path, monkeypatch):
    """A saved JSON job resolves inputs against root and never creates output or sends requests."""
    image = tmp_path / "reference.png"
    image.write_bytes(b"image")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    payload = job(parameters={"prompt": "A bird", "images": [image.name]})
    response = service.post("/api/providers/gemini/jobs/validate", json=payload)
    assert response.status_code == 200
    assert response.json() == {"status": "valid", "app_id": MODEL}
    assert not (tmp_path / "output").exists()
    assert not (elsewhere / "output").exists()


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


@pytest.mark.req("SP-GEVANNI-70")
@pytest.mark.parametrize("kind", ["relative", "absolute", "symlink", "matrix"])
def test_rejects_local_inputs_and_destinations_outside_root(service, tmp_path, kind):
    """Root confines inputs, matrix replacements and outputs after resolving symlinks."""
    outside = tmp_path.parent / f"{tmp_path.name}-outside"
    outside.mkdir()
    image = outside / "outside.png"
    image.write_bytes(b"private")
    payload = job()
    if kind == "relative":
        payload["parameters"]["images"] = [os.path.relpath(image, tmp_path)]
    elif kind == "absolute":
        payload["parameters"]["images"] = [str(image)]
    elif kind == "symlink":
        (tmp_path / "link.png").symlink_to(image)
        payload["parameters"]["images"] = ["link.png"]
    elif kind == "matrix":
        (tmp_path / "inside.png").write_bytes(b"image")
        payload["parameters"]["images"] = ["inside.png"]
        payload["matrix_axes"] = {
            "mode": "cartesian",
            "axes": [{"field": "images", "values": [None, [str(image)]]}],
        }
    elif kind == "output":
        payload["output_dir"] = str(outside / "new-output")
    else:
        (tmp_path / "output").symlink_to(outside, target_is_directory=True)
    response = service.post("/api/providers/gemini/jobs/validate", json=payload)
    assert response.status_code == 422
    assert response.json()["error"]["type"] == "job_validation"
    assert "root" in response.text
    assert image.read_bytes() == b"private"


@pytest.mark.req("SP-GEVANNI-70")
@pytest.mark.parametrize("provider", ["fal", "topaz"])
def test_string_input_paths_obey_root_including_nested_fal_media(service, tmp_path, provider):
    """Topaz sources and fal nested inputs reject external files and accept public URLs."""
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
    assert "root" in response.text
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
        with Store(tmp_path / "store").open(ref["digest"][7:]) as stored:
            assert stored.read() == content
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
    with Store(tmp_path / "store").open(ref["digest"][7:]) as stored:
        assert stored.read() == b"upload"
    assert not (tmp_path / "escaped.png").exists()


@pytest.mark.req("SP-GEVANNI-70")
def test_file_download_refuses_symlinks_and_encoded_traversal(service, tmp_path):
    """File delivery rejects escaped paths and missing files."""
    outside = tmp_path.parent / f"{tmp_path.name}-private.txt"
    outside.write_text("private")
    (tmp_path / "escape").symlink_to(outside)
    assert service.get("/api/files/escape").status_code == 403
    traversal = quote(f"../{outside.name}", safe="")
    assert service.get(f"/api/files/{traversal}").status_code == 403
    assert service.get(f"/api/files/{quote(str(outside), safe='')}").status_code == 403
    assert service.get("/api/files/missing.png").status_code == 404
    assert service.get("/api/files/.").status_code == 404


@pytest.mark.req("SP-GEVANNI-74")
def test_errors_and_success_json_never_echo_known_secrets(tmp_path, monkeypatch):
    """Body, query, multipart, model errors and successful upload paths redact known credentials."""
    from gevanni.server import create_app

    secret = 'synthetic-credential-"\\-value'
    monkeypatch.setenv("GEMINI_API_KEY", secret)
    with TestClient(create_app(tmp_path)) as client:
        responses = [
            client.post("/api/providers/gemini/jobs/validate", json={secret: secret}),
            client.post("/api/providers/gemini/jobs/validate", json=[secret]),
            client.post("/api/providers/gemini/jobs/validate", content=f'{{"{secret}'),
            client.post(
                "/api/providers/gemini/jobs/validate",
                json=job(parameters={"prompt": "Bird", "images": [f"missing-{secret}.png"]}),
            ),
            client.get("/api/providers/gemini/schema", params={"model": secret}),
            client.post("/api/uploads", data={"file": secret}),
            client.post("/api/uploads", files={"file": (f"{secret}.png", b"input", "image/png")}),
        ]
        assert any(response.status_code == 201 for response in responses)
        assert any(response.status_code == 422 for response in responses)

        def strings(value):
            if isinstance(value, str):
                yield value
            elif isinstance(value, dict):
                for key, item in value.items():
                    yield from strings(key)
                    yield from strings(item)
            elif isinstance(value, list):
                for item in value:
                    yield from strings(item)

        for response in responses:
            assert all(secret not in value for value in strings(response.json()))
            assert secret not in response.text
        request_error = responses[1].json()["error"]
        assert request_error["type"] == "request_validation"
        assert "input" not in str(request_error)


@pytest.mark.req("SP-GEVANNI-72")
def test_lifespan_closes_the_sessions_transport(tmp_path, raw_response, monkeypatch):
    """Exiting the HTTP app closes a provider client opened during its lifespan."""
    from gevanni.server import create_app

    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-test-key")

    class Transport(httpx.AsyncBaseTransport):
        closed = False

        async def handle_async_request(self, request):
            return httpx.Response(200, json=raw_response("image_create"))

        async def aclose(self):
            self.closed = True

    transport = Transport()
    app = create_app(tmp_path, transport=transport)
    with TestClient(app) as client:
        session = app.state.sessions["gemini"]
        result = client.portal.call(session.run, Job(app_id=MODEL, parameters={"prompt": "Bird"}))
        assert result.status == "completed"
        assert not transport.closed
    assert transport.closed


@pytest.mark.req("SP-GEVANNI-72")
@pytest.mark.parametrize(
    "options,host,port",
    [([], "127.0.0.1", 8000), (["--host", "localhost", "--port", "8311"], "localhost", 8311)],
)
def test_serve_chooses_one_process_and_cli_defaults(tmp_path, monkeypatch, options, host, port):
    """Serve selects root, host, port and one process despite WEB_CONCURRENCY."""
    import uvicorn

    from gevanni.cli import create_app

    captured = []
    monkeypatch.setenv("WEB_CONCURRENCY", "4")
    monkeypatch.setattr(uvicorn, "run", lambda app, **kwargs: captured.append((app, kwargs)))
    result = CliRunner().invoke(create_app(), ["serve", "--root", str(tmp_path), *options])
    assert result.exit_code == 0, result.output
    [(app, options)] = captured
    assert app.state.root == tmp_path.resolve()
    assert options == {"host": host, "port": port, "workers": 1}


@pytest.mark.req("SP-GEVANNI-72")
def test_serve_listens_and_stops_cleanly_with_web_concurrency(tmp_path):
    """The CLI starts and shuts down its HTTP service despite WEB_CONCURRENCY."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    process = subprocess.Popen(
        [sys.executable, "-m", "gevanni", "serve", "--root", str(tmp_path), "--port", str(port)],
        env={**os.environ, "WEB_CONCURRENCY": "4"},
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        deadline = time.monotonic() + 15
        while True:
            assert process.poll() is None, process.communicate()
            try:
                response = httpx.get(f"http://127.0.0.1:{port}/api/providers", timeout=0.5)
                break
            except httpx.TransportError:
                if time.monotonic() >= deadline:
                    pytest.fail("The service did not start within 15 seconds")
                time.sleep(0.05)
        assert response.status_code == 200
        assert "gemini" in response.json()["providers"]
    finally:
        process.terminate()
        (_, stderr) = process.communicate(timeout=10)
    assert "Application shutdown complete" in stderr
    assert "parent process" not in stderr


@pytest.mark.req("SP-GEVANNI-73")
@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.parametrize("missing", ["fastapi", "uvicorn", "python_multipart"])
def test_library_and_cli_work_without_server_extra(tmp_path, missing, cli_service):
    """Missing server dependencies preserve client validation and explain the serve extra."""
    service = cli_service(transport=httpx.MockTransport(lambda r: pytest.fail("Provider called")))
    script = (
        "\n"
        "import importlib.abc\n"
        "import json\n"
        "import sys\n"
        "class BlockServer(importlib.abc.MetaPathFinder):\n"
        "    def find_spec(self, fullname, path=None, target=None):\n"
        '        if fullname.split(".")[0] == sys.argv[2]:\n'
        "            raise ModuleNotFoundError(fullname, name=fullnam"
        "e)\n"
        "sys.meta_path.insert(0, BlockServer())\n"
        "import gevanni\n"
        "from gevanni.cli import create_app\n"
        "from typer.testing import CliRunner\n"
        "from pathlib import Path\n"
        'path = Path(sys.argv[1]) / "job.json"\n'
        'path.write_text(json.dumps({"app_id": "gemini-nano-banana-2.'
        '1", "parameters": {"prompt": "Bird"}}))\n'
        "runner = CliRunner()\n"
        "app = create_app()\n"
        'assert runner.invoke(app, ["--help"]).exit_code == 0\n'
        'validation = runner.invoke(app, ["gemini", "validate", "-c",'
        ' str(path), "--server", sys.argv[3]])\n'
        "assert validation.exit_code == 0, (validation.output, valida"
        "tion.exception)\n"
        'result = runner.invoke(app, ["serve", "--root", sys.argv[1]]'
        ")\n"
        "assert result.exit_code == 1, result.output\n"
        'assert "server" in result.stderr and "extra" in result.stder'
        "r, result.output\n"
        'assert "gevanni[server]" in result.stderr, result.output\n'
    )
    result = subprocess.run(
        [sys.executable, "-c", script, str(tmp_path), missing, service.url],
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.req("SP-GEVANNI-70")
def test_library_validation_keeps_inputs_outside_service_root(tmp_path):
    """The REST restriction does not narrow ordinary library validation paths."""
    image = tmp_path / "outside.png"
    image.write_bytes(b"image")
    payload = Job.from_mapping(
        {"app_id": MODEL, "parameters": {"prompt": "Bird", "images": [str(image)]}},
        base_dir=tmp_path / "unrelated",
    )
    assert Session("gemini").validate(payload).status == "valid"
