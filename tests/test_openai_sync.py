import asyncio
import base64
import json
import mimetypes
from email import policy
from email.parser import BytesParser
from hashlib import sha256

import httpx
import pytest
from task_support import artifact_bytes, run_iterations, run_task

from gevanni.core import (
    APIError,
    InputFile,
    JobValidationError,
    OperationNotSupportedError,
    Session,
    default_registry,
)
from gevanni.core import Job as CoreJob
from gevanni.server import Job

IMAGE_MODELS = (
    "gpt-image-2.6-sunburst",
    "gpt-image-2.6-flare",
    "gpt-image-2.5-sunburst",
    "gpt-image-2.5-flare",
    "gpt-image-2.5-sunburst-2026-09-08",
    "gpt-image-2.5-flare-2026-09-08",
    "gpt-image-2",
    "gpt-image-2-2026-04-21",
)
QUESTIONS = [
    {"type": "predicate", "name": "damaged", "instructions": "Does it report damage?"},
    {
        "type": "choice",
        "instructions": "Choose the route",
        "choices": [{"value": "refund", "description": "Return funds"}, {"value": False}],
    },
    {
        "type": "score",
        "name": "urgency",
        "instructions": "Rate urgency",
        "levels": [{"label": "normal"}, {"label": "urgent", "description": "Handle today"}],
    },
]


@pytest.fixture(autouse=True)
def openai_environment(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "openai-test-secret")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://openai.test/v1/")


def image_response(fmt="png"):
    return {
        "created": 123,
        "output_format": fmt,
        "data": [{"b64_json": base64.b64encode(data).decode()} for data in (b"first", b"second")],
        "usage": {"total_tokens": 30},
    }


def form_parts(request):
    message = BytesParser(policy=policy.default).parsebytes(
        f"Content-Type: {request.headers['content-type']}\r\nMIME-Version: 1.0\r\n\r\n".encode()
        + request.content
    )
    assert message.is_multipart()
    return [
        (part.get_param("name", header="content-disposition"), part)
        for part in message.iter_parts()
    ]


@pytest.mark.req("SP-GEVANNI-79")
@pytest.mark.req("SP-GEVANNI-106")
def test_stored_transcription_uses_portable_audio_extensions(tmp_path, host_mime_types):
    """Stored audio validates and sends its original filename, MIME and bytes on every host."""
    path = tmp_path / "leased-audio"
    path.write_bytes(b"original-audio")
    ref = {
        "digest": f"sha256:{sha256(path.read_bytes()).hexdigest()}",
        "filename": "speech",
        "mime_type": "audio/mpeg",
    }
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json={"text": "Recognized speech"})

    async def exercise():
        def resolve_input(descriptor):
            assert descriptor == ref
            return InputFile(path, descriptor["filename"], descriptor["mime_type"])

        async with Session(
            "openai", input_resolver=resolve_input, transport=httpx.MockTransport(respond)
        ) as session:
            return await session.run(CoreJob(app_id="gpt-transcribe", parameters={"file": ref}))

    result = asyncio.run(exercise())
    [request] = requests
    assert request.url.path == "/v1/audio/transcriptions"
    part = dict(form_parts(request))["file"]
    assert (part.get_filename(), part.get_content_type(), part.get_payload(decode=True)) == (
        "speech",
        "audio/mpeg",
        b"original-audio",
    )
    assert json.loads(asyncio.run(artifact_bytes(result.artifacts[0]))) == {
        "text": "Recognized speech"
    }
    assert not list((tmp_path / "store/tmp").glob("lend-*"))


@pytest.mark.req("SP-GEVANNI-78")
@pytest.mark.req("SP-GEVANNI-35")
@pytest.mark.parametrize("model", IMAGE_MODELS)
def test_image_models_offer_separate_generation_and_edit_inputs_without_credentials(
    monkeypatch, model
):
    """Generation has no source fields; /edit accepts URL inputs and requires an edit source."""
    monkeypatch.delenv("OPENAI_API_KEY")
    session = Session("openai", transport=httpx.MockTransport(lambda request: pytest.fail()))
    provider = next(p for p in default_registry().all() if p.name == "openai")
    generation = provider.model_for(model).model_json_schema()
    editing = provider.model_for(model + "/edit").model_json_schema()
    assert not {"image", "images"} & generation["properties"].keys()
    assert generation["properties"] == {
        name: field
        for name, field in editing["properties"].items()
        if name not in {"image", "images"}
    }
    assert session.validate(Job(app_id=model, parameters={"prompt": "A bird"})).app_id == model
    inputs = {"images": [{"image_url": "https://images.test/input.png"}]}
    assert (
        session.validate(
            Job(app_id=model + "/edit", parameters={"prompt": "A bird", **inputs})
        ).app_id
        == model + "/edit"
    )
    with pytest.raises(JobValidationError):
        session.validate(Job(app_id=model + "/edit", parameters={"prompt": "A bird"}))
    with pytest.raises(JobValidationError):
        session.validate(Job(app_id=model, parameters={"prompt": "A bird", **inputs}))


@pytest.mark.req("SP-GEVANNI-78")
@pytest.mark.req("SP-GEVANNI-45")
@pytest.mark.req("SP-GEVANNI-42")
@pytest.mark.req("SP-GEVANNI-36")
@pytest.mark.req("SP-GEVANNI-49")
@pytest.mark.parametrize("model", IMAGE_MODELS)
@pytest.mark.parametrize("stored", [False])
@pytest.mark.parametrize(
    "fmt,mime,suffix",
    [("png", "image/png", "png"), ("jpeg", "image/jpeg", "jpg"), ("webp", "image/webp", "webp")],
)
def test_image_batch_is_saved_or_returned_separately_from_iterations(
    tmp_path, stored, fmt, mime, suffix, model
):
    """Two iterations send n=2 twice and each returns both decoded images in order."""
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json=image_response(fmt), headers={"X-Request-ID": "image-http"})

    async def exercise():
        async with Session("openai", transport=httpx.MockTransport(respond)) as session:
            return await run_iterations(
                session,
                Job(
                    app_id=model,
                    parameters={"prompt": "A bird", "n": 2, "output_format": fmt},
                    iterations=2,
                ),
            )

    results = asyncio.run(exercise())
    assert len(requests) == 2
    for request in requests:
        assert (request.method, request.url.path) == ("POST", "/v1/images/generations")
        assert json.loads(request.content) == {
            "model": model,
            "prompt": "A bird",
            "n": 2,
            "output_format": fmt,
        }
    for _take, result in enumerate(results, 1):
        assert result.status == "completed"
        assert result.request_id is None
        assert result.reference.model == model
        assert not result.reference.can_fetch and (not result.reference.can_cancel)
        assert result.metadata["request_id"] == "image-http"
        assert result.metadata["usage"] == {"total_tokens": 30}
        assert len(result.artifacts) == 2
        for _batch, (artifact, expected) in enumerate(
            zip(result.artifacts, (b"first", b"second"), strict=True), 1
        ):
            assert artifact.mime_type == mime
            assert asyncio.run(artifact_bytes(artifact)) == expected
    if not stored:
        assert list(tmp_path.iterdir()) == []


@pytest.mark.req("SP-GEVANNI-78")
@pytest.mark.req("SP-GEVANNI-38")
@pytest.mark.parametrize("model", IMAGE_MODELS)
@pytest.mark.parametrize(
    "source,mime_database",
    [("local", "system"), ("local", "builtin"), ("local", "overridden"), ("url", "system")],
)
def test_image_edits_send_local_files_as_multipart_and_public_urls_as_json(
    tmp_path, monkeypatch, source, mime_database, model
):
    """The edit endpoint receives original file bytes or URL references without downloading URLs."""
    if mime_database != "system":
        database = mimetypes.MimeTypes()
        if mime_database == "overridden":
            database.add_type("text/plain", ".webp")
            database.add_type("image/jpeg", ".png")
        monkeypatch.setattr(mimetypes, "_db", database)
    (tmp_path / "input.png").write_bytes(b"source-image")
    (tmp_path / "other.webp").write_bytes(b"other-image")
    inputs = (
        {"image": ["input.png", "other.webp"]}
        if source == "local"
        else {"images": [{"image_url": "https://images.test/input.png"}]}
    )
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json=image_response())

    async def exercise():
        async with Session("openai", transport=httpx.MockTransport(respond)) as session:
            return await run_task(
                session,
                Job.from_mapping(
                    {
                        "app_id": model + "/edit",
                        "parameters": {"prompt": "Paint it blue", "n": 2, **inputs},
                    },
                    base_dir=tmp_path,
                ),
            )

    result = asyncio.run(exercise())
    assert len(requests) == 1
    request = requests[0]
    assert (request.method, request.url.path) == ("POST", "/v1/images/edits")
    if source == "local":
        parts = form_parts(request)
        files = [p for name, p in parts if name == "image[]"]
        assert [
            (p.get_filename(), p.get_content_type(), p.get_payload(decode=True)) for p in files
        ] == [
            ("input.png", "image/png", b"source-image"),
            ("other.webp", "image/webp", b"other-image"),
        ]
        assert {
            name: p.get_payload(decode=True).decode() for name, p in parts if name != "image[]"
        } == {"model": model, "prompt": "Paint it blue", "n": "2", "output_format": "png"}
    else:
        assert json.loads(request.content) == {
            "model": model,
            "prompt": "Paint it blue",
            "n": 2,
            "output_format": "png",
            **inputs,
        }
    first, second = result.artifacts
    assert asyncio.run(artifact_bytes(first)) == b"first"
    assert asyncio.run(artifact_bytes(second)) == b"second"
    assert result.reference.model == model + "/edit"


@pytest.mark.req("SP-GEVANNI-78")
@pytest.mark.parametrize("operation", ["", "/edit"])
@pytest.mark.parametrize(
    "parameters",
    [
        {},
        {"prompt": "x", "n": 0},
        {"prompt": "x", "n": 11},
        {"prompt": "x", "n": True},
        {"prompt": "x", "response_format": "url"},
        {"prompt": "x", "images": []},
        {"prompt": "x", "images": None},
        {"prompt": "x", "image": None},
        {"prompt": "x", "image": []},
        {"prompt": "x", "image": "missing.png"},
        {
            "prompt": "x",
            "image": ["missing.png"],
            "images": [{"image_url": "https://images.test/i.png"}],
        },
        {"prompt": "x", "images": [{"image_url": "file:///etc/hosts"}]},
        {"prompt": "x", "images": [{"image_url": "https://images.test/i.png"}] * 17},
        {"prompt": "x", "output_format": "svg", "n": 2},
        {"prompt": "x", "output_format": "gif"},
        {"prompt": "x", "output_format": "jpeg", "background": "transparent"},
        {"prompt": "x", "output_format": "png", "output_compression": 40},
    ],
)
def test_invalid_image_jobs_fail_before_http(parameters, operation):
    """Invalid counts, ambiguous edit sources and unsupported format combinations never submit."""
    session = Session("openai", transport=httpx.MockTransport(lambda request: pytest.fail()))
    with pytest.raises(JobValidationError) as caught:
        session.validate(Job(app_id=IMAGE_MODELS[0] + operation, parameters=parameters))
    assert "Unknown model" not in repr(caught.value.issues)


@pytest.mark.req("SP-GEVANNI-78")
@pytest.mark.parametrize("model", IMAGE_MODELS)
def test_image_edits_require_exactly_one_valid_input_source(tmp_path, model):
    """Edits accept files or URL references, reject both together, and generation rejects files."""
    image = tmp_path / "input.png"
    image.write_bytes(b"source-image")
    session = Session("openai", transport=httpx.MockTransport(lambda request: pytest.fail()))
    local = {"prompt": "A bird", "image": image}
    session.validate(Job(app_id=model + "/edit", parameters=local))
    for app_id, parameters in (
        (model, local),
        (model + "/edit", local | {"images": [{"image_url": "https://images.test/input.png"}]}),
    ):
        with pytest.raises(JobValidationError):
            session.validate(Job(app_id=app_id, parameters=parameters))


@pytest.mark.req("SP-GEVANNI-79")
@pytest.mark.req("SP-GEVANNI-75")
@pytest.mark.parametrize("explicit_format", [False, True])
def test_transcription_uploads_audio_and_saves_the_entire_json_value(tmp_path, explicit_format):
    """STT sends the local audio with its filename and MIME and preserves text and metadata."""
    (tmp_path / "speech.wav").write_bytes(b"RIFF-audio")
    parameters = {"file": "speech.wav"}
    if explicit_format:
        parameters["response_format"] = "json"
    payload = {
        "text": "こんにちは。\n全文です。",
        "languages": [{"code": "ja"}],
        "usage": {"seconds": 3},
        "extra": [1, False],
    }
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json=payload)

    async def exercise():
        async with Session("openai", transport=httpx.MockTransport(respond)) as session:
            return await run_task(
                session,
                Job.from_mapping(
                    {"app_id": "gpt-transcribe", "parameters": parameters}, base_dir=tmp_path
                ),
            )

    result = asyncio.run(exercise())
    assert len(requests) == 1
    assert (requests[0].method, requests[0].url.path) == ("POST", "/v1/audio/transcriptions")
    parts = dict(form_parts(requests[0]))
    assert parts["model"].get_payload(decode=True) == b"gpt-transcribe"
    assert parts["file"].get_payload(decode=True) == b"RIFF-audio"
    assert parts["file"].get_filename() == "speech.wav"
    assert parts["file"].get_content_type() == "audio/x-wav"
    assert ("response_format" in parts) is explicit_format
    if explicit_format:
        assert parts["response_format"].get_payload(decode=True) == b"json"
    assert result.status == "completed" and result.request_id is None
    (artifact,) = result.artifacts
    assert artifact.mime_type == "application/json"
    assert json.loads(asyncio.run(artifact_bytes(artifact))) == payload


@pytest.mark.req("SP-GEVANNI-79")
@pytest.mark.parametrize(
    "fmt", ["text", "srt", "verbose_json", "vtt", "diarized_json", "unknown", None]
)
def test_unverified_transcription_formats_are_rejected_before_http(tmp_path, fmt):
    """A generic transcription format enum does not enable unsupported gpt-transcribe formats."""
    (tmp_path / "speech.wav").write_bytes(b"RIFF-audio")
    session = Session("openai", transport=httpx.MockTransport(lambda request: pytest.fail()))
    with pytest.raises(JobValidationError) as caught:
        session.validate(
            Job(
                app_id="gpt-transcribe",
                parameters={"file": tmp_path / "speech.wav", "response_format": fmt},
            )
        )
    assert "Unknown model" not in repr(caught.value.issues)


@pytest.mark.req("SP-GEVANNI-80")
@pytest.mark.req("SP-GEVANNI-77")
@pytest.mark.req("SP-GEVANNI-75")
@pytest.mark.parametrize("stored", [False])
def test_luna_routes_questions_to_decisions_and_keeps_refusals_and_usage(tmp_path, stored):
    """Luna accepts either API and a Decisions refusal remains part of the completed JSON value."""
    payload = {
        "model": "gpt-6-luna",
        "answers": [
            {"type": "predicate", "name": "damaged", "probability": 0.95},
            {"type": "refusal", "name": None},
            {"type": "score", "name": "urgency", "score": 1.5, "confidence": 0.8},
        ],
        "usage": {"input_tokens": 42, "output_tokens": 0},
        "extra": {"kept": True},
    }
    requests = []

    def respond(request):
        requests.append(request)
        value = (
            payload
            if request.url.path.endswith("decisions")
            else {"id": "resp-luna", "status": "completed", "model": "gpt-6-luna", "output": []}
        )
        return httpx.Response(200, json=value, headers={"X-Request-ID": "decision-http"})

    async def exercise():
        async with Session("openai", transport=httpx.MockTransport(respond)) as session:
            session.validate(Job(app_id="gpt-6-luna", parameters={"input": "Question"}))
            result = await run_task(
                session,
                Job(
                    app_id="gpt-6-luna",
                    parameters={"input": "Broken screen", "questions": QUESTIONS},
                ),
            )
            answer = await run_task(
                session, Job(app_id="gpt-6-luna", parameters={"input": "Question"})
            )
            return (result, answer)

    result, answer = asyncio.run(exercise())
    assert [r.url.path for r in requests] == ["/v1/decisions", "/v1/responses"]
    assert json.loads(requests[0].content) == {
        "model": "gpt-6-luna",
        "input": "Broken screen",
        "questions": QUESTIONS,
    }
    assert json.loads(requests[1].content) == {
        "model": "gpt-6-luna",
        "input": "Question",
        "background": True,
    }
    assert answer.request_id == "resp-luna"
    assert result.status == "completed" and result.request_id is None
    assert result.metadata["request_id"] == "decision-http"
    assert result.metadata["usage"] == payload["usage"]
    (artifact,) = result.artifacts
    assert artifact.mime_type == "application/json"
    assert json.loads(asyncio.run(artifact_bytes(artifact))) == payload


@pytest.mark.req("SP-GEVANNI-80")
@pytest.mark.parametrize(
    "parameters",
    [
        {"questions": QUESTIONS},
        {"input": "x", "questions": []},
        {"input": "x", "questions": None},
        {"input": "x", "questions": QUESTIONS * 134},
        {"input": "x", "questions": [{"type": "refusal", "instructions": "x"}]},
        {"input": "x", "questions": [{"type": "choice", "instructions": "x"}]},
        {
            "input": "x",
            "questions": [
                {"type": "choice", "instructions": "x", "choices": [{"value": "a"}, {"value": "a"}]}
            ],
        },
        {
            "input": "x",
            "questions": [{"type": "score", "instructions": "x", "levels": [{"label": "only"}]}],
        },
        {"input": "x", "questions": QUESTIONS, "background": True},
    ],
)
def test_invalid_decision_questions_never_submit(parameters):
    """Missing or malformed decision questions and conflicting background fields fail validation."""
    session = Session("openai", transport=httpx.MockTransport(lambda request: pytest.fail()))
    with pytest.raises(JobValidationError):
        session.validate(Job(app_id="gpt-6-luna", parameters=parameters))


@pytest.mark.req("SP-GEVANNI-48")
@pytest.mark.parametrize("api", ["image", "transcription", "decisions"])
def test_sync_results_cannot_be_fetched_or_cancelled(tmp_path, api):
    """HTTP request IDs never become accepted generation IDs for synchronous APIs."""
    (tmp_path / "speech.wav").write_bytes(b"RIFF-audio")
    jobs = {
        "image": Job(app_id=IMAGE_MODELS[0], parameters={"prompt": "x"}),
        "transcription": Job(app_id="gpt-transcribe", parameters={"file": tmp_path / "speech.wav"}),
        "decisions": Job(app_id="gpt-6-luna", parameters={"input": "x", "questions": QUESTIONS}),
    }
    payloads = {
        "image": image_response(),
        "transcription": {"text": "hello"},
        "decisions": {"model": "gpt-6-luna", "answers": [], "usage": {}},
    }
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json=payloads[api], headers={"X-Request-ID": "http-only"})

    async def exercise():
        async with Session("openai", transport=httpx.MockTransport(respond)) as session:
            result = await run_task(session, jobs[api])
            for operation in (session.fetch, session.cancel):
                with pytest.raises(OperationNotSupportedError):
                    await operation(result.reference)

    asyncio.run(exercise())
    assert len(requests) == 1


@pytest.mark.req("SP-GEVANNI-81")
@pytest.mark.req("SP-GEVANNI-53")
@pytest.mark.req("SP-GEVANNI-200")
@pytest.mark.parametrize("api", ["image", "edit", "transcription", "decisions"])
def test_sync_creation_errors_are_parsed_without_retrying(tmp_path, api):
    """All synchronous creation paths preserve error details and submit only once on overload."""
    (tmp_path / "speech.wav").write_bytes(b"RIFF-audio")
    (tmp_path / "image.png").write_bytes(b"image")
    jobs = {
        "image": Job(app_id=IMAGE_MODELS[0], parameters={"prompt": "x"}),
        "edit": Job(
            app_id=IMAGE_MODELS[0] + "/edit",
            parameters={"prompt": "x", "image": tmp_path / "image.png"},
        ),
        "transcription": Job(app_id="gpt-transcribe", parameters={"file": tmp_path / "speech.wav"}),
        "decisions": Job(app_id="gpt-6-luna", parameters={"input": "x", "questions": QUESTIONS}),
    }
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(
            503,
            json={"error": {"code": "server_is_overloaded", "message": "busy openai-test-secret"}},
            headers={"X-Request-ID": "failed-http"},
        )

    async def exercise():
        async with Session("openai", transport=httpx.MockTransport(respond)) as session:
            with pytest.raises(APIError) as caught:
                await run_task(session, jobs[api])
            error = caught.value
            assert (error.status_code, error.code, error.request_id, error.retryable) == (
                503,
                "server_is_overloaded",
                "failed-http",
                True,
            )
            assert error.message == "busy openai-test-secret"

    asyncio.run(exercise())
    assert len(requests) == 1


@pytest.mark.req("SP-GEVANNI-64")
@pytest.mark.req("SP-GEVANNI-187")
@pytest.mark.parametrize("api", ["image", "transcription"])
@pytest.mark.parametrize("outside", ["relative", "absolute", "symlink", "matrix"])
def test_rest_requires_uploaded_sync_inputs(tmp_path, api, outside):
    """Image edits and STT use uploads for base inputs and matrix values."""
    TestClient = pytest.importorskip("fastapi.testclient").TestClient
    from server_fixtures import standard_app, upload_input

    root = tmp_path / "root"
    root.mkdir()
    suffix, field, model = (
        ("png", "image", IMAGE_MODELS[0] + "/edit")
        if api == "image"
        else ("wav", "file", "gpt-transcribe")
    )
    external = tmp_path / f"outside.{suffix}"
    external.write_bytes(b"input")
    inside = root / f"inside.{suffix}"
    inside.write_bytes(b"inside")
    link = root / f"link.{suffix}"
    link.symlink_to(external)
    path = {
        "relative": f"../outside.{suffix}",
        "absolute": str(external),
        "symlink": link.name,
        "matrix": inside.name,
    }[outside]
    parameters = {field: path, **({"prompt": "Edit it"} if api == "image" else {})}
    payload = {"app_id": model, "parameters": parameters}
    if outside == "matrix":
        payload["matrix_axes"] = {
            "mode": "cartesian",
            "axes": [{"field": field, "values": [str(external)]}],
        }
    with TestClient(standard_app(root)) as client:
        ref = upload_input(client, inside)
        if outside == "matrix":
            parameters[field] = ref
        result = client.post("/api/providers/openai/jobs/validate", json=payload)
        assert result.status_code == 422, result.text
        assert "POST /api/uploads" in result.text
        payload.pop("matrix_axes", None)
        parameters[field] = ref
        assert client.post("/api/providers/openai/jobs/validate", json=payload).status_code == 200


@pytest.mark.req("SP-GEVANNI-64")
def test_rest_discovers_sync_models_and_both_luna_input_schemas(tmp_path, monkeypatch):
    """REST exposes image, STT and Decisions fields from the same registered model definitions."""
    TestClient = pytest.importorskip("fastapi.testclient").TestClient
    from server_fixtures import standard_app

    from gevanni.core.providers.openai import OpenAIProvider

    monkeypatch.delenv("OPENAI_API_KEY")
    with TestClient(standard_app(tmp_path)) as client:
        models = client.get("/api/providers/openai/models").json()["models"]
        edits = tuple(model + "/edit" for model in IMAGE_MODELS)
        assert set((*IMAGE_MODELS, *edits, "gpt-transcribe", "gpt-6-luna")) <= set(models)
        assert len(models) == len(set(models))
        for model in (*IMAGE_MODELS, *edits, "gpt-transcribe", "gpt-6-luna"):
            res = client.get("/api/providers/openai/schema", params={"model": model})
            assert res.status_code == 200
            schema = res.json()
            assert schema == OpenAIProvider.model_for(model).model_json_schema()
            fields = schema["properties"]
            if model in IMAGE_MODELS or model in edits:
                assert {"prompt", "n"} <= fields.keys()
                assert fields["n"]["minimum"] == 1 and fields["n"]["maximum"] == 10
                for name in ("image", "images"):
                    if model in IMAGE_MODELS:
                        assert name not in fields
                        continue
                    assert name in fields
                    assert name not in schema["required"]
                    assert "default" not in fields[name]
                    assert {"type": "null"} not in fields[name].get("anyOf", [])
            elif model == "gpt-transcribe":
                assert "file" in schema["required"]
                assert fields["response_format"]["const"] == "json"
            else:
                assert {"input", "questions"} <= fields.keys()
                assert "questions" not in schema["required"]
                assert "default" not in fields["questions"]
                assert fields["questions"]["type"] == "array"
                assert fields["questions"]["minItems"] == 1
                assert fields["questions"]["maxItems"] == 400


@pytest.mark.req("SP-GEVANNI-79")
@pytest.mark.req("SP-GEVANNI-35")
def test_transcription_requires_an_existing_local_audio_file(tmp_path, monkeypatch):
    """Missing, remote and nonaudio inputs fail while local audio validates without credentials."""
    monkeypatch.delenv("OPENAI_API_KEY")
    (tmp_path / "speech.wav").write_bytes(b"RIFF-audio")
    (tmp_path / "image.png").write_bytes(b"image")
    session = Session("openai", transport=httpx.MockTransport(lambda request: pytest.fail()))
    session.validate(Job(app_id="gpt-transcribe", parameters={"file": tmp_path / "speech.wav"}))
    for parameters in (
        {},
        {"file": tmp_path / "missing.wav"},
        {"file": tmp_path / "image.png"},
        {"file": "https://audio.test/speech.wav"},
    ):
        with pytest.raises(JobValidationError):
            session.validate(Job(app_id="gpt-transcribe", parameters=parameters))


@pytest.mark.req("SP-GEVANNI-79")
@pytest.mark.req("SP-GEVANNI-38")
@pytest.mark.parametrize(
    ("filename", "mime_type"),
    [
        ("speech.wav", "audio/wav"),
        ("speech.mp3", "audio/mp3"),
        ("speech.m4a", "audio/x-m4a"),
        ("speech.flac", "audio/x-flac"),
        ("speech.webm", "audio/webm"),
        ("speech.webm", "audio/webm;codecs=opus"),
        # gevanni has no MIME for .mpga, so an upload of it is stored as unidentified bytes.
        ("speech.mpga", "application/octet-stream"),
    ],
)
def test_transcription_accepts_the_same_audio_as_a_path_and_as_an_input_file(
    tmp_path, filename, mime_type
):
    """Supported audio validates by path and under the MIME names that callers attach to it."""
    path = tmp_path / filename
    path.write_bytes(b"audio")
    session = Session("openai", transport=httpx.MockTransport(lambda request: pytest.fail()))
    for file in (path, InputFile(path, filename, mime_type)):
        session.validate(CoreJob(app_id="gpt-transcribe", parameters={"file": file}))


@pytest.mark.req("SP-GEVANNI-79")
@pytest.mark.req("SP-GEVANNI-38")
@pytest.mark.parametrize(
    ("filename", "mime_type"),
    [
        ("speech.aac", "audio/aac"),
        ("speech.aac", "audio/wav"),
        ("speech.wav", "audio/aac"),
        ("speech.wav", "image/png"),
        ("notes.txt", "text/plain"),
        ("speech", "application/octet-stream"),
    ],
)
def test_transcription_rejects_input_files_with_an_unsupported_name_or_mime(
    tmp_path, filename, mime_type
):
    """An input file needs both a supported extension and the MIME of a supported format."""
    path = tmp_path / filename
    path.write_bytes(b"content")
    session = Session("openai", transport=httpx.MockTransport(lambda request: pytest.fail()))
    files = [InputFile(path, filename, mime_type)]
    if path.suffix != ".wav":
        files.append(path)
    for file in files:
        with pytest.raises(JobValidationError) as caught:
            session.validate(CoreJob(app_id="gpt-transcribe", parameters={"file": file}))
        assert [issue.location for issue in caught.value.issues] == [("file",)]


@pytest.mark.req("SP-GEVANNI-79")
@pytest.mark.req("SP-GEVANNI-38")
def test_rest_accepts_a_transcription_upload_labelled_audio_wav(tmp_path):
    """An upload sent with Content-Type audio/wav passes validation for transcription."""
    TestClient = pytest.importorskip("fastapi.testclient").TestClient
    from server_fixtures import standard_app, upload_input

    speech = tmp_path / "speech.wav"
    speech.write_bytes(b"RIFF-audio")
    with TestClient(standard_app(tmp_path / "root")) as client:
        stored = upload_input(client, speech, "audio/wav")
        assert stored["mime_type"] == "audio/wav"
        response = client.post(
            "/api/providers/openai/jobs/validate",
            json={"app_id": "gpt-transcribe", "parameters": {"file": stored}},
        )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "valid"


@pytest.mark.req("SP-GEVANNI-78")
def test_edit_model_without_input_images_says_images_are_needed():
    """An edit job without image or images fails validation with a message naming the inputs."""
    from gevanni.core import JobValidationError, Session
    from gevanni.server import Job

    session = Session("openai", transport=httpx.MockTransport(lambda request: pytest.fail()))
    with pytest.raises(JobValidationError) as caught:
        session.validate(Job(app_id="gpt-image-2/edit", parameters={"prompt": "A robot"}))
    assert any("image or images is required" in issue.message for issue in caught.value.issues)
