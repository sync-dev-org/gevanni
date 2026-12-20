import google.auth
import httpx
import pytest
from server_fixtures import standard_app

from gevanni.core import default_registry

TestClient = pytest.importorskip("fastapi.testclient").TestClient

API_KEYS = {
    "gemini": "GEMINI_API_KEY",
    "fal": "FAL_KEY",
    "topaz": "TOPAZ_API_KEY",
    "openai": "OPENAI_API_KEY",
    "runway": "RUNWAYML_API_SECRET",
}
# Each provider's credential variables; litellm needs both its key and its endpoint.
CREDENTIALS = [
    *API_KEYS.items(),
    ("litellm", "LITELLM_API_KEY"),
    ("litellm", "LITELLM_BASE_URL"),
    ("higgs", "HF_KEY"),
]
VARIABLES = [name for _, name in CREDENTIALS]


@pytest.fixture
def credential_service(tmp_path, monkeypatch):
    for name in (
        *VARIABLES,
        "GOOGLE_APPLICATION_CREDENTIALS",
        "HIGGSFIELD_BASE_URL",
        "RUNWAYML_BASE_URL",
    ):
        monkeypatch.delenv(name, raising=False)
    cloud_sdk = tmp_path / "gcloud"
    cloud_sdk.mkdir()
    monkeypatch.setenv("CLOUDSDK_CONFIG", str(cloud_sdk))

    def no_authentication(*args, **kwargs):
        raise AssertionError("Provider discovery must not authenticate or call a provider")

    monkeypatch.setattr(google.auth, "default", no_authentication)
    monkeypatch.setattr(google.auth, "load_credentials_from_file", no_authentication)
    with TestClient(
        standard_app(tmp_path / "jobs", transport=httpx.MockTransport(no_authentication))
    ) as client:
        yield client, cloud_sdk / "application_default_credentials.json"


@pytest.mark.req("SP-GEVANNI-137")
@pytest.mark.req("SP-GEVANNI-74")
@pytest.mark.req("SP-GEVANNI-147")
@pytest.mark.parametrize(("missing", "variable"), CREDENTIALS, ids=VARIABLES)
@pytest.mark.parametrize("empty", [False, True], ids=["unset", "empty"])
def test_provider_list_reports_only_credential_presence_on_each_request(
    credential_service, monkeypatch, missing, variable, empty
):
    """Every provider has a boolean credential flag, with no credential details in the response."""
    client, adc = credential_service
    adc.write_text(
        "This file is detected without reading or validating its contents", encoding="utf-8"
    )
    for name in VARIABLES:
        monkeypatch.setenv(name, f"synthetic-private-value-for-{name}")
    monkeypatch.setenv("HF_KEY", "synthetic:key")
    providers = [p.name for p in default_registry().all()]
    expected = {
        "providers": providers,
        "credentials": {name: {"configured": True} for name in providers},
    }
    response = client.get("/api/providers")
    assert response.status_code == 200
    assert response.json() == expected

    if empty:
        monkeypatch.setenv(variable, "")
    else:
        monkeypatch.delenv(variable)
    expected["credentials"][missing]["configured"] = False
    response = client.get("/api/providers")
    assert response.status_code == 200
    assert response.json() == expected


@pytest.mark.req("SP-GEVANNI-137")
@pytest.mark.parametrize("source", ["explicit", "cloud-sdk"])
def test_provider_list_reflects_adc_file_creation_and_removal(
    tmp_path, credential_service, monkeypatch, source
):
    """Adding or removing either ADC file changes Vertex availability without restarting service."""
    client, default_adc = credential_service
    adc = tmp_path / "explicit-adc.json" if source == "explicit" else default_adc
    if source == "explicit":
        monkeypatch.setenv("GOOGLE_APPLICATION_CREDENTIALS", str(adc))
    for present in (False, True, False):
        if present:
            adc.write_text("File presence is enough", encoding="utf-8")
        else:
            adc.unlink(missing_ok=True)
        response = client.get("/api/providers")
        assert response.status_code == 200
        expected = dict.fromkeys((p.name for p in default_registry().all()), False)
        expected["vertex-ai"] = present
        assert response.json()["credentials"] == {
            name: {"configured": value} for name, value in expected.items()
        }


@pytest.mark.req("SP-GEVANNI-137")
def test_provider_list_uses_the_server_provider_declarations(tmp_path, monkeypatch):
    """The credential keys match the app's provider list and retain declaration order."""
    providers = {p.name: p for p in default_registry().all()}
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-openai-key")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with TestClient(
        standard_app(tmp_path, providers=(providers["openai"], providers["gemini"]))
    ) as client:
        response = client.get("/api/providers")
    assert response.status_code == 200
    assert response.json() == {
        "providers": ["openai", "gemini"],
        "credentials": {"openai": {"configured": True}, "gemini": {"configured": False}},
    }


@pytest.mark.req("SP-GEVANNI-168")
@pytest.mark.req("SP-GEVANNI-137")
@pytest.mark.req("SP-GEVANNI-147")
@pytest.mark.parametrize(
    ("provider", "variable"),
    [
        ("gemini", "GOOGLE_GEMINI_BASE_URL"),
        ("vertex-ai", "GOOGLE_VERTEX_BASE_URL"),
        ("fal", "FAL_RUN_HOST"),
        ("fal", "FAL_QUEUE_RUN_HOST"),
        ("topaz", "TOPAZ_BASE_URL"),
        ("openai", "OPENAI_BASE_URL"),
        ("litellm", "LITELLM_BASE_URL"),
        ("higgs", "HIGGSFIELD_BASE_URL"),
        ("runway", "RUNWAYML_BASE_URL"),
    ],
)
@pytest.mark.parametrize(
    "endpoint", ["http://?token=private-endpoint-value", "ftp://private-endpoint-value@host.test"]
)
def test_provider_list_marks_invalid_endpoints_unconfigured(
    credential_service, monkeypatch, provider, variable, endpoint
):
    """The REST provider list disables invalid endpoints and returns only boolean availability."""
    client, adc = credential_service
    adc.write_text("File presence is enough", encoding="utf-8")
    for name in VARIABLES:
        monkeypatch.setenv(name, "synthetic-private-key")
    monkeypatch.setenv("LITELLM_BASE_URL", "https://litellm.test")
    monkeypatch.setenv("HF_KEY", "synthetic:key")
    monkeypatch.setenv(variable, endpoint)
    response = client.get("/api/providers")
    assert response.status_code == 200
    expected = {p.name: {"configured": p.name != provider} for p in default_registry().all()}
    assert response.json()["credentials"] == expected
    assert "private-endpoint-value" not in response.text
    assert "synthetic-private-key" not in response.text
