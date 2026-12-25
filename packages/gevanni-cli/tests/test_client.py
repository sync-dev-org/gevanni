"""The client and gev command share the REST, SSE and local output contracts."""

import asyncio
import gzip
import hashlib
import io
import json
import os
import sys
from copy import deepcopy
from email import policy
from email.parser import BytesParser
from types import SimpleNamespace

import httpcore
import httpx
import pytest
from test_client_failures import backend_socket, read_request

JOB = {"app_id": "example-model", "parameters": {"prompt": "Example"}}
METADATA = {"destination": {"album": 12}}
ARTIFACT = b"artifact bytes"


class Backend:
    def __init__(self):
        self.requests = []
        self.snapshot = {
            "id": "accepted-id",
            "job": {**JOB, "client_metadata": METADATA},
            "status": "completed",
            "tasks": [
                {
                    "number": 1,
                    "parameters": {"prompt": "Example", "seed": 9},
                    "input_files": [
                        {"digest": "sha256:asset", "cache_id": "temporary", "path": "/srv/input"}
                    ],
                    "provider_result": {
                        "reference": {"kind": "typed", "request_id": "r-1"},
                        "metadata": {"duration": 2},
                    },
                    "attempts": [{"provider_config_ref": "config-id"}],
                    "artifacts": [
                        {
                            "number": 1,
                            "mime_type": "application/octet-stream",
                            "extension": ".glb",
                            "url": "/artifact",
                        }
                    ],
                }
            ],
        }

    def __call__(self, request):
        body = request.content
        if request.headers.get("content-type", "").startswith("application/json"):
            body = json.loads(body)
        path = request.url.path
        self.requests.append((request.method, path, request.headers.get("authorization"), body))
        match request.method, path:
            case "POST", "/api/uploads":
                assert b'name="file"; filename="in.bin"' in body and b"input bytes" in body
                return httpx.Response(201, json={"input": {"digest": "sha256:asset"}})
            case "GET", "/api/providers":
                return httpx.Response(200, json={"providers": ["sample", "fal", "topaz"]})
            case "GET", "/api/providers/sample/models":
                return httpx.Response(200, json={"models": ["example-model"]})
            case "GET", "/api/providers/sample/schema":
                model = request.url.params["model"]
                assert model in {"model/with/slash", JOB["app_id"]}
                return httpx.Response(
                    200, json={"type": "object", "properties": {"prompt": {"type": "string"}}}
                )
            case "POST", "/api/providers/sample/jobs/validate":
                return httpx.Response(200, json={"app_id": body["app_id"], "status": "valid"})
            case "POST", "/api/providers/sample/jobs":
                return httpx.Response(202, json={"id": "accepted-id", "status": "running"})
            case "GET", "/api/jobs/accepted-id":
                return httpx.Response(200, json=self.snapshot)
            case "GET", "/api/jobs/accepted-id/events":
                data = {"id": "accepted-id", "status": "running", "tasks": []}
                return httpx.Response(
                    200,
                    headers={"content-type": "text/event-stream"},
                    content=f": keepalive\ndata: {json.dumps(data)}\n\n",
                )
            case "POST", "/api/jobs/accepted-id/cancel":
                return httpx.Response(200, json={"id": "accepted-id", "status": "cancelled"})
            case "DELETE", "/api/jobs/accepted-id":
                return httpx.Response(204)
            case "GET", "/api/jobs/accepted-id/tasks/1/artifacts/1":
                return httpx.Response(200, content=ARTIFACT)
            case "POST", "/api/providers/fal/uploads":
                return httpx.Response(201, json={"url": "https://files.example/artifact"})
            case "POST", "/api/providers/topaz/jobs/estimate":
                return httpx.Response(200, json={"estimate": 1})
            case "GET", "/api/providers/topaz/credits":
                return httpx.Response(200, json={"credits": 2})
            case _:
                pytest.fail(f"Unexpected backend call {request.method} {path}")


def invoke_backend(monkeypatch, backend):
    from gevanni_cli import cli

    async_client = httpx.AsyncClient

    def connect(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(backend)
        return async_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", connect)
    return cli.main


@pytest.mark.req("SP-GEVANNI-45")
@pytest.mark.req("SP-GEVANNI-188")
def test_run_writes_partial_output_and_exits_with_code_two(tmp_path, monkeypatch):
    """An incomplete task still writes its returned bytes and records its state."""
    backend = Backend()
    backend.snapshot["status"] = "failed"
    backend.snapshot["tasks"][0]["status"] = "incomplete"
    invoke = invoke_backend(monkeypatch, backend)
    config = tmp_path / "config.json"
    config.write_text(json.dumps(JOB), encoding="utf-8")
    output = tmp_path / "accepted-id"

    args = ["sample", "run", "-c", str(config), "--server", "https://backend.example"]
    assert invoke([*args, "--out", str(tmp_path)]) == 2
    assert (output / "1-1.glb").read_bytes() == ARTIFACT
    [task] = json.loads((output / "job.json").read_bytes())["tasks"]
    assert task["status"] == "incomplete"


@pytest.mark.req("SP-GEVANNI-224")
@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig"])
def test_cli_validates_utf8_jobs_with_an_optional_bom(tmp_path, monkeypatch, capsys, encoding):
    """Validation sends the same job and reports success with or without a leading BOM."""
    backend = Backend()
    invoke = invoke_backend(monkeypatch, backend)
    job = {**JOB, "parameters": {"prompt": "Café\ufeffimage"}}
    job_file = tmp_path / "job.json"
    job_file.write_text(json.dumps(job, ensure_ascii=False), encoding=encoding)

    args = ["sample", "validate", "-c", str(job_file), "--server", "https://backend.example"]
    assert invoke(args) == 0
    assert ("POST", "/api/providers/sample/jobs/validate", None, job) in backend.requests
    assert f"valid: {job['app_id']}" in capsys.readouterr().out


@pytest.mark.req("SP-GEVANNI-224")
@pytest.mark.parametrize(
    "prefix",
    ["\ufeff\ufeff{", "{\ufeff"],
    ids=["two-leading-boms", "bom-between-json-tokens"],
)
def test_cli_rejects_bom_outside_the_start_of_job_file(tmp_path, monkeypatch, capsys, prefix):
    """An extra BOM outside a JSON string is rejected before any backend request."""
    backend = Backend()
    invoke = invoke_backend(monkeypatch, backend)
    job_file = tmp_path / "job.json"
    job_file.write_text(prefix + json.dumps(JOB)[1:], encoding="utf-8")

    args = ["sample", "validate", "-c", str(job_file), "--server", "https://backend.example"]
    assert invoke(args) == 1
    assert "line 1 column" in capsys.readouterr().err
    assert backend.requests == []


@pytest.mark.req("SP-GEVANNI-198")
@pytest.mark.req("SP-GEVANNI-187")
def test_cli_and_public_client_upload_and_submit_the_same_job(tmp_path, monkeypatch):
    """Both entry points send the same uploads and job without changing the caller's job."""
    from gevanni_cli import Client

    job_dir = tmp_path / "jobs"
    job_dir.mkdir()
    filenames = ["single.png", "array.png", "axis.png", "group.png"]
    for filename in filenames:
        (job_dir / filename).write_bytes(filename.encode())
    (tmp_path / "single.png").write_bytes(b"different file in the working directory")
    monkeypatch.chdir(tmp_path)

    url = "https://example.test/image.png"
    job = {
        **JOB,
        "parameters": {"image": "single.png", "images": ["array.png", "single.png", url]},
        "matrix_axes": {
            "mode": "cartesian",
            "axes": [
                {"field": "image", "values": ["axis.png"]},
                {"fields": ["images", "prompt"], "value_set": [[["group.png"], "Example"]]},
            ],
        },
    }
    original = deepcopy(job)
    job_file = job_dir / "job.json"
    job_file.write_text(json.dumps(job), encoding="utf-8")
    uploads = {name: {"cache_id": name, "filename": name} for name in filenames}
    requests = []
    backend = Backend()

    def respond(request):
        path = request.url.path
        if path == "/api/providers/sample/schema":
            requests.append((request.method, path, request.url.params["model"]))
            file = {"format": "path"}
            return httpx.Response(
                200, json={"properties": {"image": file, "images": {"items": file}}}
            )
        if path == "/api/uploads":
            message = BytesParser(policy=policy.default).parsebytes(
                f"Content-Type: {request.headers['content-type']}\r\n\r\n".encode()
                + request.content
            )
            [part] = message.iter_parts()
            assert part.get_param("name", header="content-disposition") == "file"
            filename = part.get_filename()
            requests.append(
                (
                    request.method,
                    path,
                    filename,
                    part.get_content_type(),
                    part.get_payload(decode=True),
                )
            )
            return httpx.Response(201, json={"input": uploads[filename]})
        if path == "/api/providers/sample/jobs":
            requests.append((request.method, path, json.loads(request.content)))
        return backend(request)

    server = "https://backend.example"

    async def submit():
        async with Client(server, transport=httpx.MockTransport(respond)) as client:
            prepared = await client.upload_job_inputs("sample", job, base_dir=job_dir)
            assert prepared is not job
            await client.submit_job("sample", prepared)

    asyncio.run(submit())
    assert job == original
    assert requests == [
        ("GET", "/api/providers/sample/schema", JOB["app_id"]),
        *[
            ("POST", "/api/uploads", name, "application/octet-stream", name.encode())
            for name in filenames
        ],
        (
            "POST",
            "/api/providers/sample/jobs",
            {
                **JOB,
                "parameters": {
                    "image": uploads["single.png"],
                    "images": [uploads["array.png"], uploads["single.png"], url],
                },
                "matrix_axes": {
                    "mode": "cartesian",
                    "axes": [
                        {"field": "image", "values": [uploads["axis.png"]]},
                        {
                            "fields": ["images", "prompt"],
                            "value_set": [[[uploads["group.png"]], "Example"]],
                        },
                    ],
                },
            },
        ),
    ]
    public_requests = requests.copy()
    requests.clear()
    invoke = invoke_backend(monkeypatch, respond)
    assert (
        invoke(["sample", "run", "-c", str(job_file), "--server", server, "--out", str(tmp_path)])
        == 0
    )
    assert requests == public_requests


@pytest.mark.req("SP-GEVANNI-198")
def test_job_upload_replaces_only_file_fields_when_they_share_a_list(tmp_path, monkeypatch):
    """A shared list in a file field, a text field and metadata is uploaded only as a file input."""
    from gevanni_cli import Client

    (tmp_path / "in.bin").write_bytes(b"input bytes")
    files = ["in.bin"]
    job = {
        **JOB,
        "parameters": {"images": files, "captions": files},
        "client_metadata": {"original_paths": files},
    }
    serialized = json.dumps(job)
    job_file = tmp_path / "job.json"
    job_file.write_text(serialized, encoding="utf-8")
    backend = Backend()

    def respond(request):
        if request.url.path == "/api/providers/sample/schema":
            return httpx.Response(
                200,
                json={
                    "properties": {
                        "images": {"items": {"format": "path"}},
                        "captions": {"items": {"type": "string"}},
                    }
                },
            )
        return backend(request)

    server = "https://backend.example"

    async def submit():
        async with Client(server, transport=httpx.MockTransport(respond)) as client:
            prepared = await client.upload_job_inputs("sample", job, base_dir=tmp_path)
            await client.submit_job("sample", prepared)

    asyncio.run(submit())
    invoke = invoke_backend(monkeypatch, respond)
    assert (
        invoke(["sample", "run", "-c", str(job_file), "--server", server, "--out", str(tmp_path)])
        == 0
    )
    assert job == json.loads(serialized)
    library_job, cli_job = [
        body for _, path, _, body in backend.requests if path == "/api/providers/sample/jobs"
    ]
    assert library_job == cli_job
    assert cli_job == {
        **JOB,
        "parameters": {"images": [{"digest": "sha256:asset"}], "captions": ["in.bin"]},
        "client_metadata": {"original_paths": ["in.bin"]},
    }


@pytest.mark.req("SP-GEVANNI-187")
@pytest.mark.req("SP-GEVANNI-198")
def test_cli_and_public_client_submit_remote_inputs_unchanged(tmp_path, monkeypatch):
    """The CLI and library submit public URLs and inline data without uploading them."""
    from gevanni_cli import Client

    job = {
        **JOB,
        "parameters": {
            "images": [
                "HtTp://images.example/Bird.png?color=Sky%2BBlue",
                "data:image/png;base64,QQ==",
            ],
            "reference_url": "HTTPS://images.example/Sample.png",
        },
    }
    job_file = tmp_path / "job.json"
    job_file.write_text(json.dumps(job), encoding="utf-8")
    backend = Backend()
    backend.snapshot["job"] = job

    def respond(request):
        if request.url.path == "/api/providers/sample/schema":
            return httpx.Response(
                200,
                json={
                    "properties": {
                        "images": {"items": {"format": "path"}},
                        "reference_url": {"type": "string", "format": "uri"},
                    }
                },
            )
        return backend(request)

    server = "https://backend.example"

    async def submit():
        async with Client(server, transport=httpx.MockTransport(respond)) as client:
            prepared = await client.upload_job_inputs("sample", job, base_dir=tmp_path)
            await client.submit_job("sample", prepared)

    asyncio.run(submit())
    invoke = invoke_backend(monkeypatch, respond)
    assert (
        invoke(["sample", "run", "-c", str(job_file), "--server", server, "--out", str(tmp_path)])
        == 0
    )
    assert [request for request in backend.requests if request[0] == "POST"] == [
        ("POST", "/api/providers/sample/jobs", None, job),
        ("POST", "/api/providers/sample/jobs", None, job),
    ]


@pytest.mark.req("SP-GEVANNI-198")
@pytest.mark.req("SP-GEVANNI-187")
@pytest.mark.skipif(os.name == "nt", reason="A colon in a local directory name requires POSIX")
def test_client_uses_each_input_schema_to_distinguish_runway_uri_from_file(tmp_path):
    """Pass a declared Runway URI through and upload the same spelling in a path-only field."""
    from gevanni_cli import Client

    source = tmp_path / "runway:/test.mp4"
    source.parent.mkdir()
    source.write_bytes(b"local video")
    spelling = "runway://test.mp4"
    job = {**JOB, "parameters": {"source_path": spelling, "reference": spelling}}
    uploaded = []

    def respond(request):
        if request.url.path == "/api/providers/sample/schema":
            return httpx.Response(
                200,
                json={
                    "properties": {
                        "source_path": {
                            "type": "string",
                            "format": "path",
                            "pattern": r"^runway:\/\/.*",
                        },
                        "reference": {
                            "anyOf": [
                                {"type": "string", "pattern": r"^runway:\/\/.*"},
                                {"type": "string", "format": "path"},
                            ],
                        },
                    },
                },
            )
        assert (request.method, request.url.path) == ("POST", "/api/uploads")
        assert b'name="file"; filename="test.mp4"' in request.content
        assert b"local video" in request.content
        uploaded.append(request)
        return httpx.Response(201, json={"input": {"digest": "sha256:asset"}})

    async def prepare():
        async with Client(
            "https://backend.example", transport=httpx.MockTransport(respond)
        ) as client:
            return await client.upload_job_inputs("sample", job, base_dir=tmp_path)

    prepared = asyncio.run(prepare())
    assert prepared["parameters"] == {
        "source_path": {"digest": "sha256:asset"},
        "reference": spelling,
    }
    assert len(uploaded) == 1


@pytest.mark.req("SP-GEVANNI-198")
@pytest.mark.req("SP-GEVANNI-38")
def test_public_client_resolves_relative_job_inputs_from_the_working_directory(
    tmp_path, monkeypatch
):
    """A relative input uses the working directory when the caller omits base_dir."""
    from gevanni_cli import Client

    monkeypatch.chdir(tmp_path)
    (tmp_path / "in.bin").write_bytes(b"input bytes")
    job = {**JOB, "parameters": {"image": "in.bin"}}
    backend = Backend()

    def respond(request):
        if request.url.path == "/api/providers/sample/schema":
            return httpx.Response(200, json={"properties": {"image": {"format": "path"}}})
        return backend(request)

    async def prepare():
        async with Client(
            "https://backend.example", transport=httpx.MockTransport(respond)
        ) as client:
            return await client.upload_job_inputs("sample", job)

    prepared = asyncio.run(prepare())
    assert prepared["parameters"]["image"] == {"digest": "sha256:asset"}


@pytest.mark.req("SP-GEVANNI-187")
@pytest.mark.skipif(os.name == "nt", reason="Windows can prevent unlinking open files")
def test_job_upload_uses_the_files_opened_before_the_first_post(tmp_path, monkeypatch):
    """Removing the second path during the first upload does not lose its open input."""
    first, second = (tmp_path / name for name in ("first.png", "second.png"))
    first.write_bytes(b"first input")
    second.write_bytes(b"second input")
    job_file = tmp_path / "job.json"
    job_file.write_text(
        json.dumps({**JOB, "parameters": {"images": [first.name, second.name]}}),
        encoding="utf-8",
    )
    posts = []
    uploads = [
        {
            "filename": path.name,
            "cache_id": path.stem,
            "digest": path.stem,
            "mime_type": "image/png",
        }
        for path in (first, second)
    ]

    def respond(request):
        if request.method == "GET":
            assert request.url.path.endswith("/schema")
            return httpx.Response(
                200, json={"properties": {"images": {"items": {"format": "path"}}}}
            )
        posts.append(request.url.path)
        if request.url.path == "/api/uploads":
            if len(posts) == 1:
                assert b"first input" in request.content
                second.unlink()
            else:
                assert b"second input" in request.content
            return httpx.Response(201, json={"input": uploads[len(posts) - 1]})
        assert json.loads(request.content)["parameters"]["images"] == uploads
        return httpx.Response(200, json={"app_id": JOB["app_id"]})

    invoke = invoke_backend(monkeypatch, respond)
    assert (
        invoke(["sample", "validate", "-c", str(job_file), "--server", "https://backend.example"])
        == 0
    )
    assert posts == ["/api/uploads", "/api/uploads", "/api/providers/sample/jobs/validate"]


@pytest.mark.req("SP-GEVANNI-183")
@pytest.mark.req("SP-GEVANNI-23")
def test_connection_settings_and_provider_discovery(monkeypatch, capsys):
    """Discovery uses the selected backend and offline help sends nothing."""
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json={"providers": ["new-provider"]})

    invoke = invoke_backend(monkeypatch, respond)
    monkeypatch.delenv("GEVANNI_SERVER_URL", raising=False)
    with pytest.raises(SystemExit, match="0"):
        invoke(["--help"])
    assert "gev providers" in capsys.readouterr().out
    assert invoke(["providers"]) == 1
    assert "--server" in capsys.readouterr().err
    assert requests == []

    monkeypatch.setenv("GEVANNI_SERVER_URL", "https://stored.example")
    assert invoke(["providers"]) == 0
    assert requests[-1].url.host == "stored.example"
    assert "new-provider" in capsys.readouterr().out
    assert invoke(["providers", "--server", "https://chosen.example"]) == 0
    assert requests[-1].url.host == "chosen.example"


@pytest.mark.req("SP-GEVANNI-119")
@pytest.mark.parametrize(
    ("host", "connection"),
    [
        ("localhost", ("localhost", 8716)),
        ("127.0.0.1", ("127.0.0.1", 8716)),
        ("127.8.0.1", ("127.8.0.1", 8716)),
        ("[::1]", ("::1", 8716)),
        ("backend.example", ("proxy.example", 3128)),
        ("10.0.0.1", ("proxy.example", 3128)),
    ],
)
def test_only_loopback_backends_bypass_the_operating_system_proxy(monkeypatch, host, connection):
    """An OS proxy without exceptions receives requests for other hosts but none for loopback."""
    from gevanni_cli import Client

    # HTTPX reads the Windows and macOS proxy settings through this function.
    monkeypatch.setattr("httpx._utils.getproxies", lambda: {"http": "http://proxy.example:3128"})
    connect = httpcore.AnyIOBackend.connect_tcp
    connections = []

    async def respond(reader, writer):
        await read_request(reader)
        writer.write(b'HTTP/1.1 200 OK\r\nContent-Length: 16\r\n\r\n{"providers":[]}')
        await writer.drain()

    async def list_providers():
        async with backend_socket(respond) as local_port:

            async def connect_locally(backend, host, port, **options):
                connections.append((host, port))
                return await connect(backend, "127.0.0.1", local_port, **options)

            monkeypatch.setattr(httpcore.AnyIOBackend, "connect_tcp", connect_locally)
            async with Client(f"http://{host}:8716") as client:
                return await client.list_providers()

    assert asyncio.run(list_providers()) == {"providers": []}
    assert connections == [connection]


@pytest.mark.req("SP-GEVANNI-198")
@pytest.mark.req("SP-GEVANNI-174")
@pytest.mark.req("SP-GEVANNI-187")
def test_public_client_operations(tmp_path):
    """An alternate command can call the backend with the public client alone."""
    from gevanni_cli import Client

    backend = Backend()
    local_input = tmp_path / "in.bin"
    local_input.write_bytes(b"input bytes")

    async def call():
        async with Client(
            "https://backend.example", transport=httpx.MockTransport(backend)
        ) as client:
            assert (await client.upload_input(local_input))["input"]["digest"] == "sha256:asset"
            assert (await client.list_providers())["providers"][0] == "sample"
            assert (await client.list_models("sample"))["models"] == ["example-model"]
            assert (await client.get_schema("sample", "model/with/slash"))["type"] == "object"
            assert (await client.validate_job("sample", JOB, client_metadata=METADATA))[
                "status"
            ] == "valid"
            assert (await client.submit_job("sample", JOB, client_metadata=METADATA))[
                "id"
            ] == "accepted-id"
            assert (await client.get_job("accepted-id"))["status"] == "completed"
            assert [event async for event in client.iter_events("accepted-id")][0][
                "status"
            ] == "running"
            assert (await client.cancel_job("accepted-id"))["status"] == "cancelled"
            assert (
                b"".join([chunk async for chunk in client.download_artifact("accepted-id", 1, 1)])
                == ARTIFACT
            )
            assert await client.delete_job("accepted-id") == {}
            assert (await client.fal_upload(local_input))["url"].startswith("https://")
            assert (await client.topaz_estimate(JOB))["estimate"] == 1
            assert (await client.topaz_credits())["credits"] == 2

    asyncio.run(call())
    assert [
        body
        for _, path, _, body in backend.requests
        if path.startswith("/api/providers/sample/jobs")
    ] == [{**JOB, "client_metadata": METADATA}, {**JOB, "client_metadata": METADATA}]
    assert "client_metadata" not in JOB


@pytest.mark.req("SP-GEVANNI-174")
def test_fetch_reads_job_state_without_provider_recovery(monkeypatch, capsys):
    """Fetch reads the job state from the backend."""
    requests = []

    def respond(request):
        requests.append((request.method, request.url.path))
        return httpx.Response(200, json={"id": "recorded-id", "status": "completed", "tasks": []})

    invoke = invoke_backend(monkeypatch, respond)
    monkeypatch.setenv("GEVANNI_SERVER_URL", "https://backend.example")
    assert invoke(["sample", "fetch", "--job-id", "recorded-id"]) == 0
    assert json.loads(capsys.readouterr().out)["id"] == "recorded-id"
    assert requests == [("GET", "/api/jobs/recorded-id")]


@pytest.mark.req("SP-GEVANNI-174")
@pytest.mark.req("SP-GEVANNI-199")
def test_fetch_rejects_the_obsolete_recovery_option_before_sending(monkeypatch, capsys):
    """Fetch rejects the retired option before making a backend request."""
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json={"id": "recorded-id", "status": "completed", "tasks": []})

    invoke = invoke_backend(monkeypatch, respond)
    monkeypatch.setenv("GEVANNI_SERVER_URL", "https://backend.example")
    with pytest.raises(SystemExit, match="2"):
        invoke(["sample", "fetch", "--job-id", "recorded-id", "--recover"])
    assert "--recover" in capsys.readouterr().err
    assert requests == []


@pytest.mark.req("SP-GEVANNI-45")
@pytest.mark.req("SP-GEVANNI-51")
@pytest.mark.req("SP-GEVANNI-182")
@pytest.mark.req("SP-GEVANNI-188")
@pytest.mark.req("SP-GEVANNI-197")
@pytest.mark.req("SP-GEVANNI-198")
def test_cli_and_alternate_client_share_requests_and_export(tmp_path, monkeypatch):
    """A disconnected event stream triggers REST and both clients save identical local records."""
    from gevanni_cli import Client

    backend = Backend()
    invoke = invoke_backend(monkeypatch, backend)
    monkeypatch.setenv("GEVANNI_SERVER_URL", "https://backend.example")
    job_file = tmp_path / "job.json"
    job_file.write_text(json.dumps({**JOB, "client_metadata": METADATA}), encoding="utf-8")
    cli_root = tmp_path / "cli"
    assert invoke(["sample", "run", "-c", str(job_file), "--out", str(cli_root)]) == 0
    cli_requests = backend.requests.copy()
    backend.requests.clear()

    async def alternate():
        async with Client("https://backend.example") as client:
            await client.get_schema("sample", JOB["app_id"])
            await client.submit_job("sample", JOB, client_metadata=METADATA)
            async for _ in client.iter_events("accepted-id"):
                pass
            await client.export_job("accepted-id", out=tmp_path / "library")

    asyncio.run(alternate())
    assert backend.requests == cli_requests
    cli_dir = cli_root / "accepted-id"
    library_dir = tmp_path / "library/accepted-id"
    assert (cli_dir / "1-1.glb").read_bytes() == ARTIFACT
    assert (cli_dir / "job.json").read_bytes() == (library_dir / "job.json").read_bytes()
    record = json.loads((cli_dir / "job.json").read_text(encoding="utf-8"))
    assert record["job"] == JOB
    task = record["tasks"][0]
    assert task["parameters"]["seed"] == 9
    assert task["provider_result"]["reference"]["request_id"] == "r-1"
    assert task["provider_result"]["metadata"] == {"duration": 2}
    assert task["attempts"][0]["provider_config_ref"] == "config-id"
    assert task["input_files"] == [{"digest": "sha256:asset"}]
    assert task["artifacts"][0]["sha256"] == hashlib.sha256(ARTIFACT).hexdigest()
    (cli_dir / "1-1.glb").write_bytes(b"user bytes")
    assert invoke(["sample", "export", "--job-id", "accepted-id", "--out", str(cli_root)]) == 1
    assert (cli_dir / "1-1.glb").read_bytes() == b"user bytes"


@pytest.mark.req("SP-GEVANNI-182")
@pytest.mark.req("SP-GEVANNI-188")
@pytest.mark.req("SP-GEVANNI-224")
@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig"])
def test_cli_exports_the_backend_job_record_after_terminal_event(tmp_path, monkeypatch, encoding):
    """Both UTF-8 job encodings get the same redacted record after a terminal event."""
    backend = Backend()
    submitted = {**JOB, "parameters": {"prompt": "Example", "credential": "raw-test-value"}}
    backend.snapshot["job"] = {
        **JOB,
        "parameters": {"prompt": "Example", "credential": "[redacted]"},
    }

    def respond(request):
        if request.url.path.endswith("/events"):
            return httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                content=f"data: {json.dumps(backend.snapshot)}\n\n",
            )
        return backend(request)

    invoke = invoke_backend(monkeypatch, respond)
    monkeypatch.setenv("GEVANNI_SERVER_URL", "https://backend.example")
    job_file = tmp_path / "submitted.json"
    job_file.write_text(json.dumps(submitted), encoding=encoding)
    assert invoke(["sample", "run", "-c", str(job_file), "--out", str(tmp_path)]) == 0
    assert ("POST", "/api/providers/sample/jobs", None, submitted) in backend.requests
    record = json.loads((tmp_path / "accepted-id" / "job.json").read_text(encoding="utf-8"))
    assert record["job"] == backend.snapshot["job"]
    assert (tmp_path / "accepted-id" / "1-1.glb").read_bytes() == ARTIFACT
    assert any(
        method == "GET" and path == "/api/jobs/accepted-id" for method, path, *_ in backend.requests
    )


@pytest.mark.req("SP-GEVANNI-51")
@pytest.mark.req("SP-GEVANNI-188")
@pytest.mark.req("SP-GEVANNI-198")
@pytest.mark.parametrize(
    "format_info",
    [{"mime_type": "image/png"}, {"filename": "accepted-id-1-1.png"}, {"extension_hint": "png"}],
)
def test_export_preserves_format_definition(tmp_path, capsys, monkeypatch, format_info):
    """Export uses the backend's MIME type, filename or extension to name the saved PNG."""
    backend = Backend()
    backend.snapshot["tasks"][0]["artifacts"] = [{"number": 1, "url": "/png", **format_info}]
    invoke = invoke_backend(monkeypatch, backend)
    monkeypatch.setenv("GEVANNI_SERVER_URL", "https://backend.example")

    assert invoke(["sample", "export", "--job-id", "accepted-id", "--out", str(tmp_path)]) == 0
    exported = tmp_path / "accepted-id"
    assert sorted(p.name for p in exported.iterdir()) == ["1-1.png", "job.json"]
    assert (exported / "1-1.png").read_bytes() == ARTIFACT
    record = json.loads((exported / "job.json").read_bytes())
    assert record["tasks"][0]["artifacts"][0]["filename"] == "1-1.png"
    assert str(exported / "1-1.png") in capsys.readouterr().out.splitlines()


@pytest.mark.req("SP-GEVANNI-159")
@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-198")
def test_backend_errors_show_actions_and_fields(tmp_path, capsys, monkeypatch):
    """Backend errors preserve HTTP status, deletion guidance and field-specific corrections."""
    from gevanni_cli import Client, ServiceError

    monkeypatch.setenv("GEVANNI_SERVER_URL", "https://backend.example")
    job = tmp_path / "job.json"
    job.write_text(json.dumps(JOB), encoding="utf-8")

    def respond(request):
        match request.method, request.url.path:
            case "DELETE", "/api/jobs/accepted-id":
                return httpx.Response(409, json={"error": {"message": "Job is running"}})
            case "GET", "/api/providers/sample/schema":
                assert request.url.params["model"] == JOB["app_id"]
                return httpx.Response(
                    200, json={"type": "object", "properties": {"prompt": {"type": "string"}}}
                )
            case "POST", "/api/providers/sample/jobs/validate":
                return httpx.Response(
                    422,
                    json={
                        "error": {
                            "issues": [
                                {
                                    "location": ["elements", 0, "audio"],
                                    "message": "Choose one input",
                                },
                                {"location": [], "message": "Check parameters"},
                            ]
                        }
                    },
                )
            case _:
                pytest.fail(f"Unexpected backend call {request.method} {request.url.path}")

    invoke = invoke_backend(monkeypatch, respond)

    async def client_errors():
        async with Client("https://backend.example") as client:
            with pytest.raises(ServiceError) as conflict:
                await client.delete_job("accepted-id")
            with pytest.raises(ServiceError) as invalid:
                await client.validate_job("sample", JOB)
        assert conflict.value.status_code == 409 and invalid.value.status_code == 422
        return str(conflict.value), str(invalid.value)

    conflict, invalid = asyncio.run(client_errors())
    assert invoke(["sample", "delete", "--job-id", "accepted-id"]) == 1
    deletion = capsys.readouterr()
    assert invoke(["sample", "validate", "-c", str(job)]) == 1
    validation = capsys.readouterr()
    assert all(text in deletion.err for text in ("409", "Job is running", "cancel", "wait"))
    assert "elements[0].audio: Choose one input" in validation.err
    assert ": :" not in validation.err
    assert conflict in deletion.err and invalid in validation.err


@pytest.mark.req("SP-GEVANNI-187")
def test_missing_upload_names_the_local_file(tmp_path, monkeypatch, capsys):
    """An explicit upload failure identifies the missing local file."""
    backend = Backend()
    invoke = invoke_backend(monkeypatch, backend)
    monkeypatch.setenv("GEVANNI_SERVER_URL", "https://backend.example")
    missing = tmp_path / "audio.wav"
    args = ["sample", "upload-input", str(missing)]
    assert invoke(args) == 1
    assert str(missing) in capsys.readouterr().err


@pytest.mark.req("SP-GEVANNI-174")
@pytest.mark.parametrize("operation", ["fetch", "cancel"])
def test_task_errors_and_warnings_keep_their_context(monkeypatch, capsys, operation):
    """Fetch and cancel diagnostics show task numbers, reasons and warnings."""
    task = {
        "number": 3,
        "error": {"message": "Generation failed"},
        "cancellation": {"error": {"message": "Provider is busy"}},
        "helper_warnings": [{"message": "Cache is busy"}],
    }

    def respond(request):
        return httpx.Response(200, json={"id": "job-id", "tasks": [task]})

    invoke = invoke_backend(monkeypatch, respond)
    args = ["sample", operation, "--job-id", "job-id", "--server", "https://backend.example"]
    assert invoke(args) == 1
    expected = capsys.readouterr()
    assert json.loads(expected.out)["tasks"] == [task]
    reason = "Generation failed" if operation == "fetch" else "Provider is busy"
    assert f"Task 3: {reason}" in expected.err and "Task 3: Cache is busy" in expected.err


@pytest.mark.req("SP-GEVANNI-174")
@pytest.mark.parametrize("interrupted", [False, True])
def test_failed_fetch_preserves_job_id_and_recovery_details(monkeypatch, capsys, interrupted):
    """A stopped or disconnected fetch retains the job ID and applicable recovery settings."""

    def respond(request):
        if interrupted:
            raise asyncio.CancelledError
        raise httpx.ConnectError("transport detail")

    invoke = invoke_backend(monkeypatch, respond)
    server = "https://job.example"
    args = ["sample", "fetch", "--job-id", "job-id", "--server", server]

    def fetch():
        if interrupted:
            with pytest.raises(asyncio.CancelledError):
                invoke(args)
        else:
            assert invoke(args) == 1
        return capsys.readouterr()

    expected = fetch()
    assert "job-id" in expected.err and "transport detail" not in expected.err
    if not interrupted:
        assert server in expected.err and "--server" in expected.err


@pytest.mark.req("SP-GEVANNI-45")
@pytest.mark.req("SP-GEVANNI-174")
def test_failed_download_reports_the_accepted_job_without_transport_details(
    tmp_path, monkeypatch, capsys
):
    """A connection lost during export identifies the accepted job and the failed local save."""
    backend = Backend()

    def respond(request):
        if request.url.path.endswith("/artifacts/1"):
            raise httpx.ReadError("transport detail")
        return backend(request)

    invoke = invoke_backend(monkeypatch, respond)
    monkeypatch.setenv("GEVANNI_SERVER_URL", "https://backend.example")
    job = tmp_path / "job.json"
    job.write_text(json.dumps(JOB), encoding="utf-8")
    assert invoke(["sample", "run", "-c", str(job), "--out", str(tmp_path)]) == 1
    error = capsys.readouterr().err
    assert "Job accepted: accepted-id" in error and "save" in error
    assert "download" in error.lower() and "transport detail" not in error
    assert not (tmp_path / "accepted-id").exists()


@pytest.mark.req("SP-GEVANNI-45")
@pytest.mark.req("SP-GEVANNI-188")
@pytest.mark.req("SP-GEVANNI-201")
def test_failed_artifact_stream_leaves_no_partial_export(tmp_path):
    """An interrupted download reports a connection failure and removes its partial output."""
    from gevanni_cli import Client, ServiceConnectionError

    class Interrupted(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b"incomplete content"
            raise httpx.ReadError("Interrupted")

    backend = Backend()

    def respond(request):
        if request.url.path.endswith("/artifacts/1"):
            backend.requests.append((request.method, request.url.path, None, None))
            return httpx.Response(200, stream=Interrupted())
        return backend(request)

    async def export():
        async with Client(
            "https://backend.example", transport=httpx.MockTransport(respond)
        ) as client:
            await client.export_job("accepted-id", out=tmp_path)

    other = tmp_path / "existing.txt"
    other.write_text("keep", encoding="utf-8")
    with pytest.raises(ServiceConnectionError) as failure:
        asyncio.run(export())
    assert failure.value.request_not_sent is False
    assert isinstance(failure.value.__cause__, httpx.ReadError)
    assert [(method, path) for method, path, *_ in backend.requests] == [
        ("GET", "/api/jobs/accepted-id"),
        ("GET", "/api/jobs/accepted-id/tasks/1/artifacts/1"),
    ]
    assert list(tmp_path.iterdir()) == [other]
    assert other.read_text(encoding="utf-8") == "keep"


@pytest.mark.req("SP-GEVANNI-66")
@pytest.mark.req("SP-GEVANNI-183")
@pytest.mark.req("SP-GEVANNI-201")
def test_run_does_not_submit_again_after_losing_the_acceptance(tmp_path, monkeypatch, capsys):
    """A lost acceptance gives a connection diagnostic and exit code 1 after one POST."""
    calls = []

    def respond(request):
        calls.append((request.method, request.url.path))
        if request.method == "POST":
            raise httpx.ReadError("the POST arrived but its response was lost")
        return httpx.Response(200, json={})

    invoke = invoke_backend(monkeypatch, respond)
    config = tmp_path / "job.json"
    config.write_text(json.dumps(JOB), encoding="utf-8")
    server = "http://127.0.0.1:1"
    assert invoke(["sample", "run", "-c", str(config), "--server", server]) == 1
    assert calls == [
        ("GET", "/api/providers/sample/schema"),
        ("POST", "/api/providers/sample/jobs"),
    ]
    error = capsys.readouterr().err
    assert server in error and "--server" in error and "GEVANNI_SERVER_URL" in error
    assert "Job accepted" not in error and "response was lost" not in error


@pytest.mark.req("SP-GEVANNI-183")
@pytest.mark.req("SP-GEVANNI-201")
def test_run_reports_a_connection_failure_if_schema_rejection_is_cut_off(
    tmp_path, monkeypatch, capsys
):
    """A cut-off schema response gets the connection diagnostic before any job is sent."""
    calls = []

    class InterruptedRejection(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b'{"error":'
            raise httpx.RemoteProtocolError("incomplete response body")

    def respond(request):
        calls.append((request.method, request.url.path))
        return httpx.Response(404, stream=InterruptedRejection())

    invoke = invoke_backend(monkeypatch, respond)
    config = tmp_path / "job.json"
    config.write_text(json.dumps(JOB), encoding="utf-8")
    assert invoke(["sample", "run", "-c", str(config), "--server", "http://127.0.0.1"]) == 1
    assert calls == [("GET", "/api/providers/sample/schema")]
    error = capsys.readouterr().err
    assert "Cannot connect to the backend" in error
    assert "Unknown model" not in error


def run_with_events(tmp_path, monkeypatch, event_response, *, lose_status=False):
    backend = Backend()
    calls = []

    def respond(request):
        calls.append((request.method, request.url.path))
        assert request.headers["accept-encoding"] == "identity"
        if request.url.path.endswith("/events"):
            return event_response()
        if lose_status and request.url.path == "/api/jobs/accepted-id":
            raise httpx.ReadError("lost status")
        return backend(request)

    invoke = invoke_backend(monkeypatch, respond)
    config = tmp_path / "job.json"
    config.write_text(json.dumps(JOB), encoding="utf-8")
    args = ["sample", "run", "-c", str(config), "--out", str(tmp_path)]
    return invoke([*args, "--server", "http://127.0.0.1"]), calls


@pytest.mark.req("SP-GEVANNI-66")
@pytest.mark.req("SP-GEVANNI-182")
@pytest.mark.req("SP-GEVANNI-188")
@pytest.mark.req("SP-GEVANNI-198")
@pytest.mark.req("SP-GEVANNI-201")
@pytest.mark.parametrize(
    "events",
    [
        "disconnect",
        "truncated-rejection",
        "wrong-media-type",
        "unavailable",
        "plain-sse",
        "gzip-sse",
        "gzip-json",
    ],
)
def test_run_reads_job_status_and_saves_results_after_sse(tmp_path, monkeypatch, capsys, events):
    """After SSE ends or is unavailable, gev exports the accepted job without a new POST."""

    class InterruptedEvents(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b'data: {"status":"running"}\n\n'
            raise httpx.ReadError("lost event connection")

    class InterruptedRejection(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b'{"error":'
            raise httpx.RemoteProtocolError("incomplete response body")

    def event_response():
        if events == "unavailable":
            return httpx.Response(406)
        if events == "truncated-rejection":
            return httpx.Response(409, stream=InterruptedRejection())
        if events == "disconnect":
            return httpx.Response(
                200, headers={"content-type": "text/event-stream"}, stream=InterruptedEvents()
            )
        if events in {"plain-sse", "gzip-sse"}:
            headers = {"content-type": "text/event-stream"}
            body = b'data: {"status":"completed"}\n\n'
        else:
            headers = {"content-type": "application/json"}
            body = b"{}"
        if events.startswith("gzip-"):
            headers["content-encoding"] = "gzip"
            body = gzip.compress(body)
        return httpx.Response(200, headers=headers, stream=httpx.ByteStream(body))

    code, calls = run_with_events(tmp_path, monkeypatch, event_response)
    assert code == 0
    assert calls == [
        ("GET", "/api/providers/sample/schema"),
        ("POST", "/api/providers/sample/jobs"),
        ("GET", "/api/jobs/accepted-id/events"),
        ("GET", "/api/jobs/accepted-id"),
        ("GET", "/api/jobs/accepted-id/tasks/1/artifacts/1"),
    ]
    output = capsys.readouterr()
    assert "Job accepted: accepted-id" in output.err
    assert json.loads(output.out)["id"] == "accepted-id"
    record = tmp_path / "accepted-id" / "job.json"
    assert json.loads(record.read_text(encoding="utf-8"))["id"] == "accepted-id"
    assert (record.parent / "1-1.glb").read_bytes() == ARTIFACT


@pytest.mark.req("SP-GEVANNI-182")
@pytest.mark.req("SP-GEVANNI-188")
@pytest.mark.req("SP-GEVANNI-198")
def test_run_saves_a_job_whose_prompt_contains_unicode_line_separators(tmp_path, monkeypatch):
    """Unicode separators in a completed job do not prevent gev from saving its artifacts."""
    prompt = "one\u2028two\u2029three\u0085four"
    snapshot = {**Backend().snapshot, "job": {**JOB, "parameters": {"prompt": prompt}}}
    event = f"data: {json.dumps(snapshot, ensure_ascii=False)}\n\n"

    def event_response():
        return httpx.Response(
            200, headers={"content-type": "text/event-stream"}, content=event.encode()
        )

    code, calls = run_with_events(tmp_path, monkeypatch, event_response)
    assert code == 0
    assert [method for method, _ in calls].count("POST") == 1
    assert (tmp_path / "accepted-id" / "1-1.glb").read_bytes() == ARTIFACT


@pytest.mark.req("SP-GEVANNI-182")
@pytest.mark.req("SP-GEVANNI-198")
@pytest.mark.req("SP-GEVANNI-201")
@pytest.mark.parametrize("ending", ["\n", "\r", "\r\n"], ids=["LF", "CR", "CRLF"])
@pytest.mark.parametrize("chunk_size", [1, 4096])
def test_events_end_lines_only_at_cr_lf_or_crlf(ending, chunk_size):
    """Unicode separators stay in event values, even if chunks divide a CRLF or a character."""
    from gevanni_cli import Client

    events = [
        {"status": "running", "message": "one\u2028two\u2029three\u0085four"},
        {"status": "completed"},
    ]
    lines = []
    for event in events:
        # Data on several lines exposes a CRLF that is mistaken for two line endings.
        text = json.dumps(event, ensure_ascii=False, indent=1)
        lines += [": keepalive", *(f"data: {line}" for line in text.split("\n")), ""]
    body = "".join(line + ending for line in lines).encode()

    class Chunks(httpx.AsyncByteStream):
        async def __aiter__(self):
            for start in range(0, len(body), chunk_size):
                yield body[start : start + chunk_size]

    def respond(request):
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, stream=Chunks())

    async def consume():
        async with Client("http://127.0.0.1", transport=httpx.MockTransport(respond)) as client:
            return [event async for event in client.iter_events("job")]

    assert asyncio.run(consume()) == events


@pytest.mark.req("SP-GEVANNI-174")
@pytest.mark.parametrize(
    ("encoding", "prompt"),
    [
        ("utf-8", "\u9ce5 \U0001f426"),
        ("cp932", "\u9ce5 \U0001f426"),
        # Python encodes the wave dash in cp932 as a different character without an error.
        ("cp932", "\u9ce5\u301c"),
        ("cp1252", "\u9ce5 \U0001f426"),
    ],
    ids=["utf-8", "cp932", "cp932-wave-dash", "cp1252"],
)
def test_run_reports_the_saved_values_in_any_stdout_encoding(
    tmp_path, monkeypatch, encoding, prompt
):
    """A saved job exits with 0 and prints its values as JSON, unescaped if stdout is UTF-8."""
    backend = Backend()
    backend.snapshot["tasks"][0]["parameters"]["prompt"] = prompt
    invoke = invoke_backend(monkeypatch, backend)
    config = tmp_path / "job.json"
    config.write_text(json.dumps(JOB), encoding="utf-8")
    stdout = io.TextIOWrapper(io.BytesIO(), encoding=encoding, newline="\n")
    monkeypatch.setattr(sys, "stdout", stdout)
    args = ["sample", "run", "-c", str(config), "--out", str(tmp_path)]
    assert invoke([*args, "--server", "http://127.0.0.1"]) == 0
    stdout.flush()
    printed = stdout.buffer.getvalue().decode(encoding)
    expected = {key: backend.snapshot[key] for key in ("id", "status", "tasks")}
    assert json.loads(printed) == expected
    if encoding == "utf-8":
        assert printed == json.dumps(expected, ensure_ascii=False, indent=2) + "\n"
    assert (tmp_path / "accepted-id" / "1-1.glb").read_bytes() == ARTIFACT


@pytest.mark.req("SP-GEVANNI-174")
@pytest.mark.parametrize("closed", [True, False], ids=["closed", "without-encoding"])
def test_run_succeeds_if_stdout_is_closed_or_has_no_encoding(tmp_path, monkeypatch, closed):
    """A saved job exits with 0 even if stdout is closed or its replacement has no encoding."""
    backend = Backend()
    backend.snapshot["tasks"][0]["parameters"]["prompt"] = "\u9ce5 \U0001f426"
    invoke = invoke_backend(monkeypatch, backend)
    config = tmp_path / "job.json"
    config.write_text(json.dumps(JOB), encoding="utf-8")
    printed = []
    # Python sets sys.stdout to None if its file descriptor is closed at startup.
    stdout = None if closed else SimpleNamespace(write=printed.append)
    monkeypatch.setattr(sys, "stdout", stdout)
    args = ["sample", "run", "-c", str(config), "--out", str(tmp_path)]
    assert invoke([*args, "--server", "http://127.0.0.1"]) == 0
    if not closed:
        expected = {key: backend.snapshot[key] for key in ("id", "status", "tasks")}
        assert "".join(printed) == json.dumps(expected, ensure_ascii=False, indent=2) + "\n"
    assert (tmp_path / "accepted-id" / "1-1.glb").read_bytes() == ARTIFACT


@pytest.mark.req("SP-GEVANNI-66")
@pytest.mark.req("SP-GEVANNI-182")
@pytest.mark.req("SP-GEVANNI-198")
@pytest.mark.req("SP-GEVANNI-201")
@pytest.mark.parametrize(
    ("failure", "diagnostic"),
    [
        ("invalid-event", "SSE data"),
        ("rejection", "409"),
        ("connect", "Cannot connect"),
        ("status", "Cannot connect"),
    ],
)
def test_run_reports_event_and_status_failures_without_retrying(
    tmp_path, monkeypatch, capsys, failure, diagnostic
):
    """gev reports invalid events, rejected requests and failed connections with the job ID."""

    def event_response():
        if failure == "rejection":
            return httpx.Response(409, json={})
        if failure == "connect":
            raise httpx.ConnectError("connection refused")
        if failure == "status":
            return httpx.Response(200, json={})
        return httpx.Response(
            200, headers={"content-type": "text/event-stream"}, content=b"data: []\n\n"
        )

    code, calls = run_with_events(
        tmp_path, monkeypatch, event_response, lose_status=failure == "status"
    )
    assert code == 1
    expected = [
        ("GET", "/api/providers/sample/schema"),
        ("POST", "/api/providers/sample/jobs"),
        ("GET", "/api/jobs/accepted-id/events"),
    ]
    if failure == "status":
        expected.append(("GET", "/api/jobs/accepted-id"))
    assert calls == expected
    error = capsys.readouterr().err
    assert "Job accepted: accepted-id" in error and diagnostic in error
    assert not (tmp_path / "accepted-id").exists()


@pytest.mark.req("SP-GEVANNI-159")
@pytest.mark.req("SP-GEVANNI-174")
@pytest.mark.req("SP-GEVANNI-198")
@pytest.mark.parametrize("deleted", [True, None], ids=["deleted", "empty-response"])
def test_cli_and_client_can_delete_a_job_from_a_retired_provider(monkeypatch, capsys, deleted):
    """Historical job operations use the backend's job endpoint without provider discovery."""
    from gevanni_cli import Client

    requests = []

    def respond(request):
        requests.append((request.method, request.url.path))
        if request.url.path == "/api/providers":
            return httpx.Response(200, json={"providers": ["current-provider"]})
        if deleted is None:
            return httpx.Response(204)
        return httpx.Response(200, json={"deleted": deleted})

    invoke = invoke_backend(monkeypatch, respond)
    monkeypatch.setenv("GEVANNI_SERVER_URL", "https://backend.example")
    assert invoke(["retired-provider", "delete", "--job-id", "historical-job"]) == 0
    assert capsys.readouterr().out == "Job deleted: historical-job\n"

    async def delete():
        async with Client("https://backend.example") as client:
            await client.delete_job("historical-job")

    asyncio.run(delete())
    assert requests == [("DELETE", "/api/jobs/historical-job")] * 2


@pytest.mark.req("SP-GEVANNI-183")
@pytest.mark.req("SP-GEVANNI-198")
@pytest.mark.req("SP-GEVANNI-201")
def test_fetch_reports_connection_and_job_if_only_client_exit_fails(monkeypatch, capsys):
    """gev identifies the backend and the job if the client fails to close after a fetch."""
    backend = Backend()

    async def fail_close(self):
        raise httpx.NetworkError("transport detail")

    monkeypatch.setattr(httpx.MockTransport, "aclose", fail_close)
    invoke = invoke_backend(monkeypatch, backend)
    server = "http://127.0.0.1"
    assert invoke(["sample", "fetch", "--job-id", "accepted-id", "--server", server]) == 1
    output = capsys.readouterr()
    assert "completed" in output.out
    assert "accepted-id" in output.err and server in output.err
    assert "--server" in output.err and "GEVANNI_SERVER_URL" in output.err
    assert "transport detail" not in output.err
    assert [(method, path) for method, path, *_ in backend.requests] == [
        ("GET", "/api/jobs/accepted-id")
    ]


@pytest.mark.req("SP-GEVANNI-182")
@pytest.mark.req("SP-GEVANNI-201")
def test_run_preserves_event_processing_failure_when_closing_stream(tmp_path, monkeypatch, capsys):
    """A missing status in an event stops the job monitor even if the response fails to close."""

    class Event(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b"data: {}\n\n"

        async def aclose(self):
            raise httpx.ReadError("interrupted")

    def response():
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, stream=Event())

    code, calls = run_with_events(tmp_path, monkeypatch, response)
    assert code == 1
    assert "status" in capsys.readouterr().err
    assert calls == [
        ("GET", "/api/providers/sample/schema"),
        ("POST", "/api/providers/sample/jobs"),
        ("GET", "/api/jobs/accepted-id/events"),
    ]
