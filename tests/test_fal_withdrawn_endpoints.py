"""fal endpoints that fal.ai withdrew are neither offered nor sent.

fal.ai's queue API answered HTTP 410 "This endpoint is deprecated and no longer available."
for both Kandinsky 6 Pro endpoints on 2026-12-10.
On 2026-12-21, the queue accepted a request for fal-ai/gemini-3.1-flash-tts, but
fetching the result returned HTTP 422 (feature_not_supported): the model was
no longer available.
fal announced the Meshy V7 text/image endpoints' retirement for 2026-12-31;
SP-GEVANNI-59 removes them before that date.
"""

import httpx
import pytest
from server_fixtures import standard_app

from gevanni.core import Job, JobValidationError, Session, default_registry

TestClient = pytest.importorskip("fastapi.testclient").TestClient

WITHDRAWN = {
    "fal-ai/kandinsky6-pro/image-to-video": {
        "prompt": "A cat walks.",
        "image_url": "https://input.test/cat.png",
    },
    "fal-ai/kandinsky6-pro/text-to-video": {"prompt": "A cat walks."},
    "fal-ai/gemini-3.1-flash-tts": {"prompt": "Hello."},
    "meshy/v7/text-to-3d": {"prompt": "A small wooden chair."},
    "meshy/v7/image-to-3d": {"image_url": "https://input.test/chair.png"},
}


def no_requests(request):
    raise AssertionError(f"Validation must not call fal: {request.method} {request.url}")


@pytest.fixture
def service(tmp_path, monkeypatch):
    monkeypatch.delenv("FAL_KEY", raising=False)
    with TestClient(standard_app(tmp_path, transport=httpx.MockTransport(no_requests))) as client:
        yield client


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.req("SP-GEVANNI-164")
def test_withdrawn_fal_endpoints_are_not_listed(service):
    """The fal model list of the library and of the REST API leaves out withdrawn endpoints."""
    fal = next(provider for provider in default_registry().all() if provider.name == "fal")
    listed = service.get("/api/providers/fal/models").json()["models"]
    assert [app_id for app_id in WITHDRAWN if app_id in fal.models] == []
    assert [app_id for app_id in WITHDRAWN if app_id in listed] == []


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.req("SP-GEVANNI-164")
@pytest.mark.parametrize("app_id", WITHDRAWN)
def test_jobs_naming_a_withdrawn_fal_endpoint_are_refused_as_unknown_models(service, app_id):
    """A job for a withdrawn endpoint is refused as an unknown model before anything is sent."""
    job = {"app_id": app_id, "parameters": WITHDRAWN[app_id]}
    message = f"Unknown model for fal: {app_id}"

    session = Session("fal", transport=httpx.MockTransport(no_requests))
    with pytest.raises(JobValidationError) as refused:
        session.validate(Job(**job))
    assert [issue.message for issue in refused.value.issues] == [message]

    response = service.post("/api/providers/fal/jobs/validate", json=job)
    assert response.status_code == 422
    assert [issue["message"] for issue in response.json()["error"]["issues"]] == [message]


@pytest.mark.req("SP-GEVANNI-59")
def test_meshy_v7_retexture_still_accepts_jobs(service):
    """Meshy v7 retexture remains available after its 3D generation endpoints retire."""
    job = {
        "app_id": "meshy/v7/retexture",
        "parameters": {
            "model_url": "https://input.test/chair.glb",
            "text_style_prompt": "Dark wood.",
        },
    }
    response = service.post("/api/providers/fal/jobs/validate", json=job)
    assert response.status_code == 200, response.json()
