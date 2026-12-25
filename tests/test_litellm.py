import asyncio
import base64
import json
from email import policy
from email.parser import BytesParser

import httpx
import pytest
from task_support import artifact_bytes, run_task

from gevanni.core import (
    AcceptedInteractionError,
    APIError,
    GeminiConfig,
    GevanniError,
    InteractionReference,
    InteractionReferenceRequiredError,
    JobValidationError,
    OpenAIConfig,
    Session,
    default_registry,
)
from gevanni.server import Job

GEMINI_IMAGE_MODELS = (
    "gemini-nano-banana-2.1",
    "gemini-nano-banana-3",
    "gemini-3-pro-image",
    "gemini-3.1-flash-lite-image",
)
INTERACTIONS_MODELS = ("gemini-omni-1.2-flash",)
IMAGES_MODELS = (
    "gpt-image-2.6-sunburst",
    "gpt-image-2.6-flare",
    "gpt-image-2.5-sunburst",
    "gpt-image-2.5-flare",
    "gpt-image-2",
)
EDIT_MODELS = tuple(model + "/edit" for model in GEMINI_IMAGE_MODELS + IMAGES_MODELS)
MODELS = GEMINI_IMAGE_MODELS + INTERACTIONS_MODELS + IMAGES_MODELS + EDIT_MODELS
PNG = b"\x89PNG\r\n\x1a\n" + b"generated"
KEY = "litellm-test-secret"


@pytest.fixture(autouse=True)
def litellm_environment(monkeypatch):
    monkeypatch.setenv("LITELLM_API_KEY", KEY)
    monkeypatch.setenv("LITELLM_BASE_URL", "https://litellm.test")
    for name in ("GEMINI_API_KEY", "OPENAI_API_KEY", "OPENAI_BASE_URL"):
        monkeypatch.delenv(name, raising=False)


def providers():
    return {provider.name: provider for provider in default_registry().all()}


def image_response():
    return {
        "created": 123,
        "output_format": "png",
        "data": [{"b64_json": base64.b64encode(b"generated").decode()}],
    }


def respond_to_generation(raw_response):
    def respond(request):
        if request.url.path.endswith("/images/generations") or request.url.path.endswith(
            "/images/edits"
        ):
            return httpx.Response(200, json=image_response())
        if request.url.path.endswith("/cancel"):
            return httpx.Response(200, json={"id": "video-001", "status": "cancelled"})
        if request.method == "GET":
            return httpx.Response(200, json=raw_response("video_get"))
        payload = json.loads(request.content)
        if payload["model"] == "gemini-omni-1.2-flash":
            return httpx.Response(200, json=raw_response("video_create"))
        return httpx.Response(200, json=raw_response("image_create"))

    return respond


def sent_requests(provider, job, respond, *, config=None):
    requests = []

    def record(request):
        requests.append(request)
        return respond(request)

    async def exercise():
        async with Session(
            provider, config=config, transport=httpx.MockTransport(record), poll_interval=0
        ) as session:
            return await run_task(session, job)

    return asyncio.run(exercise()), requests


def form_parts(request):
    message = BytesParser(policy=policy.default).parsebytes(
        f"Content-Type: {request.headers['content-type']}\r\nMIME-Version: 1.0\r\n\r\n".encode()
        + request.content
    )
    assert message.is_multipart()
    return [
        (
            part.get_param("name", header="content-disposition"),
            part.get_filename(),
            part.get_content_type(),
            part.get_payload(decode=True),
        )
        for part in message.iter_parts()
    ]


@pytest.mark.req("SP-GEVANNI-152")
def test_litellm_offers_the_listed_models_with_the_gemini_and_openai_definitions():
    """litellm lists separate image generation and editing models and shares OpenAI definitions."""
    registered = providers()
    litellm = registered["litellm"]
    assert tuple(litellm.models) == MODELS
    for model in INTERACTIONS_MODELS:
        # Same fields, defaults, ranges and validation as gev gemini; only the request mode differs.
        shared = registered["gemini"].model_for(model)
        assert issubclass(litellm.model_for(model), shared)
        assert litellm.model_for(model).model_json_schema() == shared.model_json_schema()
    for model in GEMINI_IMAGE_MODELS:
        schema = litellm.model_for(model).model_json_schema()
        assert set(schema["properties"]) == {"prompt", "n", "aspect_ratio", "image_size"}
        edit = litellm.model_for(model + "/edit").model_json_schema()
        assert set(edit["properties"]) == {"prompt", "image", "n", "aspect_ratio", "image_size"}
        assert "image" in edit["required"]
        assert "default" not in edit["properties"]["image"]
        assert schema["properties"] == {
            key: value for key, value in edit["properties"].items() if key != "image"
        }
        gemini = registered["gemini"].model_for(model).model_json_schema()
        for field in ("aspect_ratio", "image_size"):
            assert schema["properties"][field] == gemini["properties"][field]
            assert field not in schema["required"]
            assert field not in edit["required"]
    for model in IMAGES_MODELS + tuple(model + "/edit" for model in IMAGES_MODELS):
        assert litellm.model_for(model) is registered["openai"].model_for(model)


@pytest.mark.req("SP-GEVANNI-152")
@pytest.mark.parametrize("model", GEMINI_IMAGE_MODELS)
@pytest.mark.parametrize("edit", [False, True], ids=["generation", "editing"])
def test_gemini_image_dimensions_accept_the_gemini_value_ranges(tmp_path, model, edit):
    """Nano Banana generation and editing accept every advertised Gemini ratio and resolution."""
    image = tmp_path / "input.png"
    image.write_bytes(PNG)
    parameters = {"prompt": "A robot"}
    if edit:
        parameters["image"] = image
    app_id = model + "/edit" if edit else model
    schema = providers()["gemini"].model_for(model).model_json_schema()
    session = Session("litellm", transport=httpx.MockTransport(lambda request: pytest.fail()))
    for field in ("aspect_ratio", "image_size"):
        choices = schema["properties"][field]["anyOf"][0]
        for value in choices.get("enum", [choices.get("const")]):
            validated = session.validate(
                Job(app_id=app_id, parameters={**parameters, field: value})
            )
            assert validated.app_id == app_id


@pytest.mark.req("SP-GEVANNI-152")
@pytest.mark.parametrize("model", GEMINI_IMAGE_MODELS)
@pytest.mark.parametrize("edit", [False, True], ids=["generation", "editing"])
@pytest.mark.parametrize("field", ["aspect_ratio", "image_size"])
def test_gemini_image_dimensions_reject_values_outside_the_model_range(
    tmp_path, model, edit, field
):
    """Unsupported ratios and resolutions fail validation before Nano Banana HTTP requests."""
    image = tmp_path / "input.png"
    image.write_bytes(PNG)
    invalid = "2K" if model == "gemini-3.1-flash-lite-image" else "512"
    parameters = {"prompt": "A robot", field: "7:5" if field == "aspect_ratio" else invalid}
    if edit:
        parameters["image"] = image
    session = Session("litellm", transport=httpx.MockTransport(lambda request: pytest.fail()))
    with pytest.raises(JobValidationError) as caught:
        session.validate(Job(app_id=model + "/edit" if edit else model, parameters=parameters))
    assert field in repr(caught.value.issues)


@pytest.mark.req("SP-GEVANNI-152")
@pytest.mark.parametrize("model", GEMINI_IMAGE_MODELS)
@pytest.mark.parametrize("edit", [False, True], ids=["generation", "editing"])
@pytest.mark.parametrize(
    "fields", [("aspect_ratio",), ("image_size",), ("aspect_ratio", "image_size")]
)
def test_gemini_image_dimensions_reach_the_json_or_multipart_request(tmp_path, model, edit, fields):
    """Only supplied Nano Banana dimensions reach the generation JSON or edit multipart body."""
    size = "1K" if model == "gemini-3.1-flash-lite-image" else "4K"
    dimensions = {
        key: value
        for key, value in {"aspect_ratio": "16:9", "image_size": size}.items()
        if key in fields
    }
    parameters = {"prompt": "A robot", **dimensions}
    if edit:
        image = tmp_path / "input.png"
        image.write_bytes(PNG)
        parameters["image"] = image
    _, requests = sent_requests(
        "litellm",
        Job(app_id=model + "/edit" if edit else model, parameters=parameters),
        lambda request: httpx.Response(200, json=image_response()),
    )
    [request] = requests
    expected = {"model": model, "prompt": "A robot", "n": 1, **dimensions}
    if edit:
        assert request.url.path == "/v1/images/edits"
        parts = form_parts(request)
        assert {name: data.decode() for name, filename, _, data in parts if filename is None} == {
            key: str(value) for key, value in expected.items()
        }
        assert ("image[]", "input.png", "image/png", PNG) in parts
    else:
        assert request.url.path == "/v1/images/generations"
        assert json.loads(request.content) == expected


@pytest.mark.req("SP-GEVANNI-152")
@pytest.mark.parametrize("model", MODELS)
def test_listed_models_validate_without_credentials_or_requests(monkeypatch, tmp_path, model):
    """Listed models validate their inputs without an API key, an endpoint or HTTP."""
    monkeypatch.delenv("LITELLM_API_KEY")
    monkeypatch.delenv("LITELLM_BASE_URL")
    session = Session("litellm", transport=httpx.MockTransport(lambda request: pytest.fail()))
    parameters = {"prompt": "A robot"}
    if model.endswith("/edit"):
        image = tmp_path / "input.png"
        image.write_bytes(PNG)
        parameters["image"] = image
    assert session.validate(Job(app_id=model, parameters=parameters)).app_id == model


@pytest.mark.req("SP-GEVANNI-152")
@pytest.mark.parametrize("model", GEMINI_IMAGE_MODELS + IMAGES_MODELS)
def test_generation_rejects_image_inputs_and_editing_requires_them(tmp_path, model):
    """Generation rejects source images, while every /edit model rejects a missing source."""
    image = tmp_path / "input.png"
    image.write_bytes(PNG)
    session = Session("litellm", transport=httpx.MockTransport(lambda request: pytest.fail()))
    for app_id, fields in (
        (model, {"image": image}),
        (model, {"images": [{"image_url": "https://images.test/input.png"}]}),
        (model + "/edit", {}),
        (model + "/edit", {"image": None}),
    ):
        with pytest.raises(JobValidationError):
            session.validate(Job(app_id=app_id, parameters={"prompt": "A robot", **fields}))


@pytest.mark.req("SP-GEVANNI-152")
@pytest.mark.parametrize(
    "model",
    [
        "gemini-3.8-flash-tts",
        "gemini-3.1-flash-image",
        "lyria-3.5",
        "gpt-6.3-astra",
        "gpt-6.2-astra",
        "gpt-image-2.5-flare-2026-09-08",
        "gpt-transcribe",
    ],
)
def test_models_outside_the_list_are_rejected_before_http(model):
    """Models that litellm does not list fail validation and never reach the endpoint."""
    session = Session("litellm", transport=httpx.MockTransport(lambda request: pytest.fail()))
    with pytest.raises(JobValidationError):
        session.validate(Job(app_id=model, parameters={"prompt": "A robot"}))


@pytest.mark.req("SP-GEVANNI-152")
@pytest.mark.req("SP-GEVANNI-189")
@pytest.mark.parametrize("model", INTERACTIONS_MODELS)
def test_interactions_models_send_the_gemini_request_with_the_google_key_header(
    raw_response, model
):
    """LiteLLM sends the shared Interactions fields and requests the video inline."""
    job = Job(app_id=model, parameters={"prompt": "A camera move", "seed": 7})
    respond = respond_to_generation(raw_response)
    _, gemini = sent_requests(
        "gemini",
        job,
        respond,
        config=GeminiConfig(api_key="gemini-key", base_url="https://gemini.test"),
    )
    _, requests = sent_requests("litellm", job, respond)
    create = requests[0]
    assert (create.method, str(create.url)) == ("POST", "https://litellm.test/v1beta/interactions")
    expected = json.loads(gemini[0].content)
    # litellm waits for Omni in the creating request instead of storing a background interaction.
    expected.pop("background", None)
    expected.pop("store", None)
    assert expected["response_format"].pop("delivery") == "uri"
    assert json.loads(create.content) == expected
    assert create.headers["x-goog-api-key"] == KEY
    assert "authorization" not in create.headers
    assert "x-litellm-model" not in create.headers


@pytest.mark.req("SP-GEVANNI-152")
@pytest.mark.req("SP-GEVANNI-47")
@pytest.mark.req("SP-GEVANNI-67")
@pytest.mark.req("SP-GEVANNI-109")
@pytest.mark.parametrize("deployment", [None, "deployment-123", "deployment/us + east"])
def test_omni_polling_and_cancellation_use_the_accepted_deployment(raw_response, deployment):
    """Polling and cancellation route to the accepted deployment, or the model without a header."""
    respond = respond_to_generation(raw_response)
    requests = []

    def record(request):
        requests.append(request)
        response = respond(request)
        if request.url.path == "/v1beta/interactions" and deployment is not None:
            response.headers["x-litellm-model-id"] = deployment
        return response

    notices = []

    async def exercise():
        async with Session(
            "litellm", transport=httpx.MockTransport(record), poll_interval=0
        ) as session:
            result = await session.run(
                Job(app_id="gemini-omni-1.2-flash", parameters={"prompt": "A camera"}),
                on_event=notices.append,
            )
            cancelled = await session.cancel(result.reference)
        return result, cancelled

    result, cancelled = asyncio.run(exercise())
    assert [event.kind for event in notices] == ["accepted", "submitted", "finished"]
    assert all(event.result.reference.deployment_id == deployment for event in notices)
    assert result.reference.deployment_id == cancelled.reference.deployment_id == deployment
    assert [(r.method, r.url.path) for r in requests] == [
        ("POST", "/v1beta/interactions"),
        ("GET", "/v1beta/interactions/video-001"),
        ("POST", "/v1beta/interactions/video-001/cancel"),
    ]
    route = deployment or "gemini-omni-1.2-flash"
    assert [dict(r.url.params) for r in requests] == [{}, {"model": route}, {"model": route}]
    assert [r.headers.get("x-litellm-model") for r in requests] == [
        None,
        route,
        route,
    ]
    assert all(r.headers["x-goog-api-key"] == KEY for r in requests)
    assert all("authorization" not in r.headers for r in requests)
    assert (result.status, result.artifacts[0].mime_type) == ("completed", "video/mp4")
    assert cancelled.status == "cancelled"
    assert result.reference.model == "gemini-omni-1.2-flash"
    if deployment is not None:
        assert httpx.URL(result.reference.status_url).params["model"] == deployment
        assert httpx.URL(result.reference.cancel_url).params["model"] == deployment


@pytest.mark.req("SP-GEVANNI-152")
@pytest.mark.req("SP-GEVANNI-47")
@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.req("SP-GEVANNI-67")
def test_malformed_create_output_preserves_the_accepted_deployment():
    """A completed create response with malformed media still identifies the accepted generation."""
    routed = []

    def respond(request):
        if request.url.path.endswith("/accepted-video/cancel"):
            routed.append(request)
            return httpx.Response(200, json={"id": "accepted-video", "status": "cancelled"})
        if request.method == "GET":
            routed.append(request)
            return httpx.Response(200, json={"id": "accepted-video", "status": "in_progress"})
        return httpx.Response(
            200,
            headers={"x-litellm-model-id": "deployment/us east"},
            json={
                "id": "accepted-video",
                "status": "completed",
                "steps": [{"type": "model_output", "content": [{"type": "video", "data": "!"}]}],
            },
        )

    async def exercise():
        async with Session("litellm", transport=httpx.MockTransport(respond)) as session:
            for observe in (False, True):
                notices = []
                with pytest.raises(AcceptedInteractionError) as failure:
                    await session.run(
                        Job(app_id="gemini-omni-1.2-flash", parameters={"prompt": "A camera"}),
                        on_event=notices.append if observe else None,
                    )
                error = failure.value
                assert error.request_id == "accepted-video"
                assert error.status == error.result.provider_status == "completed"
                assert error.reference.deployment_id == "deployment/us east"
                assert error.reference.model == "gemini-omni-1.2-flash"
                for path, url in (
                    ("v1beta/interactions/accepted-video", error.reference.status_url),
                    ("v1beta/interactions/accepted-video/cancel", error.reference.cancel_url),
                ):
                    assert httpx.URL(url).path == path
                    assert httpx.URL(url).params["model"] == "deployment/us east"
                if observe:
                    assert [event.kind for event in notices] == ["accepted", "finished"]
                    assert all(event.result.reference == error.reference for event in notices)
                    assert (await session.fetch(error.reference)).status == "in_progress"
                    assert (await session.cancel(error.reference)).status == "cancelled"

    asyncio.run(exercise())
    assert [request.method for request in routed] == ["GET", "POST"]
    for request in routed:
        assert (
            request.url.params["model"]
            == request.headers["x-litellm-model"]
            == "deployment/us east"
        )


@pytest.mark.req("SP-GEVANNI-152")
@pytest.mark.req("SP-GEVANNI-47")
def test_retained_references_fetch_and_cancel_in_a_fresh_session_but_bare_ids_do_not():
    """A reference with its model routes later operations; a bare ID cannot name the model."""
    requests = []

    def respond(request):
        requests.append(request)
        status = "cancelled" if request.url.path.endswith("/cancel") else "in_progress"
        return httpx.Response(200, json={"id": "video-001", "status": status})

    async def exercise():
        async with Session("litellm", transport=httpx.MockTransport(respond)) as session:
            for operation in (session.fetch, session.cancel):
                with pytest.raises(InteractionReferenceRequiredError):
                    await operation("video-001")
            assert requests == []
            reference = InteractionReference("video-001", model="gemini-omni-1.2-flash")
            return await session.fetch(reference), await session.cancel(reference)

    fetched, cancelled = asyncio.run(exercise())
    assert (fetched.status, cancelled.status) == ("in_progress", "cancelled")
    assert [(r.method, r.url.path, r.headers["x-litellm-model"]) for r in requests] == [
        ("GET", "/v1beta/interactions/video-001", "gemini-omni-1.2-flash"),
        ("POST", "/v1beta/interactions/video-001/cancel", "gemini-omni-1.2-flash"),
    ]
    assert all(dict(r.url.params) == {"model": "gemini-omni-1.2-flash"} for r in requests)


@pytest.mark.req("SP-GEVANNI-152")
@pytest.mark.req("SP-GEVANNI-47")
def test_polling_names_the_requested_model_when_the_response_reports_another(raw_response):
    """The model name sent at creation stays in the reference and the x-litellm-model header."""
    requests = []

    def respond(request):
        requests.append(request)
        payload = raw_response("video_get" if request.method == "GET" else "video_create")
        return httpx.Response(200, json={**payload, "model": "upstream-omni-preview"})

    async def exercise():
        async with Session(
            "litellm", transport=httpx.MockTransport(respond), poll_interval=0
        ) as session:
            return await run_task(
                session, Job(app_id="gemini-omni-1.2-flash", parameters={"prompt": "A camera"})
            )

    result = asyncio.run(exercise())
    assert requests[1].headers["x-litellm-model"] == "gemini-omni-1.2-flash"
    assert result.reference.model == "gemini-omni-1.2-flash"


@pytest.mark.req("SP-GEVANNI-152")
@pytest.mark.parametrize("model", IMAGES_MODELS)
def test_image_generation_sends_the_openai_request_with_a_bearer_key(model):
    """GPT Image generation posts the gev openai body to v1/images/generations with Bearer."""
    job = Job(app_id=model, parameters={"prompt": "A robot", "size": "1024x1024"})
    respond = lambda request: httpx.Response(200, json=image_response())  # noqa: E731
    _, openai = sent_requests(
        "openai",
        job,
        respond,
        config=OpenAIConfig(api_key="openai-key", base_url="https://openai.test/v1"),
    )
    result, requests = sent_requests("litellm", job, respond)
    assert [(r.method, str(r.url)) for r in requests] == [
        ("POST", "https://litellm.test/v1/images/generations")
    ]
    assert json.loads(requests[0].content) == json.loads(openai[0].content)
    assert requests[0].headers["authorization"] == f"Bearer {KEY}"
    assert "x-goog-api-key" not in requests[0].headers
    [artifact] = result.artifacts
    assert artifact.mime_type == "image/png"
    assert asyncio.run(artifact_bytes(artifact)) == b"generated"


@pytest.mark.req("SP-GEVANNI-152")
@pytest.mark.parametrize("model", IMAGES_MODELS)
def test_image_edits_send_the_openai_multipart_request_with_a_bearer_key(tmp_path, model):
    """GPT Image edits post the gev openai multipart parts to v1/images/edits with Bearer."""
    (tmp_path / "input.png").write_bytes(b"source-image")
    job = Job.from_mapping(
        {
            "app_id": model + "/edit",
            "parameters": {"prompt": "Paint it blue", "image": ["input.png"]},
        },
        base_dir=tmp_path,
    )
    respond = lambda request: httpx.Response(200, json=image_response())  # noqa: E731
    _, openai = sent_requests(
        "openai",
        job,
        respond,
        config=OpenAIConfig(api_key="openai-key", base_url="https://openai.test/v1"),
    )
    result, requests = sent_requests("litellm", job, respond)
    assert [(r.method, str(r.url)) for r in requests] == [
        ("POST", "https://litellm.test/v1/images/edits")
    ]
    assert form_parts(requests[0]) == form_parts(openai[0])
    assert ("image[]", "input.png", "image/png", b"source-image") in form_parts(requests[0])
    assert ("model", None, "text/plain", model.encode()) in form_parts(requests[0])
    assert requests[0].headers["authorization"] == f"Bearer {KEY}"
    assert "x-goog-api-key" not in requests[0].headers
    [artifact] = result.artifacts
    assert asyncio.run(artifact_bytes(artifact)) == b"generated"
    assert result.reference.model == model + "/edit"


@pytest.mark.req("SP-GEVANNI-152")
@pytest.mark.parametrize("model", IMAGES_MODELS)
def test_image_edits_send_url_references_as_json(model):
    """A GPT Image /edit model posts URL references and the upstream model name as JSON."""
    parameters = {"prompt": "Paint it blue", "images": [{"image_url": "https://images.test/i.png"}]}
    result, requests = sent_requests(
        "litellm",
        Job(app_id=model + "/edit", parameters=parameters),
        lambda request: httpx.Response(200, json=image_response()),
    )
    [request] = requests
    assert (request.method, str(request.url)) == ("POST", "https://litellm.test/v1/images/edits")
    assert json.loads(request.content) == {
        "model": model,
        "n": 1,
        "output_format": "png",
        **parameters,
    }
    assert request.headers["authorization"] == f"Bearer {KEY}"
    assert result.reference.model == model + "/edit"


@pytest.mark.req("SP-GEVANNI-147")
@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.parametrize("missing", ["LITELLM_API_KEY", "LITELLM_BASE_URL"])
@pytest.mark.parametrize("value", [None, "", "   "])
def test_missing_key_or_endpoint_fails_without_http(monkeypatch, missing, value):
    """There is no default endpoint: a missing key or base URL stops generation before HTTP."""
    if value is None:
        monkeypatch.delenv(missing)
    else:
        monkeypatch.setenv(missing, value)

    async def exercise():
        async with Session(
            "litellm", transport=httpx.MockTransport(lambda request: pytest.fail())
        ) as session:
            with pytest.raises(GevanniError, match=f"{missing} is required"):
                await run_task(
                    session, Job(app_id="gemini-nano-banana-2.1", parameters={"prompt": "A robot"})
                )

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.req("SP-GEVANNI-37")
@pytest.mark.parametrize("explicit", ["none", "key", "url", "both"])
def test_connection_settings_override_only_supplied_environment_fields(raw_response, explicit):
    """A caller's key and base URL independently replace the environment values."""
    from gevanni.core import LiteLLMConfig
    from gevanni.core.providers.litellm import LiteLLMConfig as Settings

    assert LiteLLMConfig is Settings
    config = LiteLLMConfig(
        api_key="explicit-key" if explicit in {"key", "both"} else None,
        base_url="https://explicit.test/proxy/" if explicit in {"url", "both"} else None,
    )
    _, requests = sent_requests(
        "litellm",
        Job(app_id="gemini-omni-1.2-flash", parameters={"prompt": "A robot"}),
        respond_to_generation(raw_response),
        config=config,
    )
    base = (
        "https://explicit.test/proxy/" if explicit in {"url", "both"} else "https://litellm.test/"
    )
    key = "explicit-key" if explicit in {"key", "both"} else KEY
    assert str(requests[0].url) == base + "v1beta/interactions"
    assert requests[0].headers["x-goog-api-key"] == key
    assert "explicit-key" not in repr(config)


@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.parametrize("model", ["gemini-nano-banana-2.1", "gpt-image-2"])
def test_api_errors_preserve_the_litellm_response(model):
    """An API failure preserves the LiteLLM code, message and request ID."""
    from gevanni.core import LiteLLMConfig

    echoed = f"{KEY} explicit-key"

    def respond(request):
        return httpx.Response(
            401,
            json={"error": {"code": f"code-{echoed}", "message": echoed}},
            headers={"x-request-id": f"request-{echoed}"},
        )

    async def exercise():
        async with Session(
            "litellm",
            config=LiteLLMConfig(api_key="explicit-key"),
            transport=httpx.MockTransport(respond),
        ) as session:
            with pytest.raises(APIError) as caught:
                await run_task(session, Job(app_id=model, parameters={"prompt": "A robot"}))
            return caught.value

    error = asyncio.run(exercise())
    assert error.status_code == 401
    assert (error.code, error.message, error.request_id) == (
        f"code-{echoed}",
        echoed,
        f"request-{echoed}",
    )


@pytest.mark.req("SP-GEVANNI-152")
def test_rest_discovery_lists_litellm_models_with_the_shared_schemas(tmp_path, monkeypatch):
    """REST lists litellm and its models with the same JSON Schema as gev gemini and gev openai."""
    TestClient = pytest.importorskip("fastapi.testclient").TestClient
    from server_fixtures import standard_app

    monkeypatch.delenv("LITELLM_API_KEY")
    registered = providers()
    with TestClient(standard_app(tmp_path)) as client:
        assert "litellm" in client.get("/api/providers").json()["providers"]
        assert client.get("/api/providers/litellm/models").json()["models"] == list(MODELS)
        for model in (
            INTERACTIONS_MODELS + IMAGES_MODELS + tuple(model + "/edit" for model in IMAGES_MODELS)
        ):
            source = registered["gemini" if model in INTERACTIONS_MODELS else "openai"]
            response = client.get("/api/providers/litellm/schema", params={"model": model})
            assert response.status_code == 200
            assert response.json() == source.model_for(model).parameter_schema()


@pytest.mark.req("SP-GEVANNI-152")
@pytest.mark.req("SP-GEVANNI-64")
@pytest.mark.req("SP-GEVANNI-165")
def test_rest_schema_declares_the_number_of_reference_images_for_nano_banana_edits(tmp_path):
    """REST declares 1–16 reference images for each Nano Banana edit and 1–10 outputs."""
    TestClient = pytest.importorskip("fastapi.testclient").TestClient
    from server_fixtures import standard_app

    with TestClient(standard_app(tmp_path)) as client:
        for model in GEMINI_IMAGE_MODELS:
            response = client.get(
                "/api/providers/litellm/schema", params={"model": model + "/edit"}
            )
            assert response.status_code == 200
            fields = response.json()["properties"]
            [references] = [
                choice for choice in fields["image"]["anyOf"] if choice["type"] == "array"
            ]
            assert (references.get("minItems"), references.get("maxItems")) == (1, 16), model
            assert (fields["n"]["minimum"], fields["n"]["maximum"]) == (1, 10)


@pytest.mark.req("SP-GEVANNI-152")
@pytest.mark.req("SP-GEVANNI-211")
@pytest.mark.parametrize("model", GEMINI_IMAGE_MODELS)
def test_gemini_image_models_use_the_images_api_with_a_bearer_key(model):
    """litellm serves Gemini image models as image_generation, so they post to v1/images."""
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json={"data": [{"b64_json": base64.b64encode(PNG).decode()}]})

    async def exercise():
        async with Session("litellm", transport=httpx.MockTransport(respond)) as session:
            return await run_task(
                session, Job(app_id=model, parameters={"prompt": "A robot", "n": 2})
            )

    result = asyncio.run(exercise())
    assert [(r.method, str(r.url)) for r in requests] == [
        ("POST", "https://litellm.test/v1/images/generations")
    ]
    assert json.loads(requests[0].content) == {"model": model, "prompt": "A robot", "n": 2}
    assert requests[0].headers["authorization"] == f"Bearer {KEY}"
    assert "x-goog-api-key" not in requests[0].headers
    [artifact] = result.artifacts
    assert artifact.mime_type == "image/png"
    assert asyncio.run(artifact_bytes(artifact)) == PNG


@pytest.mark.req("SP-GEVANNI-152")
@pytest.mark.req("SP-GEVANNI-211")
@pytest.mark.parametrize("model", GEMINI_IMAGE_MODELS)
def test_gemini_image_references_post_multipart_edits_with_a_bearer_key(tmp_path, model):
    """Reference images send the prompt and image[] files to v1/images/edits."""
    (tmp_path / "ref.png").write_bytes(PNG)
    job = Job.from_mapping(
        {
            "app_id": model + "/edit",
            "parameters": {"prompt": "Same scene at night", "image": ["ref.png"]},
        },
        base_dir=tmp_path,
    )
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json={"data": [{"b64_json": base64.b64encode(PNG).decode()}]})

    async def exercise():
        async with Session("litellm", transport=httpx.MockTransport(respond)) as session:
            return await run_task(session, job)

    result = asyncio.run(exercise())
    assert [(r.method, str(r.url)) for r in requests] == [
        ("POST", "https://litellm.test/v1/images/edits")
    ]
    parts = form_parts(requests[0])
    assert ("image[]", "ref.png", "image/png", PNG) in parts
    assert ("model", None, "text/plain", model.encode()) in parts
    assert ("prompt", None, "text/plain", b"Same scene at night") in parts
    assert {name for name, _, _, _ in parts} == {"model", "prompt", "n", "image[]"}
    assert requests[0].headers["authorization"] == f"Bearer {KEY}"
    [artifact] = result.artifacts
    assert asyncio.run(artifact_bytes(artifact)) == PNG
    assert result.reference.model == model + "/edit"


@pytest.mark.req("SP-GEVANNI-152")
@pytest.mark.parametrize("model", GEMINI_IMAGE_MODELS)
@pytest.mark.parametrize("count", [1, 16])
def test_gemini_edits_accept_one_to_sixteen_local_images(tmp_path, model, count):
    """Nano Banana edit inputs accept local PNG, JPEG and WebP files within the image limit."""
    paths = [tmp_path / name for name in ("input.png", "input.jpg", "input.webp")]
    for image in paths:
        image.write_bytes(PNG)
    session = Session("litellm", transport=httpx.MockTransport(lambda request: pytest.fail()))
    session.validate(
        Job(
            app_id=model + "/edit",
            parameters={"prompt": "A robot", "image": [paths[i % 3] for i in range(count)]},
        )
    )


@pytest.mark.req("SP-GEVANNI-152")
@pytest.mark.parametrize("model", GEMINI_IMAGE_MODELS)
@pytest.mark.parametrize("source", ["empty", "too_many", "url", "wrong_type", "missing"])
def test_gemini_edits_reject_invalid_image_sources_before_http(tmp_path, model, source):
    """Edits reject empty, oversized, remote, unsupported and missing local image inputs."""
    image = tmp_path / "input.png"
    image.write_bytes(PNG)
    other = tmp_path / "input.txt"
    other.write_text("text")
    inputs = {
        "empty": [],
        "too_many": [image] * 17,
        "url": "https://images.test/input.png",
        "wrong_type": other,
        "missing": tmp_path / "missing.png",
    }
    session = Session("litellm", transport=httpx.MockTransport(lambda request: pytest.fail()))
    with pytest.raises(JobValidationError) as caught:
        session.validate(
            Job(app_id=model + "/edit", parameters={"prompt": "A robot", "image": inputs[source]})
        )
    assert "Unknown model" not in repr(caught.value.issues)


@pytest.mark.req("SP-GEVANNI-152")
def test_omni_waits_for_the_video_in_the_creating_request_without_polling(raw_response):
    """Omni through litellm is created synchronously and its video comes from the create reply."""

    def respond(request):
        assert request.method == "POST" and request.url.path == "/v1beta/interactions"
        return httpx.Response(200, json=raw_response("video_get"))

    job = Job(app_id="gemini-omni-1.2-flash", parameters={"prompt": "A camera"})
    result, requests = sent_requests("litellm", job, respond)
    body = json.loads(requests[0].content)
    assert "background" not in body and "store" not in body
    assert [(r.method, r.url.path) for r in requests] == [("POST", "/v1beta/interactions")]
    assert (result.status, result.artifacts[0].mime_type) == ("completed", "video/mp4")
