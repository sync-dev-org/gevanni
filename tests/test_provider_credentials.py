import google.auth
import pytest

import gevanni.core as core

API_KEYS = {
    "gemini": "GEMINI_API_KEY",
    "fal": "FAL_KEY",
    "topaz": "TOPAZ_API_KEY",
    "openai": "OPENAI_API_KEY",
    "runway": "RUNWAYML_API_SECRET",
}
LITELLM = ("LITELLM_API_KEY", "LITELLM_BASE_URL")
HIGGSFIELD = ("HF_KEY", "HIGGSFIELD_BASE_URL")


@pytest.fixture
def isolated_credentials(tmp_path, monkeypatch):
    for name in (
        *API_KEYS.values(),
        *LITELLM,
        *HIGGSFIELD,
        "RUNWAYML_BASE_URL",
        "GOOGLE_APPLICATION_CREDENTIALS",
    ):
        monkeypatch.delenv(name, raising=False)
    cloud_sdk = tmp_path / "gcloud"
    cloud_sdk.mkdir()
    monkeypatch.setenv("CLOUDSDK_CONFIG", str(cloud_sdk))

    def no_authentication(*args, **kwargs):
        raise AssertionError("Credential discovery must not load credentials or contact Google")

    monkeypatch.setattr(google.auth, "default", no_authentication)
    monkeypatch.setattr(google.auth, "load_credentials_from_file", no_authentication)
    return cloud_sdk / "application_default_credentials.json"


@pytest.mark.req("SP-GEVANNI-137")
@pytest.mark.parametrize("provider", API_KEYS)
@pytest.mark.parametrize("value", [None, "", " \t ", "synthetic-provider-key"])
def test_provider_credentials_report_current_nonempty_api_keys(
    isolated_credentials, monkeypatch, provider, value
):
    """Only providers with a nonblank API key are configured, and changes are read each time."""
    expected = dict.fromkeys((p.name for p in core.default_registry().all()), False)
    assert core.provider_credentials() == expected
    if value is not None:
        monkeypatch.setenv(API_KEYS[provider], value)
    expected[provider] = bool(value and value.strip())
    assert core.provider_credentials() == expected
    monkeypatch.delenv(API_KEYS[provider], raising=False)
    expected[provider] = False
    assert core.provider_credentials() == expected


@pytest.mark.req("SP-GEVANNI-137")
@pytest.mark.parametrize(
    ("explicit", "cloud_sdk_file", "configured"),
    [
        (None, False, False),
        ("", False, False),
        ("missing", False, False),
        ("directory", False, False),
        ("file", False, True),
        (None, True, True),
        ("missing", True, True),
        ("directory", True, True),
    ],
)
def test_vertex_credentials_require_an_adc_file_without_loading_it(
    tmp_path, isolated_credentials, monkeypatch, explicit, cloud_sdk_file, configured
):
    """Vertex is configured when either the explicit ADC file or Cloud SDK ADC file exists."""
    if cloud_sdk_file:
        isolated_credentials.write_text(
            "Presence alone is sufficient; this is not credential JSON", encoding="utf-8"
        )
    if explicit is not None:
        path = tmp_path / "explicit-adc.json"
        if explicit == "file":
            path.write_text(
                "Presence alone is sufficient; this is not credential JSON", encoding="utf-8"
            )
        elif explicit == "directory":
            path.mkdir()
        monkeypatch.setenv("GOOGLE_APPLICATION_CREDENTIALS", str(path) if explicit else "")

    credentials = core.provider_credentials()
    assert credentials["vertex-ai"] is configured
    assert all(value is False for name, value in credentials.items() if name != "vertex-ai")


@pytest.mark.req("SP-GEVANNI-137")
@pytest.mark.req("SP-GEVANNI-147")
@pytest.mark.parametrize(
    ("key", "base_url"),
    [
        (None, None),
        ("synthetic-litellm-key", None),
        (None, "https://litellm.test"),
        ("", "https://litellm.test"),
        ("synthetic-litellm-key", ""),
        ("synthetic-litellm-key", "https://litellm.test"),
    ],
)
def test_litellm_credentials_need_both_a_key_and_an_endpoint(
    isolated_credentials, monkeypatch, key, base_url
):
    """litellm has no default endpoint, so only a nonempty key and base URL together count."""
    for name, value in zip(LITELLM, (key, base_url), strict=True):
        if value is not None:
            monkeypatch.setenv(name, value)
    credentials = core.provider_credentials()
    assert credentials["litellm"] is bool(key and base_url)
    assert all(value is False for name, value in credentials.items() if name != "litellm")


@pytest.mark.req("SP-GEVANNI-137")
def test_provider_credentials_report_configuration_for_each_declared_provider(monkeypatch):
    """The credential report uses each declaration, including the port's unconfigured default."""
    from gevanni.core import registry

    class LocalProvider(core.Provider):
        name = "local"
        models = {}

    class ConfiguredProvider(LocalProvider):
        name = "configured"

        @classmethod
        def credentials_configured(cls):
            return True

    monkeypatch.setattr(
        registry,
        "_STANDARD_PROVIDERS",
        registry._ProviderRegistry((ConfiguredProvider, LocalProvider)),
    )
    assert core.provider_credentials() == {"configured": True, "local": False}


@pytest.mark.req("SP-GEVANNI-137")
def test_provider_credentials_are_exported_from_the_core_root():
    """Python callers can discover credential availability through the public core interface."""
    assert "provider_credentials" in core.__all__
    assert callable(core.provider_credentials)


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
@pytest.mark.parametrize("endpoint", ["gateway.test:8080/proxy", "http://", "ftp://private.test"])
def test_endpoint_validity_participates_in_local_credential_availability(
    isolated_credentials, monkeypatch, provider, variable, endpoint
):
    """A malformed endpoint disables only its provider without authenticating or exposing values."""
    for name in (*API_KEYS.values(), LITELLM[0]):
        monkeypatch.setenv(name, "synthetic-private-key")
    monkeypatch.setenv("LITELLM_BASE_URL", "https://litellm.test")
    monkeypatch.setenv("HF_KEY", "synthetic:key")
    isolated_credentials.write_text("File presence is enough", encoding="utf-8")
    monkeypatch.setenv(variable, endpoint)
    expected = dict.fromkeys((p.name for p in core.default_registry().all()), True)
    expected[provider] = endpoint == "gateway.test:8080/proxy"
    assert core.provider_credentials() == expected
