"""CLI selection of the service's external input store."""

import pytest
from fastapi.testclient import TestClient


@pytest.mark.req("SP-GEVANNI-180")
def test_serve_passes_the_selected_input_store_directory(tmp_path, monkeypatch):
    """The serve option selects an external input store while its default stays under root."""
    import uvicorn
    from typer.testing import CliRunner

    from gevanni.cli import app as cli_app

    apps = []
    monkeypatch.setattr(uvicorn, "run", lambda app, **kwargs: apps.append(app))
    for options, expected in [
        ([], tmp_path / "root/cache"),
        (["--cache-dir", str(tmp_path / "external")], tmp_path / "external"),
    ]:
        result = CliRunner().invoke(cli_app, ["serve", "--root", str(tmp_path / "root"), *options])
        assert result.exit_code == 0, result.output
        with TestClient(apps[-1]) as client:
            ref = client.post(
                "/api/uploads", files={"file": ("image", b"input", "image/png")}
            ).json()["input"]
        key = ref["cache_id"]
        assert (expected / key / key).read_bytes() == b"input"
