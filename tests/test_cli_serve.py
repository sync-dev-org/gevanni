"""CLI service startup and shutdown options."""

import os
import socket
import subprocess
import sys
import time

import httpx
import pytest
from typer.testing import CliRunner


@pytest.mark.req("SP-GEVANNI-72")
@pytest.mark.parametrize(
    "options,host,port",
    [([], "127.0.0.1", 8000), (["--host", "localhost", "--port", "8311"], "localhost", 8311)],
)
def test_serve_chooses_one_process_and_cli_defaults(tmp_path, monkeypatch, options, host, port):
    """Serve selects root, host, port and one process despite WEB_CONCURRENCY."""
    import uvicorn

    from gevanni.cli import create_app

    captured = []
    monkeypatch.setenv("WEB_CONCURRENCY", "4")
    monkeypatch.setattr(uvicorn, "run", lambda app, **kwargs: captured.append((app, kwargs)))
    result = CliRunner().invoke(create_app(), ["serve", "--root", str(tmp_path), *options])
    assert result.exit_code == 0, result.output
    [(app, options)] = captured
    assert app.state.root == tmp_path.resolve()
    assert options == {"host": host, "port": port, "workers": 1}


@pytest.mark.req("SP-GEVANNI-72")
def test_serve_listens_and_stops_cleanly_with_web_concurrency(tmp_path):
    """The CLI starts and shuts down its HTTP service despite WEB_CONCURRENCY."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    process = subprocess.Popen(
        [sys.executable, "-m", "gevanni", "serve", "--root", str(tmp_path), "--port", str(port)],
        env={**os.environ, "WEB_CONCURRENCY": "4"},
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        deadline = time.monotonic() + 15
        while True:
            assert process.poll() is None, process.communicate()
            try:
                response = httpx.get(f"http://127.0.0.1:{port}/api/providers", timeout=0.5)
                break
            except httpx.TransportError:
                if time.monotonic() >= deadline:
                    pytest.fail("The service did not start within 15 seconds")
                time.sleep(0.05)
        assert response.status_code == 200
        assert "gemini" in response.json()["providers"]
    finally:
        process.terminate()
        (_, stderr) = process.communicate(timeout=10)
    assert "Application shutdown complete" in stderr
    assert "parent process" not in stderr
