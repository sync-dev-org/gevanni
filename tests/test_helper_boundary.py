"""Public entry points for saved-file helpers and their import boundaries."""

import subprocess
import sys

import pytest


def run_script(script):
    outcome = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, timeout=20
    )
    assert outcome.returncode == 0, outcome.stderr


@pytest.mark.req("SP-GEVANNI-111")
@pytest.mark.req("SP-GEVANNI-58")
def test_package_import_does_not_load_or_reexport_saved_file_helpers():
    """Importing gevanni leaves saved-file helpers unloaded and outside its public names."""
    run_script("""
import sys
import gevanni

helper_modules = ("gevanni.helper", "gevanni.helpers", "gevanni._image_metadata")
assert not any(
    name == module or name.startswith(module + ".")
    for name in sys.modules
    for module in helper_modules
), "Package import loaded saved-file helpers"
public_names = {
    "EmbeddingReport", "HelperReport", "HelperWarning", "build_result_record",
    "write_contact_sheet", "write_thumbnail", "write_comparison",
    "write_result_json", "embed_result_metadata",
}
assert public_names.isdisjoint(gevanni.__all__)
assert all(not hasattr(gevanni, name) for name in public_names)
""")


@pytest.mark.req("SP-GEVANNI-111")
def test_helper_import_does_not_load_service_or_cli():
    """Python programs can import saved-file helpers without loading the REST service or CLI."""
    run_script("""
import sys
import gevanni.helper

assert not any(
    name == module or name.startswith(module + ".")
    for name in sys.modules
    for module in ("gevanni.server", "gevanni.cli")
), "Helper import loaded the REST service or CLI"
""")


@pytest.mark.req("SP-GEVANNI-58")
def test_helper_declares_public_saved_file_operations():
    """The helper entry point declares its reports, warnings and standalone media operations."""
    from gevanni import helper

    assert set(helper.__all__) == {
        "EmbeddingReport",
        "build_result_record",
        "HelperReport",
        "HelperWarning",
        "write_contact_sheet",
        "write_thumbnail",
        "write_comparison",
        "write_result_json",
        "embed_result_metadata",
    }
    assert all(callable(getattr(helper, name)) for name in helper.__all__)
