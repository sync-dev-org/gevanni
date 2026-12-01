"""CLI selection of the service's external input store."""

import pytest
from digestore import Store
from fastapi.testclient import TestClient


@pytest.mark.req("SP-GEVANNI-107")
def test_serve_passes_the_selected_input_store_directory(tmp_path, monkeypatch):
    """The serve option selects an external input store while its default stays under root."""
    import uvicorn
    from typer.testing import CliRunner

    from gevanni.cli import create_app as cli_app

    apps = []
    monkeypatch.setattr(uvicorn, "run", lambda app, **kwargs: apps.append(app))
    for options, expected in [
        ([], tmp_path / "root/store"),
        (["--store-dir", str(tmp_path / "external")], tmp_path / "external"),
    ]:
        result = CliRunner().invoke(
            cli_app(), ["serve", "--root", str(tmp_path / "root"), *options]
        )
        assert result.exit_code == 0, result.output
        with TestClient(apps[-1]) as client:
            ref = client.post(
                "/api/uploads", files={"file": ("image", b"input", "image/png")}
            ).json()["input"]
        assert Store(expected).exists(ref["digest"][7:])
