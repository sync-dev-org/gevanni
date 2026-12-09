import logging
import re
from pathlib import Path

import pytest

TestClient = pytest.importorskip("fastapi.testclient").TestClient

from gevanni.server import app as server_app  # noqa: E402


@pytest.mark.req("SP-GEVANNI-93")
@pytest.mark.req("SP-GEVANNI-129")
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
            missing = client.get(url)
            assert missing.status_code == 404
            assert missing.headers["content-type"].startswith("application/json")
            assert missing.json()["error"]["type"] == "http_error"


@pytest.mark.req("SP-GEVANNI-129")
@pytest.mark.req("SP-GEVANNI-128")
@pytest.mark.parametrize(
    "url",
    [
        "/models",
        "/settings",
        "/models/",
        "/models/gemini/gemini-nano-banana-2.1",
        "/models/gemini/gemini-3.1-flash-image",
        "/models/openai/gpt-image-2/edit",
        "/models/openai/gpt-image-2.5-sunburst-2026-09-08/edit",
        "/models/litellm/gemini-nano-banana-2.1/edit",
        "/models/fal/kotoba-technologies/kotoba-stt/v1/speech-to-text",
        "/jobs/",
        "/jobs/job.with.dots",
    ],
)
def test_model_and_job_urls_serve_the_packaged_playground(tmp_path, monkeypatch, url):
    """Direct page navigation returns the index even with slashes or dots in IDs."""
    monkeypatch.chdir(tmp_path)
    with TestClient(server_app.create_app(tmp_path / "jobs")) as client:
        response = client.get(url, follow_redirects=False)
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/html")
        assert response.content == (server_app.WEBUI_DIR / "index.html").read_bytes()


@pytest.mark.req("SP-GEVANNI-129")
@pytest.mark.parametrize("url", ["/models/catalog.json", "/jobs/manifest.json"])
def test_existing_webui_files_take_precedence_over_page_routes(tmp_path, monkeypatch, url):
    """Built files keep their bytes and MIME even when their paths share a page prefix."""
    folder = tmp_path / "webui"
    target = folder / url.lstrip("/")
    target.parent.mkdir(parents=True)
    target.write_bytes(b'{"built": true}')
    (folder / "index.html").write_text("<!doctype html><title>Playground</title>", encoding="utf-8")
    monkeypatch.setattr(server_app, "WEBUI_DIR", folder)
    with TestClient(server_app.create_app(tmp_path / "jobs")) as client:
        response = client.get(url)
        assert response.status_code == 200
        assert response.content == target.read_bytes()
        assert response.headers["content-type"].startswith("application/json")


@pytest.mark.req("SP-GEVANNI-93")
def test_missing_playground_warns_and_keeps_the_api_available(tmp_path, monkeypatch, caplog):
    """An installation without the built Playground reports its absence and still serves the API."""
    monkeypatch.setattr(server_app, "WEBUI_DIR", tmp_path / "missing", raising=False)
    with caplog.at_level(logging.WARNING), TestClient(server_app.create_app(tmp_path)) as client:
        assert client.get("/api/providers").status_code == 200
        assert client.get("/").status_code == 404
    assert "WebUI" in caplog.text
    assert "REST API" in caplog.text
