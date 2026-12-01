"""The same architecture check runs locally and in the full pytest suite."""

import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.req("SP-GEVANNI-122")
@pytest.mark.req("SP-GEVANNI-124")
@pytest.mark.req("SP-GEVANNI-125")
@pytest.mark.req("SP-GEVANNI-126")
def test_module_boundaries():
    """Product and test modules use their declared dependencies and interfaces without cycles."""
    result = subprocess.run(
        ["tach", "check"], cwd=ROOT, text=True, capture_output=True, check=False
    )
    assert result.returncode == 0, result.stdout + result.stderr
