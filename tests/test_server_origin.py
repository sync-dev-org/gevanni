import hashlib
import time

import httpx
import pytest

pytest.importorskip("fastapi")
from test_server_jobs import ServiceProvider, image_payload, job

from gevanni.core.providers import ProviderRegistry


@pytest.fixture
def origin_service(cli_service, monkeypatch, tmp_path):
    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")
    monkeypatch.setattr("gevanni.server.app.WEBUI_DIR", tmp_path / "missing-webui")
    registry = ProviderRegistry()
    registry.register(ServiceProvider)
    calls = []

    def respond(request):
        calls.append(request)
        return httpx.Response(200, json=image_payload(len(calls)))

    service = cli_service(registry=registry, transport=httpx.MockTransport(respond))
    service.provider_calls = calls
    return service


def completed_job(client):
    response = client.post("/api/providers/example/jobs", json=job())
    assert response.status_code == 202, response.text
    url = response.json()["status_url"]
    deadline = time.monotonic() + 5
    while True:
        snapshot = client.get(url).json()
        if snapshot["status"] == "completed":
            return url
        assert time.monotonic() < deadline, snapshot
        time.sleep(0.01)


@pytest.mark.req("SP-GEVANNI-120")
@pytest.mark.parametrize("origin", ["https://unrelated.test", "null"])
@pytest.mark.parametrize("operation", ["submit", "upload", "cancel", "delete"])
def test_only_local_origins_can_change_jobs_and_uploads(
    origin_service, tmp_path, origin, operation
):
    """Foreign and opaque origins leave jobs and files intact; local clients can change them."""
    client = origin_service.client
    url = completed_job(client)
    before = client.get(url).json()
    history = client.get("/api/jobs").json()
    files = sorted((tmp_path / "store").rglob("*"))
    calls = len(origin_service.provider_calls)
    content = b"uploaded input"

    def change(headers, target=url):
        if operation == "submit":
            return client.post("/api/providers/example/jobs", json=job(), headers=headers)
        if operation == "upload":
            return client.post(
                "/api/uploads", files={"file": ("input.png", content, "image/png")}, headers=headers
            )
        if operation == "cancel":
            return client.post(f"{target}/cancel", headers=headers)
        return client.delete(target, headers=headers)

    rejected = change({"Origin": origin})
    assert rejected.status_code == 403, rejected.text
    assert rejected.json()["error"]["type"] == "http_error"
    assert rejected.json()["error"]["message"]
    assert client.get(url).json() == before
    assert client.get("/api/jobs").json() == history
    assert sorted((tmp_path / "store").rglob("*")) == files
    assert len(origin_service.provider_calls) == calls

    (tmp_path / "preview.png").write_bytes(b"preview")
    downloaded = client.get("/api/files/preview.png", headers={"Origin": origin})
    assert downloaded.status_code == 200
    assert downloaded.content == b"preview"

    for headers in ({}, {"Origin": origin_service.url}):
        target = completed_job(client) if operation == "delete" else url
        accepted = change(headers, target)
        assert (
            accepted.status_code
            == {"submit": 202, "upload": 201, "cancel": 200, "delete": 204}[operation]
        ), accepted.text
        if operation == "submit":
            assert accepted.json()["id"] != before["id"]
        elif operation == "upload":
            assert (
                accepted.json()["input"]["digest"]
                == f"sha256:{hashlib.sha256(content).hexdigest()}"
            )
        elif operation == "cancel":
            assert client.get(target).json()["cancel_requested"] is True
        else:
            assert client.get(target).status_code == 404


@pytest.mark.req("SP-GEVANNI-120")
def test_origin_rule_covers_new_routes_and_all_unsafe_methods(origin_service):
    """Safe methods stay accessible and every other method is checked before its route runs."""
    calls = []

    @origin_service.app.api_route(
        "/origin-test",
        methods=["GET", "HEAD", "OPTIONS", "POST", "PUT", "PATCH", "DELETE", "CUSTOM"],
    )
    async def operation():
        calls.append(True)
        return {"processed": True}

    client = origin_service.client
    for method in ("GET", "HEAD", "OPTIONS"):
        response = client.request(method, "/origin-test", headers={"Origin": "null"})
        assert response.status_code == 200
    assert len(calls) == 3
    for method in ("POST", "PUT", "PATCH", "DELETE", "CUSTOM"):
        response = client.request(method, "/origin-test", headers={"Origin": "null"})
        assert response.status_code == 403
        assert len(calls) == 3
    for headers in ({}, {"Origin": origin_service.url}):
        response = client.post("/origin-test", headers=headers)
        assert response.status_code == 200
        assert response.json() == {"processed": True}
    assert len(calls) == 5


@pytest.mark.req("SP-GEVANNI-120")
def test_origin_uses_trusted_proxy_scheme_and_host_without_forwarded_host(origin_service):
    """HTTPS requests use the trusted scheme and public Host, ignoring X-Forwarded-Host."""
    client = origin_service.client
    headers = {
        "Host": "gevanni.tailnet.test:8443",
        "X-Forwarded-Proto": "https",
        "X-Forwarded-Host": "unrelated.test",
        "Origin": "https://gevanni.tailnet.test:8443",
    }
    path = "/api/providers/example/jobs/validate"
    accepted = client.post(path, json=job(), headers=headers)
    assert accepted.status_code == 200, accepted.text
    assert accepted.json() == {"status": "valid", "app_id": "example-image"}

    for origin in (
        "https://unrelated.test",
        "http://gevanni.tailnet.test:8443",
        "https://gevanni.tailnet.test",
    ):
        rejected = client.post(path, json=job(), headers={**headers, "Origin": origin})
        assert rejected.status_code == 403, rejected.text
    assert not origin_service.provider_calls
