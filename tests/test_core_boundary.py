"""One provider operation is independent of service execution and saved-file helpers."""

import subprocess
import sys

import pytest


def run_script(script):
    outcome = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, timeout=120
    )
    assert outcome.returncode == 0, outcome.stderr


@pytest.mark.req("SP-GEVANNI-111")
def test_package_root_leaves_all_three_components_unloaded():
    """Importing gevanni does not select or load core, helper or the REST service."""
    run_script("""
import sys
import gevanni
assert gevanni.__all__ == []
assert not any(
    name == module or name.startswith(module + ".")
    for name in sys.modules
    for module in ("gevanni.core", "gevanni.helper", "gevanni.server")
)
""")


@pytest.mark.req("SP-GEVANNI-111")
@pytest.mark.req("SP-GEVANNI-36")
def test_core_validates_and_generates_without_loading_application_components():
    """A Python caller validates and receives bytes without helpers, CLI or storage layout."""
    run_script("""
import asyncio
import base64
import sys
import httpx
from gevanni.core import GeminiConfig, Job, Session

async def exercise():
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json={
        "id": "one", "status": "completed", "steps": [{"type": "model_output", "content": [{
            "type": "image", "mime_type": "image/png",
            "data": base64.b64encode(b"image").decode(),
        }]}],
    }))
    job = Job(app_id="gemini-nano-banana-2.1", parameters={"prompt": "image"})
    async with Session("gemini", config=GeminiConfig(api_key="synthetic-key"),
                       transport=transport) as session:
        assert session.validate(job).status == "valid"
        result = await session.run(job)
    assert result.status == "completed"
    assert result.artifacts[0].data == b"image"
    assert result.artifacts[0].mime_type == "image/png"

asyncio.run(exercise())
assert not any(
    name == module or name.startswith(module + ".")
    for name in sys.modules
    for module in ("gevanni.helper", "gevanni.server", "gevanni.cli", "typer")
), "Provider execution loaded an application component"
""")


@pytest.mark.req("SP-GEVANNI-112")
def test_core_public_values_and_operations_do_not_expose_generation_layout():
    """Provider jobs, outcomes, errors and callbacks have no iteration, cell or saved paths."""
    from dataclasses import fields
    from inspect import signature

    from gevanni import core

    forbidden = {"take", "iteration", "cell", "file_path", "output_dir", "matrix_axes"}
    assert not forbidden.intersection(core.Job.model_fields)
    assert {"iterations", "max_concurrency"}.isdisjoint(core.Job.model_fields)
    for value in (core.Result, core.Artifact, core.ExternalReceipt, core.GenerationEvent):
        assert not forbidden.intersection(field.name for field in fields(value))
    assert not forbidden.intersection(dir(core.GevanniError))
    for operation in (core.Session.run, core.Session.fetch):
        assert "output" not in signature(operation).parameters
    assert all(
        not hasattr(core.Session, operation)
        for operation in ("expand", "run_unit", "fetch_unit", "run_all", "run_matrix")
    )
    assert {"GenerationUnit", "GenerationPlan", "MatrixResult", "Output"}.isdisjoint(core.__all__)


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
import gevanni.cli
import gevanni.server
assert gevanni.server.Session
assert "fastapi" not in sys.modules and "uvicorn" not in sys.modules
""")
