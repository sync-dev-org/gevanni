"""Topaz jobs naming a retired model are refused during validation."""

import httpx
import pytest
from server_fixtures import standard_app, upload_input
from test_topaz import video_parameters

from gevanni.core import Job, JobValidationError, Session

TestClient = pytest.importorskip("fastapi.testclient").TestClient


def no_requests(request):
    pytest.fail(f"Unexpected Topaz request: {request.method} {request.url}")


@pytest.mark.req("SP-GEVANNI-61")
@pytest.mark.parametrize("model", ["starlight-hq", "starlight-sharp"])
@pytest.mark.parametrize("suffix", ["", "/express"], ids=["regular", "express"])
def test_jobs_naming_a_withdrawn_topaz_model_are_refused(tmp_path, monkeypatch, model, suffix):
    """Both endpoints reject retired model IDs before sending a provider request."""
    monkeypatch.delenv("TOPAZ_API_KEY", raising=False)
    app_id = f"topaz/{model}{suffix}"
    source = tmp_path / "input.mp4"
    source.write_bytes(b"video")
    parameters = video_parameters(source)
    message = f"Unknown model for topaz: {app_id}"
    transport = httpx.MockTransport(no_requests)

    session = Session("topaz", transport=transport)
    with pytest.raises(JobValidationError) as refused:
        session.validate(Job(app_id=app_id, parameters=parameters))
    assert [issue.message for issue in refused.value.issues] == [message]

    with TestClient(standard_app(tmp_path / "server", transport=transport)) as client:
        uploaded = upload_input(client, source, "video/mp4")
        response = client.post(
            "/api/providers/topaz/jobs/validate",
            json={"app_id": app_id, "parameters": parameters | {"source_path": uploaded}},
        )
    assert response.status_code == 422, response.json()
    assert [issue["message"] for issue in response.json()["error"]["issues"]] == [message]
