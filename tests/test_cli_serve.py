"""CLI service startup and shutdown options."""

import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner


@pytest.mark.req("SP-GEVANNI-72")
@pytest.mark.req("SP-GEVANNI-119")
@pytest.mark.parametrize(
    "options,host,port",
    [([], "127.0.0.1", 8716), (["--host", "localhost", "--port", "8311"], "localhost", 8311)],
)
def test_serve_chooses_one_process_and_cli_defaults(tmp_path, monkeypatch, options, host, port):
    """Serve selects root, host, port and one process despite WEB_CONCURRENCY."""
    import uvicorn

    from gevanni.cli import app as cli_app

    captured = []
    monkeypatch.setenv("WEB_CONCURRENCY", "4")
    monkeypatch.setattr(uvicorn, "run", lambda app, **kwargs: captured.append((app, kwargs)))
    result = CliRunner().invoke(cli_app, ["serve", "--root", str(tmp_path), *options])
    assert result.exit_code == 0, result.output
    [(app, options)] = captured
    assert (tmp_path / "cache").is_dir()
    assert options == {"host": host, "port": port, "workers": 1}


@pytest.mark.req("SP-GEVANNI-72")
@pytest.mark.req("SP-GEVANNI-184")
def test_serve_listens_and_stops_cleanly_with_web_concurrency(tmp_path):
    """The installed gevanni serve command keeps Uvicorn's console logging and stops cleanly."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    executable = Path(sys.executable).with_name("gevanni.exe" if os.name == "nt" else "gevanni")
    process = subprocess.Popen(
        [str(executable), "serve", "--root", str(tmp_path), "--port", str(port)],
        env={**os.environ, "WEB_CONCURRENCY": "4"},
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0,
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
        if process.poll() is None:
            process.send_signal(
                signal.CTRL_BREAK_EVENT if sys.platform == "win32" else signal.SIGINT
            )
        try:
            stdout, stderr = process.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.communicate(timeout=10)
            raise
    assert "INFO:     Application startup complete." in stderr
    assert "INFO:     Application shutdown complete." in stderr
    assert "Application startup complete" not in stdout
    assert any(
        line.startswith("INFO:     ") and '"GET /api/providers HTTP/1.1" 200 OK' in line
        for line in stdout.splitlines()
    )
    assert "GET /api/providers" not in stderr
    assert "parent process" not in stderr
    with pytest.raises(httpx.TransportError):
        httpx.get(f"http://127.0.0.1:{port}/api/providers", timeout=0.5)


@pytest.mark.req("SP-GEVANNI-72")
def test_serve_without_root_uses_gevanni_in_the_home_directory(tmp_path, monkeypatch):
    """Without --root, gevanni serve uses ~/.gevanni instead of the current directory."""
    import uvicorn

    from gevanni.cli import app as cli_app

    home = tmp_path / "home"
    home.mkdir()
    workdir = tmp_path / "elsewhere"
    workdir.mkdir()
    monkeypatch.chdir(workdir)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    monkeypatch.setattr(uvicorn, "run", lambda app, **kwargs: captured.append(app))
    captured = []
    result = CliRunner().invoke(cli_app, ["serve"])
    assert result.exit_code == 0, result.output
    [app] = captured
    assert (home / ".gevanni/cache").is_dir()
