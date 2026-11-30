import logging
import re
from pathlib import Path

import pytest

TestClient = pytest.importorskip("fastapi.testclient").TestClient

from gevanni.server import app as server_app  # noqa: E402


@pytest.mark.req("SP-GEVANNI-93")
def test_packaged_playground_and_its_assets_share_the_api_origin(tmp_path, monkeypatch):
    """Playground and its referenced assets load beside the API from any working directory."""
    monkeypatch.chdir(tmp_path)
    with TestClient(server_app.create_app(tmp_path / "jobs")) as client:
        index = client.get("/")
        assert index.status_code == 200
        assert index.headers["content-type"].startswith("text/html")
        folder = Path(server_app.__file__).with_name("webui")
        assert index.content == (folder / "index.html").read_bytes()
        assets = re.findall(r'(?:src|href)="(/assets/[^"?]+)"', index.text)
        assert assets
        for url in assets:
            response = client.get(url)
            assert response.status_code == 200
            assert response.content == (folder / url.lstrip("/")).read_bytes()
            assert not response.headers["content-type"].startswith("text/html")
        providers = client.get("/api/providers")
        assert providers.status_code == 200
        assert "gemini" in providers.json()["providers"]
        for url in ("/api/unknown", "/assets/missing.js", "/unknown"):
            assert client.get(url).status_code == 404


@pytest.mark.req("SP-GEVANNI-93")
def test_missing_playground_warns_and_keeps_the_api_available(tmp_path, monkeypatch, caplog):
    """An installation without the built Playground reports its absence and still serves the API."""
    monkeypatch.setattr(server_app, "WEBUI_DIR", tmp_path / "missing", raising=False)
    with caplog.at_level(logging.WARNING), TestClient(server_app.create_app(tmp_path)) as client:
        assert client.get("/api/providers").status_code == 200
        assert client.get("/").status_code == 404
    assert "WebUI" in caplog.text
    assert "REST API" in caplog.text
