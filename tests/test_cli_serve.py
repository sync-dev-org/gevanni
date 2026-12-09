"""CLI service startup and shutdown options."""

import json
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

_BROWSER_PROBE = r"""
import json
import runpy
import sys
import webbrowser
from pathlib import Path

from pathlib import Path

import httpx

events, behavior, probe_url, *arguments = sys.argv[1:]

def open_browser(url):
    try:
        response = httpx.get(probe_url, timeout=3, trust_env=False)
        event = {"url": url, "status": response.status_code}
    except Exception as error:
        event = {"url": url, "error": str(error)}
    with Path(events).open("a") as stream:
        stream.write(json.dumps(event) + "\n")
    if behavior == "error":
        raise webbrowser.Error("No browser available")
    return behavior != "false"

webbrowser.open = open_browser
sys.argv = ["gev", *arguments]
runpy.run_module("gevanni", run_name="__main__")
"""


def _start_browser_probe(root, events, behavior, host, port, *, open_browser=True):
    probe_host = "[::1]" if ":" in host else "127.0.0.1"
    return subprocess.Popen(
        [
            sys.executable,
            "-c",
            _BROWSER_PROBE,
            str(events),
            behavior,
            f"http://{probe_host}:{port}/api/providers",
            "serve",
            "--root",
            str(root),
            "--host",
            host,
            "--port",
            str(port),
            *(["--open"] if open_browser else []),
        ],
        env={**os.environ, "WEB_CONCURRENCY": "4"},
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0,
    )


def _stop_probe(process):
    if process.poll() is None:
        process.send_signal(signal.CTRL_BREAK_EVENT if sys.platform == "win32" else signal.SIGINT)
    try:
        return process.communicate(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.communicate(timeout=10)
        raise


@pytest.mark.req("SP-GEVANNI-143")
@pytest.mark.parametrize(
    "host,url_host,behavior",
    [
        ("127.0.0.1", "127.0.0.1", "success"),
        ("0.0.0.0", "127.0.0.1", "false"),
        ("::", "127.0.0.1", "error"),
        ("::1", "[::1]", "success"),
    ],
)
def test_open_browser_once_after_listening_and_keep_serving(tmp_path, host, url_host, behavior):
    """The browser opens once after HTTP is ready, and browser failure leaves HTTP running."""
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    with socket.socket(family) as sock:
        try:
            sock.bind((host, 0))
        except OSError:
            if family == socket.AF_INET6:
                pytest.skip("IPv6 loopback is unavailable")
            raise
        port = sock.getsockname()[1]
    root, events = tmp_path / "new service root", tmp_path / "browser.jsonl"
    process = _start_browser_probe(root, events, behavior, host, port)
    probe_host = "[::1]" if ":" in host else "127.0.0.1"
    try:
        deadline = time.monotonic() + 15
        while not events.exists() or not events.read_text().endswith("\n"):
            assert process.poll() is None, process.communicate()
            if time.monotonic() >= deadline:
                pytest.fail("The service did not open the browser within 15 seconds")
            time.sleep(0.05)
        for _ in range(2):
            response = httpx.get(f"http://{probe_host}:{port}/", timeout=3, trust_env=False)
            assert response.status_code == 200
        assert root.is_dir()
        url = f"http://{url_host}:{port}/"
        assert [json.loads(line) for line in events.read_text().splitlines()] == [
            {"url": url, "status": 200}
        ]
        assert process.poll() is None
    finally:
        stdout, stderr = _stop_probe(process)
    if behavior != "success":
        assert "browser" in stdout + stderr
        assert url in stdout + stderr
    assert "Application shutdown complete" in stderr


@pytest.mark.req("SP-GEVANNI-143")
def test_no_browser_without_open_option(tmp_path):
    """The service serves HTTP without opening a browser when --open is omitted."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    events = tmp_path / "browser.jsonl"
    process = _start_browser_probe(
        tmp_path / "root", events, "success", "127.0.0.1", port, open_browser=False
    )
    try:
        deadline = time.monotonic() + 15
        while True:
            assert process.poll() is None, process.communicate()
            try:
                response = httpx.get(f"http://127.0.0.1:{port}/", timeout=0.5, trust_env=False)
                break
            except httpx.TransportError:
                if time.monotonic() >= deadline:
                    pytest.fail("The service did not start within 15 seconds")
                time.sleep(0.05)
        assert response.status_code == 200
        assert not events.exists()
    finally:
        _stop_probe(process)


@pytest.mark.req("SP-GEVANNI-143")
def test_no_browser_when_service_cannot_listen(tmp_path):
    """A port already in use prevents startup and never opens the browser."""
    events = tmp_path / "browser.jsonl"
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen()
        port = sock.getsockname()[1]
        process = _start_browser_probe(tmp_path / "root", events, "success", "127.0.0.1", port)
        try:
            stdout, stderr = process.communicate(timeout=15)
            assert process.returncode != 0
            assert "address already in use" in (stdout + stderr).lower() or "10048" in stderr
            assert not events.exists()
        finally:
            _stop_probe(process)


@pytest.mark.req("SP-GEVANNI-72")
@pytest.mark.parametrize(
    "options,host,port",
    [([], "127.0.0.1", 8716), (["--host", "localhost", "--port", "8311"], "localhost", 8311)],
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
            (_, stderr) = process.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.communicate(timeout=10)
            raise
    assert "Application shutdown complete" in stderr
    assert "parent process" not in stderr
    with pytest.raises(httpx.TransportError):
        httpx.get(f"http://127.0.0.1:{port}/api/providers", timeout=0.5)


@pytest.mark.req("SP-GEVANNI-72")
def test_serve_without_root_uses_gevanni_in_the_home_directory(tmp_path, monkeypatch):
    """Without --root, gev serve uses ~/.gevanni instead of the current directory."""
    import uvicorn

    from gevanni.cli import create_app

    home = tmp_path / "home"
    home.mkdir()
    workdir = tmp_path / "elsewhere"
    workdir.mkdir()
    monkeypatch.chdir(workdir)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    monkeypatch.setattr(uvicorn, "run", lambda app, **kwargs: captured.append(app))
    captured = []
    result = CliRunner().invoke(create_app(), ["serve"])
    assert result.exit_code == 0, result.output
    [app] = captured
    assert app.state.root == (home / ".gevanni").resolve()
