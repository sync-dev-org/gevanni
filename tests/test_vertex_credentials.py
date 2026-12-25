"""core: Agent Platform reads the ADC file that gcloud manages exactly as google-auth does."""

import asyncio
import json
import subprocess
from types import SimpleNamespace
from urllib.parse import parse_qsl

import google.auth
import httpx
import pytest
from google.auth.transport.requests import Request

from gevanni.core import Session, VertexAIConfig

USER = {
    "type": "authorized_user",
    "client_id": "client",
    "client_secret": "synthetic",
    "refresh_token": "synthetic",
    "quota_project_id": "file-quota",
}
IMPERSONATED = {
    "type": "impersonated_service_account",
    "service_account_impersonation_url": "https://iamcredentials.googleapis.com/v1/projects/-/"
    "serviceAccounts/target@project.iam.gserviceaccount.com:generateAccessToken",
    "source_credentials": USER,
    "quota_project_id": "file-quota",
}
EXTERNAL = {
    "type": "external_account",
    "audience": "//iam.googleapis.com/projects/1/locations/global/workloadIdentityPools/pool/"
    "providers/provider",
    "subject_token_type": "urn:ietf:params:oauth:token-type:jwt",
    "token_url": "https://sts.googleapis.com/v1/token",
    "quota_project_id": "file-quota",
}


@pytest.fixture
def processes(monkeypatch):
    """Record child processes instead of starting them."""
    commands = []

    def start(command, *args, **kwargs):
        commands.append(command)
        raise FileNotFoundError(command[0])

    monkeypatch.setattr(subprocess, "Popen", start)
    return commands


@pytest.fixture
def token_requests(monkeypatch):
    """Answer Google's token endpoints locally and record what each refresh asked for."""
    requests = []

    def exchange(self, url, method="GET", body=None, headers=None, **kwargs):
        text = body.decode() if isinstance(body, bytes) else body
        fields = json.loads(text) if text.startswith("{") else dict(parse_qsl(text))
        requests.append((method, url, fields))
        response = {
            "access_token": "synthetic-token",
            "expires_in": 3600,
            "token_type": "Bearer",
            "issued_token_type": "urn:ietf:params:oauth:token-type:access_token",
            "accessToken": "synthetic-impersonated-token",
            "expireTime": "2099-01-01T00:00:00Z",
        }
        return SimpleNamespace(status=200, headers={}, data=json.dumps(response).encode())

    monkeypatch.setattr(Request, "__call__", exchange)
    return requests


@pytest.fixture
def metadata_server(monkeypatch):
    """Answer locally as the metadata server that gives a Google Cloud host its credentials."""

    def answer(self, url, method="GET", body=None, headers=None, **kwargs):
        # google-auth asks Google for more about an account named by an email address.
        account = {"email": "synthetic", "access_token": "metadata-token", "expires_in": 3600}
        return SimpleNamespace(
            status=200,
            headers={"metadata-flavor": "Google", "content-type": "application/json"},
            data=json.dumps(account if "/service-accounts/" in url else None).encode(),
        )

    monkeypatch.setattr(Request, "__call__", answer)


def sent_headers():
    """Send one request through the public Session and return its headers."""
    sent = []

    def respond(request):
        sent.append(request.headers)
        return httpx.Response(200, json={"id": "interaction", "status": "cancelled"})

    async def cancel():
        async with Session(
            "vertex-ai",
            config=VertexAIConfig("test-project", "global", "https://vertex.test"),
            transport=httpx.MockTransport(respond),
        ) as session:
            await session.cancel("interaction")

    asyncio.run(cancel())
    (headers,) = sent
    return headers


@pytest.mark.req("SP-GEVANNI-37")
@pytest.mark.parametrize("quota", [None, "environment-quota"])
@pytest.mark.parametrize("explicit", [False, True], ids=["discovered", "explicit"])
@pytest.mark.parametrize("info", [USER, IMPERSONATED, EXTERNAL], ids=lambda info: info["type"])
def test_gcloud_adc_file_authenticates_like_google_auth_without_a_child_process(
    tmp_path, monkeypatch, processes, token_requests, info, explicit, quota
):
    """The ADC file at gcloud's path gives google-auth's token requests and headers, sans gcloud."""
    if info is EXTERNAL:
        subject = tmp_path / "subject-token"
        subject.write_text("synthetic", encoding="utf-8")
        info = info | {"credential_source": {"file": str(subject)}}
    adc = tmp_path / "application_default_credentials.json"
    adc.write_text(json.dumps(info), encoding="utf-8")
    monkeypatch.setenv("CLOUDSDK_CONFIG", str(tmp_path))
    # Without it, google-auth also asks the network for the project of an external identity.
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "test-project")
    monkeypatch.delenv("GOOGLE_CLOUD_QUOTA_PROJECT", raising=False)
    if explicit:
        monkeypatch.setenv("GOOGLE_APPLICATION_CREDENTIALS", str(adc))
    if quota:
        monkeypatch.setenv("GOOGLE_CLOUD_QUOTA_PROJECT", quota)

    expected = {}
    reference, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    reference.before_request(Request(), "POST", "https://vertex.test/", expected)
    expected_token_requests = list(token_requests)
    assert expected["x-goog-user-project"] == (quota or "file-quota")
    assert processes, "google-auth no longer runs gcloud, so gevanni can call it for this file too"
    processes.clear()
    token_requests.clear()

    headers = sent_headers()
    assert processes == []
    assert token_requests == expected_token_requests
    for name in ("authorization", "x-goog-user-project"):
        assert headers[name] == expected[name]


@pytest.mark.req("SP-GEVANNI-37")
def test_unreadable_gcloud_directory_leaves_the_metadata_server_to_authenticate(
    tmp_path, monkeypatch, metadata_server, remove_read_permission
):
    """A gcloud directory that cannot be read is passed over for the next ADC source."""
    directory = tmp_path / "gcloud"
    directory.mkdir()
    adc = directory / "application_default_credentials.json"
    adc.write_text(json.dumps(USER), encoding="utf-8")
    monkeypatch.setenv("CLOUDSDK_CONFIG", str(directory))
    remove_read_permission(directory)

    assert sent_headers()["authorization"] == "Bearer metadata-token"
