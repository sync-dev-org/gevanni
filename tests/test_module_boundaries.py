"""The same architecture check runs locally and in the full pytest suite."""

import subprocess
from inspect import signature
from pathlib import Path

import pytest

from gevanni import core, helper, server

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.req("SP-GEVANNI-122")
@pytest.mark.req("SP-GEVANNI-124")
@pytest.mark.req("SP-GEVANNI-125")
def test_module_boundaries():
    """Product modules use their declared dependencies and interfaces without cycles."""
    result = subprocess.run(
        ["tach", "check"], cwd=ROOT, text=True, capture_output=True, check=False
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.req("SP-GEVANNI-122")
def test_core_keeps_the_standard_model_catalog_without_exporting_the_registry_type():
    """Python callers can read the standard catalog through core's public interface."""
    assert "default_registry" in core.__all__
    assert "ProviderRegistry" not in core.__all__
    assert not hasattr(core, "ProviderRegistry")


@pytest.mark.req("SP-GEVANNI-122")
def test_standard_provider_catalog_has_no_registration_operation():
    """The public provider catalog offers read access to the standard providers."""
    catalog = core.default_registry()
    assert callable(catalog.all)
    assert not hasattr(catalog, "register")


@pytest.mark.req("SP-GEVANNI-122")
def test_provider_credentials_accepts_configuration_for_the_standard_catalog():
    """Callers may supply provider configuration without substituting a catalog."""
    assert "provider_credentials" in core.__all__
    parameters = signature(core.provider_credentials).parameters
    assert "configs" in parameters
    assert "registry" not in parameters


@pytest.mark.req("SP-GEVANNI-122")
@pytest.mark.parametrize("name", ["JobService", "create_app", "create_standard_app"])
def test_server_entry_points_do_not_accept_a_provider_registry(name):
    """Job execution and the REST factories use the standard provider catalog."""
    assert name in server.__all__
    assert "registry" not in signature(getattr(server, name)).parameters


@pytest.mark.req("SP-GEVANNI-122")
def test_job_service_does_not_expose_a_provider_registry():
    """A caller cannot retrieve the job executor's provider registry."""
    assert not hasattr(server.JobService, "registry")


@pytest.mark.req("SP-GEVANNI-122")
@pytest.mark.parametrize(
    "name", ["build_result_record", "write_result_json", "embed_result_metadata"]
)
def test_saved_result_helpers_choose_the_model_from_the_record(name):
    """Callers use the result helpers without supplying a model declaration."""
    assert name in helper.__all__
    assert "model" not in signature(getattr(helper, name)).parameters
