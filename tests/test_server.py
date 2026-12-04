import json
import os
import sqlite3
from contextlib import closing
from urllib.parse import quote

import httpx
import pytest
from digestore import Store

from gevanni.core import default_registry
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


@pytest.mark.req("SP-GEVANNI-133")
@pytest.mark.parametrize("existing", [False, True], ids=["new-root", "existing-rollback-database"])
def test_job_database_uses_wal_for_new_and_existing_roots(tmp_path, existing):
    """New and existing job databases use WAL on every connection without losing history."""
    from gevanni.server.store import JobStore

    record = {"id": "saved", "accepted_at": "2026-12-04T00:00:00+09:00", "tasks": []}
    if existing:
        store = JobStore(tmp_path)
        store.write(record)
        with closing(sqlite3.connect(store.path)) as db:
            assert db.execute("PRAGMA journal_mode = DELETE").fetchone() == ("delete",)

    store = JobStore(tmp_path)
    with store.connection() as db:
        assert db.execute("PRAGMA journal_mode").fetchone() == ("wal",)
    with closing(sqlite3.connect(store.path)) as db:
        assert db.execute("PRAGMA journal_mode").fetchone() == ("wal",)
        assert db.execute("PRAGMA journal_mode = DELETE").fetchone() == ("delete",)
    with store.connection() as db:
        assert db.execute("PRAGMA journal_mode").fetchone() == ("wal",)
    assert JobStore(tmp_path).records == ({"saved": record} if existing else {})


@pytest.mark.req("SP-GEVANNI-133")
def test_each_job_database_connection_waits_thirty_seconds_for_a_lock(tmp_path):
    """Every new job database connection has a thirty-second lock wait."""
    from gevanni.server.store import JobStore

    store = JobStore(tmp_path)
    with store.connection() as db:
        assert db.execute("PRAGMA busy_timeout").fetchone() == (30_000,)
        db.execute("PRAGMA busy_timeout = 1")
    with store.connection() as db:
        assert db.execute("PRAGMA busy_timeout").fetchone() == (30_000,)


@pytest.mark.req("SP-GEVANNI-87")
@pytest.mark.req("SP-GEVANNI-133")
def test_wal_files_stay_beside_database_while_readers_keep_committed_history(tmp_path):
    """WAL files stay under root, and readers see committed history during a job write."""
    from gevanni.server.store import JobStore

    store = JobStore(tmp_path)
    before = {"id": "saved", "accepted_at": "2026-12-04T00:00:00+09:00", "tasks": []}
    after = {**before, "cancel_requested": True}
    store.write(before)
    with store.connection() as writer:
        store.write_record(writer, after)
        assert sorted(p.name for p in store.path.parent.iterdir()) == [
            "jobs.sqlite3",
            "jobs.sqlite3-shm",
            "jobs.sqlite3-wal",
        ]
        with store.connection() as reader:
            assert [json.loads(row[0]) for row in reader.execute("SELECT record FROM jobs")] == [
                {key: value for key, value in before.items() if key != "tasks"}
            ]
    assert JobStore(tmp_path).records == {"saved": after}


@pytest.mark.req("SP-GEVANNI-64")
def test_lists_and_schemas_use_registered_models_without_credentials(service):
    """All providers expose their own model identifiers and unchanged parameter schemas."""
    response = service.get("/api/providers")
    assert response.status_code == 200
    assert response.json()["providers"] == [p.name for p in default_registry().all()]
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


@pytest.mark.req("SP-GEVANNI-130")
@pytest.mark.parametrize(
    "params,expected_ids",
    [
        ({}, ["other-model", "recent-fal", "gemini", "similar-model", "old-fal"]),
        ({"provider": "fal"}, ["other-model", "recent-fal", "similar-model", "old-fal"]),
        (
            {"provider": "fal", "model": "owner/model.v1"},
            ["recent-fal", "old-fal"],
        ),
        ({"provider": "gemini", "model": "owner/model.v1"}, ["gemini"]),
        ({"provider": "missing"}, []),
        ({"provider": "fal", "model": "missing/model"}, []),
    ],
)
def test_history_filters_persisted_jobs_without_changing_order_or_details(
    tmp_path, params, expected_ids
):
    """Provider and model select exact recorded jobs, preserving newest-first rows and tasks."""
    from gevanni.server import create_app
    from gevanni.server.store import JobStore

    store = JobStore(tmp_path)
    for identifier, provider, model, second in [
        ("recent-fal", "fal", "owner/model.v1", 4),
        ("old-fal", "fal", "owner/model.v1", 1),
        ("gemini", "gemini", "owner/model.v1", 3),
        ("other-model", "fal", "other-model", 5),
        ("similar-model", "fal", "owner/model.v1/extra", 2),
    ]:
        store.change(
            identifier,
            operation="create",
            value={
                "id": identifier,
                "provider": provider,
                "job": {"app_id": model, "parameters": {"prompt": identifier}},
                "accepted_at": f"2026-12-01T00:00:0{second}+00:00",
                "cancel_requested": False,
                "tasks": [
                    {
                        "number": 1,
                        "label": None,
                        "parameters": {"prompt": identifier},
                        "status": "completed",
                        "attempts": [],
                        "provider_result": None,
                        "artifacts": [],
                        "error": None,
                        "cancellation": None,
                        "helper_warnings": [],
                    }
                ],
            },
        )

    def no_requests(request):
        pytest.fail("Reading recorded history must not call a provider")

    with TestClient(create_app(tmp_path, transport=httpx.MockTransport(no_requests))) as client:
        history = client.get("/api/jobs").json()["jobs"]
        assert [row["id"] for row in history] == [
            "other-model",
            "recent-fal",
            "gemini",
            "similar-model",
            "old-fal",
        ]
        response = client.get("/api/jobs", params=params)
        assert response.status_code == 200
        rows = response.json()["jobs"]
        assert [row["id"] for row in rows] == expected_ids
        assert rows == [row for row in history if row["id"] in expected_ids]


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
@pytest.mark.parametrize(
    "filename,mime", [("image.webp", "image/webp"), ("image.png", "image/png")]
)
def test_file_download_mime_is_independent_of_host_associations(
    service, tmp_path, host_mime_types, filename, mime
):
    """Local image downloads return their portable MIME and original bytes on every host."""
    (tmp_path / filename).write_bytes(b"original-file")
    response = service.get(f"/api/files/{filename}")
    assert response.status_code == 200
    assert response.headers["content-type"] == mime
    assert response.content == b"original-file"


@pytest.mark.req("SP-GEVANNI-70")
def test_file_download_refuses_symlinks_and_encoded_traversal(service, tmp_path):
    """File delivery rejects escaped paths and missing files."""
    outside = tmp_path.parent / f"{tmp_path.name}-private.txt"
    outside.write_text("private", encoding="utf-8")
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
