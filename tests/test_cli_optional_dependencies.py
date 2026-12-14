"""CLI imports and client commands without the REST server's optional dependencies."""

import subprocess
import sys

import pytest
from test_core_boundary import run_script


@pytest.mark.req("SP-GEVANNI-73")
@pytest.mark.req("SP-GEVANNI-111")
def test_cli_generation_module_imports_without_rest_server_extras():
    """CLI generation and application execution can be imported without FastAPI or uvicorn."""
    run_script("""
import importlib.abc
import sys
class DenyServerExtras(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split(".")[0] in {"fastapi", "uvicorn"}:
            raise ImportError("REST extra unavailable: " + fullname)
sys.meta_path.insert(0, DenyServerExtras())
import gevanni_cli
import gevanni.server
assert gevanni.server.JobService
assert "fastapi" not in sys.modules and "uvicorn" not in sys.modules
""")


@pytest.mark.req("SP-GEVANNI-73")
@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.parametrize("missing", ["fastapi", "uvicorn", "python_multipart"])
def test_server_command_explains_missing_extra(tmp_path, missing):
    """The server command explains how to install a missing server dependency."""
    script = (
        "\n"
        "import importlib.abc\n"
        "import sys\n"
        "class BlockServer(importlib.abc.MetaPathFinder):\n"
        "    def find_spec(self, fullname, path=None, target=None):\n"
        '        if fullname.split(".")[0] == sys.argv[2]:\n'
        "            raise ModuleNotFoundError(fullname, name=fullnam"
        "e)\n"
        "sys.meta_path.insert(0, BlockServer())\n"
        "from gevanni.cli import app\n"
        "from typer.testing import CliRunner\n"
        'result = CliRunner().invoke(app, ["serve", "--root", sys.argv[1]])\n'
        "assert result.exit_code == 1, result.output\n"
        'assert "server" in result.stderr and "extra" in result.stder'
        "r, result.output\n"
        'assert "gevanni[server]" in result.stderr, result.output\n'
    )
    result = subprocess.run(
        [sys.executable, "-c", script, str(tmp_path), missing],
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert result.returncode == 0, result.stderr
