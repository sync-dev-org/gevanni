import asyncio
import base64
import hashlib
import io
import json
from contextlib import contextmanager

import httpx
import pytest
from digestore import Store
from fastapi.testclient import TestClient
from input_schema import STORED_INPUT_SCHEMA

from gevanni.core import APIError, JobValidationError
from gevanni.core.providers import default_registry
from gevanni.core.providers.gemini import GeminiConfig, GeminiProvider
from gevanni.server import GenerationUnit, Job, Session, create_app
from gevanni.server.schema import StoredJob


def descriptor(store, content=b"input", filename="image", mime_type="image/png"):
    result = store.put(io.BytesIO(content))
    return {"digest": f"sha256:{result.sha256}", "filename": filename, "mime_type": mime_type}


def job(parameters, **extra):
    return {"app_id": "gemini-nano-banana-2.1", "parameters": parameters, **extra}


class BorrowingStore(Store):
    """Track paths borrowed from the real store and their lifetime."""

    def __init__(self, root):
        super().__init__(root)
        self.active = 0
        self.borrowed = 0
        self.paths = []

    @contextmanager
    def materialize(self, key, suffix=None):
        self.active += 1
        self.borrowed += 1
        try:
            with super().materialize(key, suffix=suffix) as path:
                self.paths.append(path)
                yield path
        finally:
            self.active -= 1


@pytest.mark.req("SP-GEVANNI-106")
@pytest.mark.req("SP-GEVANNI-35")
@pytest.mark.parametrize(
    "provider,model,field,array",
    [
        ("gemini", "gemini-nano-banana-2.1", "images", True),
        ("gemini", "lyria-3.5", "images", True),
        ("vertex-ai", "gemini-nano-banana-2.1", "images", True),
        ("openai", "gpt-image-2", "image", False),
        ("fal", "alibaba/qwen-image-3/edit", "image_urls", True),
        ("topaz", "topaz/bloom-2", "source_path", False),
    ],
)
def test_stored_inputs_validate_without_credentials_and_keep_original_metadata(
    tmp_path, monkeypatch, provider, model, field, array
):
    """All local input types accept suffixless descriptors without opening a provider."""
    for key in ("GEMINI_API_KEY", "OPENAI_API_KEY", "FAL_KEY", "TOPAZ_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    store = BorrowingStore(tmp_path / "store")
    ref = descriptor(store)
    parameters = {field: [ref] if array else ref}
    if provider != "topaz":
        parameters["prompt"] = "A bird"
    instance = Job.from_mapping({"app_id": model, "parameters": parameters}, base_dir=tmp_path)
    session = Session(provider, store=store)
    assert session.validate(instance).status == "valid"
    plan = session.expand(instance)
    payload = json.loads(plan.units[0].to_json())
    assert {name: payload["job"]["parameters"][name] for name in parameters} == parameters
    assert payload["parameters"][field] == parameters[field]
    assert str(tmp_path / "store") not in json.dumps(payload)
    assert store.active == 0


@pytest.mark.req("SP-GEVANNI-105")
@pytest.mark.req("SP-GEVANNI-106")
@pytest.mark.parametrize(
    "filename,mime_type,suffix",
    [("original.jpeg", "image/jpeg", ".jpeg"), ("image", "image/png", ".png")],
)
def test_materialized_inputs_lend_the_named_extension_only_during_the_read(
    tmp_path, filename, mime_type, suffix
):
    """Stored input reads borrow the original or MIME-derived extension and return the path."""
    store = BorrowingStore(tmp_path / "store")
    ref = descriptor(store, filename=filename, mime_type=mime_type)
    instance = Job.from_mapping(job({"prompt": "Bird", "images": [ref]}), base_dir=tmp_path)
    parameters = Session("gemini", store=store).expand(instance).units[0].parameters
    source = parameters.images[0]
    with source.materialize() as path:
        assert path.is_file()
        assert path.suffix == suffix
        assert path.name != ref["digest"][7:]
        assert path.read_bytes() == b"input"
        assert store.active == 1
    assert not path.exists()
    assert store.active == 0
    assert store.exists(ref["digest"][7:])
    assert source.read_bytes() == b"input"
    assert all(not borrowed.exists() for borrowed in store.paths)


@pytest.mark.req("SP-GEVANNI-105")
@pytest.mark.req("SP-GEVANNI-106")
@pytest.mark.parametrize(
    "filename,mime_type,container",
    [("clip.mov", "video/quicktime", "mov"), ("clip", "video/mp4", "mp4")],
)
def test_video_validation_infers_the_container_from_a_borrowed_input(
    tmp_path, filename, mime_type, container
):
    """Video validation uses the borrowed extension without retaining a path after validation."""
    store = BorrowingStore(tmp_path / "store")
    ref = descriptor(store, filename=filename, mime_type=mime_type)
    instance = Job.from_mapping(
        {
            "app_id": "topaz/proteus",
            "parameters": {
                "source_path": ref,
                "express": True,
                "output_width": 128,
                "output_height": 128,
            },
        },
        base_dir=tmp_path,
    )
    unit = Session("topaz", store=store).expand(instance).units[0]
    assert unit.parameters.source_container == container
    assert store.paths
    assert {path.suffix for path in store.paths} == {f".{container}"}
    assert all(not path.exists() for path in store.paths)
    assert json.loads(unit.to_json())["parameters"]["source_path"] == ref


@pytest.mark.req("SP-GEVANNI-106")
@pytest.mark.req("SP-GEVANNI-56")
@pytest.mark.req("SP-GEVANNI-97")
@pytest.mark.parametrize("format", ["PNG", "JPEG"])
def test_result_helpers_keep_descriptors_and_hashes_and_read_the_borrowed_source(tmp_path, format):
    """Result JSON and embedded metadata retain descriptors; previews read the stored input."""
    from PIL import Image

    from gevanni.helper import write_result_helpers
    from gevanni.server import Artifact, Output, Result

    content = io.BytesIO()
    Image.new("RGB", (8, 6), (12, 100, 75)).save(content, format=format)
    store = BorrowingStore(tmp_path / "store")
    ref = descriptor(
        store, content.getvalue(), mime_type="image/png" if format == "PNG" else "image/jpeg"
    )
    instance = Job.from_mapping(job({"prompt": "Bird", "images": [ref]}), base_dir=tmp_path)
    output = Output(output_dir=tmp_path / "out", slug="bird")
    folder = output.output_dir / "v1-1"
    folder.mkdir(parents=True)
    target = folder / ("bird_v1-1-1.png" if format == "PNG" else "bird_v1-1-1.jpg")
    target.write_bytes(content.getvalue())
    result = Result(
        "accepted", "completed", (Artifact(ref["mime_type"], file_path=target),), take=1
    )
    report = write_result_helpers(
        instance, result, provider="gemini", output=output, folder=folder, store=store
    )
    assert not report.warnings
    record = json.loads((folder / "bird.json").read_text())
    assert record["parameters"]["images"] == [ref]
    assert record["input_files"] == [{"input": ref, "sha256": ref["digest"][7:]}]
    assert "schema_version" not in record
    with Image.open(target) as image:
        image.load()
        embedded = json.loads(
            image.info["gevanni"]
            if format == "PNG"
            else image.getexif().get_ifd(0x8769)[0x9286][8:].decode("ascii")
        )
    assert embedded["schema_version"] == 2
    assert embedded["parameters"]["images"] == [ref]
    assert embedded["input_files"] == record["input_files"]
    assert (folder / f"{target.stem}_diff.jpg").is_file()
    assert store.borrowed > 0
    assert store.active == 0


@pytest.mark.req("SP-GEVANNI-106")
@pytest.mark.parametrize("outcome", ["complete", "failure", "cancel"])
def test_multipart_inputs_keep_original_filename_and_release_on_every_exit(tmp_path, outcome):
    """Multipart preserves metadata and returns leases on completion, failure and cancellation."""
    from gevanni.core.providers.openai import OpenAIConfig

    store = BorrowingStore(tmp_path / "store")
    ref = descriptor(store, b"source image", filename="no-extension")
    sent = []
    entered = asyncio.Event()

    async def respond(request):
        assert store.active > 0
        assert b'filename="no-extension"' in request.content
        assert b"Content-Type: image/png" in request.content
        assert b"source image" in request.content
        sent.append(request)
        entered.set()
        if outcome == "cancel":
            await asyncio.Event().wait()
        if outcome == "failure":
            return httpx.Response(400, json={"error": {"message": "rejected"}})
        return httpx.Response(
            200, json={"data": [{"b64_json": base64.b64encode(b"result").decode()}]}
        )

    async def exercise():
        async with Session(
            "openai",
            store=store,
            config=OpenAIConfig("synthetic", "https://provider.test"),
            transport=httpx.MockTransport(respond),
        ) as session:
            task = asyncio.create_task(
                session.run(
                    Job.from_mapping(
                        {"app_id": "gpt-image-2", "parameters": {"prompt": "Bird", "image": ref}},
                        base_dir=tmp_path,
                    )
                )
            )
            if outcome == "cancel":
                await entered.wait()
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await task
            elif outcome == "failure":
                with pytest.raises(APIError):
                    await task
            else:
                assert (await task).status == "completed"

    asyncio.run(exercise())
    assert sent
    assert store.active == 0


@pytest.mark.req("SP-GEVANNI-106")
@pytest.mark.req("SP-GEVANNI-44")
@pytest.mark.parametrize("grouped", [False, True])
def test_matrix_validates_missing_last_reference_before_any_request_and_preserves_cell_jobs(
    tmp_path, grouped
):
    """All cells validate before sending; paths and descriptors retain their meaning."""
    store = BorrowingStore(tmp_path / "store")
    ref = descriptor(store)
    (tmp_path / "path.png").write_bytes(b"path input")
    missing = {**ref, "digest": "sha256:" + "0" * 64}
    axis = (
        {
            "fields": ["images", "prompt"],
            "value_set": [[[ref], "First"], [None, "Second"], [[missing], "Last"]],
        }
        if grouped
        else {"field": "images", "values": [[ref], None, [missing]]}
    )
    payload = job(
        {"prompt": "Bird", "images": ["path.png"]},
        matrix_axes={"mode": "cartesian", "axes": [axis]},
        output_dir="output",
        slug="bird",
    )
    session = Session("gemini", store=store)
    with pytest.raises(JobValidationError) as error:
        session.expand(Job.from_mapping(payload, base_dir=tmp_path))
    assert any(issue.location[:3] == ("cells", 3, "images") for issue in error.value.issues)
    assert not (tmp_path / "output").exists()
    # Remove the missing final cell and inspect independently executable child jobs.
    if grouped:
        axis["value_set"].pop()
    else:
        axis["values"].pop()

    async def exercise():
        async with session.expand(StoredJob.from_mapping(payload, base_dir=tmp_path)) as units:
            assert units[0].job.parameters["images"] == [ref]
            assert units[1].job.parameters["images"] == ["path.png"]
            first = next((tmp_path / "output/c1-v1-1").glob("*-job.json"))
            assert json.loads(first.read_text())["parameters"]["images"] == [ref]
            assert str(tmp_path / "store") not in units[0].to_json()

    asyncio.run(exercise())
    assert store.active == 0


@pytest.mark.req("SP-GEVANNI-106")
@pytest.mark.req("SP-GEVANNI-64")
def test_local_input_schemas_allow_descriptors_including_nested_fal_fields_without_changing_text(
    tmp_path,
):
    """Local inputs accept descriptors while text retains its original schema."""
    from gevanni.core.providers.fal import FalProvider

    store = Store(tmp_path / "store")
    ref = descriptor(store, filename="video", mime_type="video/mp4")
    instance = Job.from_mapping(
        {
            "app_id": "kling/v4/flash/reference-to-video",
            "parameters": {"prompt": "sha256:" + "b" * 64, "elements": [{"video_url": ref}]},
        },
        base_dir=tmp_path,
    )
    unit = Session("fal", store=store).expand(instance).units[0]
    assert json.loads(unit.to_json())["parameters"]["elements"][0]["video_url"] == ref
    assert unit.parameters.prompt == instance.parameters["prompt"]
    schema = FalProvider.model_for(instance.app_id).model_json_schema()
    assert schema["properties"]["prompt"]["type"] == "string"
    assert "anyOf" not in schema["properties"]["prompt"]
    element = schema["$defs"]["KlingFlashElement"]
    assert any(
        option.get("properties", {}).get("digest")
        for option in element["properties"]["video_url"]["anyOf"]
    )


@pytest.mark.req("SP-GEVANNI-106")
@pytest.mark.req("SP-GEVANNI-64")
@pytest.mark.parametrize("provider", default_registry().all(), ids=lambda value: value.name)
def test_every_model_schema_offers_stored_inputs_alongside_local_paths(provider):
    """Every registered model advertises descriptors wherever it accepts a local file."""
    local_fields = {
        "gemini": {"images", "videos", "documents"},
        "vertex-ai": {"images", "videos", "documents"},
        "openai": {"image", "file"},
        "topaz": {"source_path"},
    }
    missing = []

    def check_input(node, location):
        choices = node.get("anyOf", [node])
        if (
            any(choice.get("type") == "string" for choice in choices)
            and STORED_INPUT_SCHEMA not in choices
        ):
            missing.append(location)
        for choice in choices:
            if "items" in choice:
                check_input(choice["items"], location + "[]")

    def visit(node, location):
        if not isinstance(node, dict):
            return
        for name, field in node.get("properties", {}).items():
            if (
                name.lower().endswith(("url", "urls"))
                if provider.name == "fal"
                else name in local_fields[provider.name]
            ):
                check_input(field, location + "." + name)
        for value in node.values():
            for child in value if isinstance(value, list) else [value]:
                visit(child, location)

    for model in provider.models.values():
        visit(model.model_json_schema(), f"{provider.name}/{model.app_id}")
    assert not missing, "\n".join(missing)


@pytest.mark.req("SP-GEVANNI-106")
@pytest.mark.req("SP-GEVANNI-32")
def test_lyria35_keeps_the_optional_ten_image_limit_for_paths_and_stored_inputs(tmp_path):
    """Lyria 3.5 accepts up to ten mixed image inputs and still allows prompt-only music."""
    store = Store(tmp_path / "store")
    ref = descriptor(store)
    (tmp_path / "image.png").write_bytes(b"input")
    session = Session("gemini", store=store)

    def music(images=None):
        return Job.from_mapping(
            {
                "app_id": "lyria-3.5",
                "parameters": {"prompt": "Music", **({"images": images} if images else {})},
            },
            base_dir=tmp_path,
        )

    assert session.expand(music()).units[0].parameters.images == []
    images = ["image.png", ref] * 5
    assert session.validate(music(images)).status == "valid"
    with pytest.raises(JobValidationError) as error:
        session.validate(music([*images, ref]))
    assert any(issue.location == ("images",) for issue in error.value.issues)
    schema = GeminiProvider.model_for("lyria-3.5").model_json_schema()
    assert schema["properties"]["images"]["maxItems"] == 10
    assert "images" not in schema["required"]


@pytest.mark.req("SP-GEVANNI-106")
def test_video_validation_failure_returns_materialized_files(tmp_path):
    """A failed video metadata read releases every local path borrowed during validation."""
    store = BorrowingStore(tmp_path / "store")
    ref = descriptor(store, b"invalid video", filename="video", mime_type="video/mp4")
    instance = Job.from_mapping(
        {
            "app_id": "topaz/proteus",
            "parameters": {"source_path": ref, "output_width": 128, "output_height": 128},
        },
        base_dir=tmp_path,
    )
    with pytest.raises(JobValidationError):
        Session("topaz", store=store).validate(instance)
    assert store.borrowed > 0
    assert store.active == 0


@pytest.mark.req("SP-GEVANNI-107")
@pytest.mark.req("SP-GEVANNI-70")
@pytest.mark.req("SP-GEVANNI-86")
def test_external_store_inputs_run_and_survive_failure_and_record_deletion(tmp_path, monkeypatch):
    """External descriptors work; escaped paths fail and stored bytes survive record deletion."""
    import time

    monkeypatch.setenv("GEMINI_API_KEY", "synthetic")
    external = tmp_path / "shared"
    root = tmp_path / "root"
    store = Store(external)
    ref = descriptor(store)
    private = tmp_path / "outside.png"
    private.write_bytes(b"private")
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(400, json={"error": {"message": "rejected"}})

    with TestClient(
        create_app(root, store_dir=external, transport=httpx.MockTransport(respond))
    ) as client:
        payload = job({"prompt": "Bird", "images": [ref]}, output_dir="out", slug="bird")
        assert client.post("/api/providers/gemini/jobs/validate", json=payload).status_code == 200
        escaped = {**payload, "parameters": {"prompt": "Bird", "images": [str(private)]}}
        assert client.post("/api/providers/gemini/jobs/validate", json=escaped).status_code == 422
        assert (
            client.post(
                "/api/providers/gemini/jobs/validate", json={**payload, "output_dir": "../out"}
            ).status_code
            == 422
        )
        identifier = client.post("/api/providers/gemini/jobs", json=payload).json()["id"]
        for _ in range(200):
            status = client.get(f"/api/jobs/{identifier}").json()
            if status["status"] != "running":
                break
            time.sleep(0.01)
        assert requests
        assert status["status"] != "running"
        assert status["job"]["parameters"]["images"] == [ref]
        assert client.delete(f"/api/jobs/{identifier}").status_code == 204
    assert store.exists(ref["digest"][7:])


@pytest.mark.req("SP-GEVANNI-106")
@pytest.mark.parametrize(
    "failure", ["missing_store", "missing_file", "bad_digest", "bad_mime", "missing_name"]
)
def test_stored_input_errors_name_the_field_before_sending(tmp_path, failure):
    """Missing stores, objects and malformed metadata reject the corresponding input field."""
    store = Store(tmp_path / "store")
    ref = descriptor(store)
    if failure == "missing_file":
        ref["digest"] = "sha256:" + "0" * 64
    elif failure == "bad_digest":
        ref["digest"] = "sha256:" + "A" * 64
    elif failure == "bad_mime":
        ref["mime_type"] = "video/mp4"
    elif failure == "missing_name":
        del ref["filename"]
    session = Session("gemini", store=None if failure == "missing_store" else store)
    with pytest.raises(JobValidationError) as error:
        session.validate(
            Job.from_mapping(job({"prompt": "Bird", "images": [ref]}), base_dir=tmp_path)
        )
    assert any(issue.location and issue.location[0] == "images" for issue in error.value.issues)


@pytest.mark.req("SP-GEVANNI-69")
@pytest.mark.req("SP-GEVANNI-107")
def test_uploads_deduplicate_content_and_keep_each_upload_metadata(tmp_path):
    """Two services can share an external store while each upload retains its own metadata."""
    root = tmp_path / "service"
    external = tmp_path / "shared"
    with TestClient(create_app(root, store_dir=external)) as client:
        first = client.post("/api/uploads", files={"file": ("image", b"same", "image/png")})
        second = client.post("/api/uploads", files={"file": ("other.jpg", b"same", "image/jpeg")})
    key = hashlib.sha256(b"same").hexdigest()
    assert first.status_code == second.status_code == 201
    assert first.json() == {
        "input": {"digest": f"sha256:{key}", "filename": "image", "mime_type": "image/png"},
        "size_bytes": 4,
    }
    assert second.json()["input"] == {
        "digest": f"sha256:{key}",
        "filename": "other.jpg",
        "mime_type": "image/jpeg",
    }
    assert [p for p in external.rglob("*") if p.is_file()] == [external / key[:2] / key]
    with TestClient(create_app(tmp_path / "second", store_dir=external)) as client:
        payload = job(
            {"prompt": "Bird", "images": [first.json()["input"]]}, output_dir="out", slug="bird"
        )
        assert client.post("/api/providers/gemini/jobs/validate", json=payload).status_code == 200
    assert Store(external).exists(key)


@pytest.mark.req("SP-GEVANNI-106")
@pytest.mark.req("SP-GEVANNI-102")
@pytest.mark.parametrize(
    "provider,model,field,mime_type",
    [
        ("gemini", "gemini-nano-banana-2.1", "images", "image/png"),
        ("gemini", "lyria-3.5", "images", "image/png"),
        ("vertex-ai", "gemini-nano-banana-2.1", "images", "image/png"),
        ("vertex-ai", "gemini-nano-banana-2.1", "videos", "video/mp4"),
        ("vertex-ai", "gemini-nano-banana-2.1", "documents", "application/pdf"),
    ],
)
def test_unit_round_trip_sends_descriptor_bytes_and_mime_without_retaining_a_borrow(
    tmp_path, provider, model, field, mime_type
):
    """Reloaded units send the descriptor's MIME and release the borrowed input after reading."""
    from google.auth.credentials import AnonymousCredentials

    from gevanni.core.providers.vertex_ai import VertexAIConfig

    store = BorrowingStore(tmp_path / "store")
    ref = descriptor(store, b"original input", mime_type=mime_type)
    sent = []

    def respond(request):
        sent.append(json.loads(request.content))
        if provider == "vertex-ai":
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {
                                        "inlineData": {
                                            "mimeType": "image/png",
                                            "data": base64.b64encode(b"result").decode(),
                                        }
                                    }
                                ]
                            }
                        }
                    ],
                },
            )
        return httpx.Response(
            200,
            json={
                "id": "generated",
                "status": "completed",
                "steps": [
                    {
                        "type": "model_output",
                        "content": [
                            {
                                "type": "image",
                                "mime_type": "image/png",
                                "data": base64.b64encode(b"result").decode(),
                            }
                        ],
                    }
                ],
            },
        )

    async def exercise():
        async with Session(
            provider,
            store=store,
            config=(
                GeminiConfig("synthetic", "https://provider.test")
                if provider == "gemini"
                else VertexAIConfig(
                    project="test",
                    base_url="https://provider.test",
                    credentials=AnonymousCredentials(),
                )
            ),
            transport=httpx.MockTransport(respond),
        ) as session:
            instance = Job.from_mapping(
                {"app_id": model, "parameters": {"prompt": "Bird", field: [ref]}},
                base_dir=tmp_path,
            )
            unit = session.expand(instance).units[0]
            restored = GenerationUnit.from_json(unit.to_json(), base_dir=tmp_path)
            result = await session.run_unit(restored)
            assert result.artifacts[0].data == b"result"

    asyncio.run(exercise())
    if provider == "vertex-ai":
        content = sent[0]["contents"][0]["parts"][1]["inlineData"]
        assert content["mimeType"] == mime_type
    else:
        content = sent[0]["input"][0]["content"][1]
        assert content["mime_type"] == mime_type
    assert base64.b64decode(content["data"]) == b"original input"
    assert store.borrowed > 0
    assert store.active == 0
    assert all(not path.exists() for path in store.paths)


@pytest.mark.req("SP-GEVANNI-106")
@pytest.mark.parametrize(
    "model,part_type,field,mime_type",
    [
        ("alibaba/qwen-image-3/edit", None, "image_urls", "image/png"),
        ("fal-ai/nano-banana-pro", "image", "image_url", "image/png"),
        ("fal-ai/nano-banana-pro", "document", "file_url", "application/pdf"),
        ("fal-ai/nano-banana-2", "video", "video_url", "video/mp4"),
        ("fal-ai/nano-banana-2", "audio", "audio_url", "audio/mpeg"),
    ],
)
def test_fal_upload_uses_the_descriptor_filename_and_mime(
    tmp_path, model, part_type, field, mime_type
):
    """fal receives original input names and MIME even when a stored file has no extension."""
    from gevanni.core.providers.fal import FalConfig

    store = BorrowingStore(tmp_path / "store")
    ref = descriptor(store, b"source", filename="original", mime_type=mime_type)
    uploads = []

    def respond(request):
        if request.url.path.endswith("/storage/auth/token"):
            return httpx.Response(
                200,
                json={
                    "token": "synthetic-token",
                    "token_type": "Bearer",
                    "base_url": "https://cdn.test",
                    "expires_at": "2099-01-01T00:00:00+00:00",
                },
            )
        if request.url.host == "v3.fal.media":
            uploads.append(request)
            assert request.headers["X-Fal-File-Name"] == "original"
            assert request.headers["Content-Type"] == mime_type
            assert request.content == b"source"
            return httpx.Response(200, json={"access_url": "https://cdn.test/source"})
        if request.method == "POST":
            body = json.loads(request.content)
            if part_type is None:
                assert body[field] == ["https://cdn.test/source"]
            else:
                if part_type != "audio":
                    assert body["context"][0][field] == "https://cdn.test/source"
                assert body["history"][0]["parts"][0][field] == "https://cdn.test/source"
                assert body["history"][0]["parts"][1]["text"] == "original"
            return httpx.Response(
                200,
                json={
                    "request_id": "generated",
                    "status": "COMPLETED",
                    "response_url": "https://queue.test/result",
                },
            )
        return httpx.Response(200, json={"answer": "complete"})

    async def exercise():
        config = FalConfig(
            api_key="synthetic",
            base_url="https://queue.test",
            upload_base_url="https://storage.test",
        )
        async with Session(
            "fal", store=store, config=config, transport=httpx.MockTransport(respond)
        ) as session:
            parameters = {"prompt": "Bird"}
            if part_type is None:
                parameters[field] = [ref]
            else:
                part = {"type": part_type, field: ref}
                if part_type == "document":
                    part["mime_type"] = mime_type
                parameters.update(
                    context=[] if part_type == "audio" else [part],
                    history=[
                        {"role": "user", "parts": [part, {"type": "text", "text": "original"}]}
                    ],
                )
            instance = Job.from_mapping(
                {"app_id": model, "parameters": parameters},
                base_dir=tmp_path,
            )
            assert (await session.run(instance)).status == "completed"

    asyncio.run(exercise())
    assert uploads
    if part_type is None:
        assert len(uploads) == 1
    assert store.active == 0


@pytest.mark.req("SP-GEVANNI-107")
def test_serve_passes_the_selected_input_store_directory(tmp_path, monkeypatch):
    """The serve option selects an external input store while its default stays under root."""
    import uvicorn
    from typer.testing import CliRunner

    from gevanni.cli import create_app as cli_app

    apps = []
    monkeypatch.setattr(uvicorn, "run", lambda app, **kwargs: apps.append(app))
    for options, expected in [
        ([], tmp_path / "root/store"),
        (["--store-dir", str(tmp_path / "external")], tmp_path / "external"),
    ]:
        result = CliRunner().invoke(
            cli_app(), ["serve", "--root", str(tmp_path / "root"), *options]
        )
        assert result.exit_code == 0, result.output
        with TestClient(apps[-1]) as client:
            ref = client.post(
                "/api/uploads", files={"file": ("image", b"input", "image/png")}
            ).json()["input"]
        assert Store(expected).exists(ref["digest"][7:])


@pytest.mark.req("SP-GEVANNI-106")
@pytest.mark.parametrize(
    "provider,model,parameters,filename",
    [
        ("openai", "gpt-transcribe", {}, "sound.mp3"),
        (
            "topaz",
            "topaz/proteus",
            {"express": True, "output_width": 128, "output_height": 128},
            "movie.mp4",
        ),
    ],
)
def test_descriptor_mime_rejects_unsupported_media_despite_a_supported_filename(
    tmp_path, provider, model, parameters, filename
):
    """A supported filename does not let an explicitly unsupported input MIME pass validation."""
    store = Store(tmp_path / "store")
    ref = descriptor(store, filename=filename, mime_type="image/png")
    field = "file" if provider == "openai" else "source_path"
    instance = Job.from_mapping(
        {"app_id": model, "parameters": {**parameters, field: ref}}, base_dir=tmp_path
    )
    with pytest.raises(JobValidationError):
        Session(provider, store=store).validate(instance)


@pytest.mark.req("SP-GEVANNI-106")
@pytest.mark.req("SP-GEVANNI-107")
@pytest.mark.req("SP-GEVANNI-56")
def test_service_generation_keeps_external_input_descriptors_in_helpers_and_history(
    tmp_path, monkeypatch
):
    """Submitted descriptors survive generation, saved helpers and service history."""
    import time

    from PIL import Image
    from test_library import image_response

    content = io.BytesIO()
    Image.new("RGB", (8, 6), (12, 100, 75)).save(content, format="PNG")
    image = content.getvalue()
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic")
    root = tmp_path / "root"
    store_dir = tmp_path / "shared"

    def respond(request):
        return httpx.Response(200, json=image_response(data=image))

    with TestClient(
        create_app(root, store_dir=store_dir, transport=httpx.MockTransport(respond))
    ) as client:
        ref = client.post("/api/uploads", files={"file": ("image", image, "image/png")}).json()[
            "input"
        ]
        payload = job({"prompt": "Bird", "images": [ref]}, output_dir="out", slug="bird")
        identifier = client.post("/api/providers/gemini/jobs", json=payload).json()["id"]
        for _ in range(200):
            status = client.get(f"/api/jobs/{identifier}").json()
            if status["status"] != "running":
                break
            time.sleep(0.01)
        assert status["status"] == "completed", status
        assert status["generations"][0]["helper_warnings"] == []
        assert status["generations"][0]["job"]["parameters"]["images"] == [ref]
    record = json.loads((root / "out/v1-1/bird.json").read_text())
    assert record["parameters"]["images"] == [ref]
    assert record["input_files"] == [{"input": ref, "sha256": ref["digest"][7:]}]


@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.req("SP-GEVANNI-92")
@pytest.mark.req("SP-GEVANNI-106")
@pytest.mark.parametrize("external", [False, True])
def test_exported_descriptor_jobs_validate_run_and_fetch_with_service_store(
    tmp_path, monkeypatch, external, create_cli
):
    """Exported jobs use one store for CLI validation, generation and helpers."""
    from PIL import Image
    from test_library import image_response
    from typer.testing import CliRunner

    root = tmp_path / "root"
    root.mkdir()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    store_dir = tmp_path / "shared" if external else root / "store"
    store = Store(store_dir)
    content = io.BytesIO()
    Image.new("RGB", (8, 6), (12, 100, 75)).save(content, format="PNG")
    image = content.getvalue()
    ref = descriptor(store, image)
    config = root / "exported.json"
    config.write_text(
        json.dumps(job({"prompt": "Bird", "images": [ref]}, output_dir="out", slug="bird"))
    )
    sent = []

    def respond(request):
        if request.method == "POST":
            sent.append(json.loads(request.content))
        return httpx.Response(200, json=image_response(data=image))

    app = create_cli(root=root, store_dir=store_dir, transport=httpx.MockTransport(respond))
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
    for take in (1,):
        record = json.loads((root / f"out/v1-{take}/bird.json").read_text())
        assert record["parameters"]["images"] == [ref]
        assert record["input_files"] == [{"input": ref, "sha256": ref["digest"][7:]}]
        assert (root / f"out/v1-{take}/bird_v1-{take}-1_diff.jpg").is_file()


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
    store_dir = tmp_path / "shared" if external else root / "store"
    store = Store(store_dir)
    content = io.BytesIO()
    Image.new("RGB", (8, 6), (12, 100, 75)).save(content, format="PNG")
    data = content.getvalue() if valid_image else b"not an image"
    ref = descriptor(store, data)
    config = root / "estimate.json"
    config.write_text(json.dumps({"app_id": "topaz/bloom-2", "parameters": {"source_path": ref}}))
    sent = []

    def respond(request):
        sent.append(request)
        assert request.url.path == "/image/v1/estimate-gen"
        fields = parse_qs(request.content.decode())
        assert (fields["input_width"], fields["input_height"]) == (["8"], ["6"])
        assert fields["seed"] == ["2"]
        return httpx.Response(200, json={"credits": 2})

    monkeypatch.setenv("TOPAZ_API_KEY", "synthetic")
    monkeypatch.setenv("TOPAZ_BASE_URL", "https://topaz.test")
    monkeypatch.chdir(elsewhere)
    result = CliRunner().invoke(
        create_cli(root=root, store_dir=store_dir, transport=httpx.MockTransport(respond)),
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
    assert not list((store_dir / "tmp").glob("*"))
    with store.open(ref["digest"][7:]) as source:
        assert source.read() == data
