"""The actual WebUI editor's defaults must pass the REST validation boundary (server)."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("python_multipart")


@pytest.mark.req("SP-GEVANNI-64")
@pytest.mark.req("SP-GEVANNI-65")
@pytest.mark.req("SP-GEVANNI-88")
@pytest.mark.req("SP-GEVANNI-98")
def test_every_model_form_sends_parameters_accepted_by_the_service(tmp_path):
    """Every current model's real editor sends usable defaults with required inputs supplied."""
    repository = Path(__file__).parents[1]
    npm = shutil.which("npm")
    assert npm, "Install Node.js and run npm ci in webui before running the form integration test"
    result = subprocess.run(
        [
            npm,
            "exec",
            "--no",
            "--",
            "vitest",
            "run",
            "--maxWorkers=4",
            "tests/providerForms.test.tsx",
        ],
        cwd=repository / "webui",
        env={**os.environ, "GEVANNI_FORM_TEST_ROOT": str(tmp_path)},
        capture_output=True,
        text=True,
        timeout=240,
    )
    assert result.returncode == 0, result.stdout + result.stderr
