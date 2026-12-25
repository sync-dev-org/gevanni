"""The CLI's windowless launcher keeps service diagnostics in bounded files."""

import contextlib
import errno
import logging
import os
import re
import signal
import socket
import subprocess
import sys
import time
import tomllib
from contextlib import closing
from pathlib import Path

import httpx
import pytest


@pytest.mark.req("SP-GEVANNI-184")
def test_background_logging_captures_streams_and_rotates(tmp_path):
    """Standard output, standard error, and application logs survive log rotation."""
    from gevanni._windows_serve import _file_logging

    root = tmp_path / "service root"
    with _file_logging(root, max_bytes=512, backup_count=2):
        print("startup output 日本語")
        print("startup error", file=sys.stderr)
        logging.getLogger("service").warning("application warning")
    log = root / "logs" / "serve.log"
    content = log.read_text(encoding="utf-8")
    assert "startup output 日本語" in content
    assert "startup error" in content
    assert "application warning" in content

    with _file_logging(root, max_bytes=512, backup_count=2):
        for number in range(100):
            print(f"service event {number}: " + "x" * 60)
    files = sorted(log.parent.iterdir())
    assert len(files) == 3
    assert all(path.stat().st_size <= 512 for path in files)
    assert "service event 99" in log.read_text(encoding="utf-8")


@pytest.mark.req("SP-GEVANNI-184")
def test_background_launcher_records_startup_exceptions_without_standard_streams(tmp_path):
    """Failure to load the server runtime produces a file traceback and a failure exit code."""
    root = tmp_path / ".gevanni"
    code = """
import importlib.abc
import sys
from pathlib import Path
from gevanni._windows_serve import main

class BrokenRuntime(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path, target=None):
        if fullname == "uvicorn":
            raise RuntimeError("The server runtime could not initialize")

sys.meta_path.insert(0, BrokenRuntime())
home = Path(sys.argv[1])
Path.home = classmethod(lambda cls: home)
sys.stdout = sys.stderr = None
raise SystemExit(main())
"""
    result = subprocess.run(
        [sys.executable, "-c", code, str(tmp_path)], capture_output=True, timeout=20
    )
    assert result.returncode != 0, result.stderr
    content = (root / "logs" / "serve.log").read_text(encoding="utf-8")
    assert "Traceback" in content
    assert "The server runtime could not initialize" in content


@pytest.mark.req("SP-GEVANNI-228")
def test_background_launcher_leaves_a_cache_in_use_unchanged(tmp_path):
    """A second background service logs how to proceed and keeps the first server's files."""
    from gevanni.server.cache import DiskCache

    root = tmp_path / ".gevanni"
    writing = root / "cache" / ".pending-result" / "content"
    code = """
import sys
from pathlib import Path
import uvicorn
from gevanni._windows_serve import main

home = Path(sys.argv[1])
Path.home = classmethod(lambda cls: home)
uvicorn.run = lambda *args, **options: None
sys.stdout = sys.stderr = None
raise SystemExit(main())
"""
    with closing(DiskCache(root / "cache", max_bytes=100, artifact_url=str)):
        writing.parent.mkdir()
        writing.write_bytes(b"partial")
        result = subprocess.run(
            [sys.executable, "-c", code, str(tmp_path)], capture_output=True, timeout=120
        )
    assert writing.read_bytes() == b"partial"
    assert result.returncode == 1, result.stderr
    content = (root / "logs" / "serve.log").read_text(encoding="utf-8")
    assert str(root / "cache") in content
    assert "--cache-dir" in content


@pytest.mark.req("SP-GEVANNI-184")
def test_background_launcher_is_packaged_as_a_gui_executable():
    """The server package provides the console and windowless launchers for the service."""
    root = Path(__file__).resolve().parents[1]
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert project["gui-scripts"] == {"gevanni-background": "gevanni._windows_serve:main"}
    assert "gevanni" in project["scripts"]
    assert "gev" not in project["scripts"]


@pytest.mark.req("SP-GEVANNI-184")
def test_background_launcher_keeps_serving_and_writes_uvicorn_logs(tmp_path):
    """The windowless service retains the original log levels for startup, access, and warnings."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    # Adjust only the external server's listening port to isolate concurrent tests.
    code = """
import logging
import sys
from pathlib import Path
import uvicorn
from gevanni._windows_serve import main

home, port = sys.argv[1:]
Path.home = classmethod(lambda cls: Path(home))
run = uvicorn.run
def isolated_port(*args, **options):
    options["port"] = int(port)
    return run(*args, **options)
uvicorn.run = isolated_port

startup = uvicorn.Server.startup
async def startup_with_warning(self, sockets=None):
    await startup(self, sockets=sockets)
    logging.getLogger("uvicorn.error").warning("Server warning")
    logging.getLogger("gevanni.server").warning("Application warning")
uvicorn.Server.startup = startup_with_warning

sys.stdout = sys.stderr = None
raise SystemExit(main())
"""
    process = subprocess.Popen(
        [sys.executable, "-c", code, str(tmp_path), str(port)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0,
    )
    try:
        deadline = time.monotonic() + 15
        while True:
            assert process.poll() is None, process.communicate()
            try:
                response = httpx.get(
                    f"http://127.0.0.1:{port}/api/providers", timeout=0.5, trust_env=False
                )
                break
            except httpx.TransportError:
                if time.monotonic() >= deadline:
                    pytest.fail("The background service did not start within 15 seconds")
                time.sleep(0.05)
        assert response.status_code == 200
        assert process.poll() is None
    finally:
        if process.poll() is None:
            process.send_signal(signal.CTRL_BREAK_EVENT if os.name == "nt" else signal.SIGINT)
        try:
            process.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.communicate(timeout=10)
            raise
    content = (tmp_path / ".gevanni" / "logs" / "serve.log").read_text(encoding="utf-8")
    assert " INFO uvicorn.error: Application startup complete." in content
    assert any(
        " INFO uvicorn.access: " in line and "GET /api/providers HTTP/1.1" in line
        for line in content.splitlines()
    )
    assert " WARNING uvicorn.error: Server warning" in content
    assert " WARNING gevanni.server: Application warning" in content
    assert " INFO uvicorn.error: Application shutdown complete." in content


@contextlib.contextmanager
def _open_in_another_program(path, monkeypatch):
    """Keep a file from being renamed or removed, as an open handle does on Windows."""
    if os.name == "nt":
        with path.open(encoding="utf-8"):
            yield
        return

    def refuse(operation):
        def run(source, *args, **options):
            if Path(source) == path:
                raise PermissionError(errno.EACCES, "The file is in use", str(source))
            return operation(source, *args, **options)

        return run

    with monkeypatch.context() as patch:
        patch.setattr(os, "rename", refuse(os.rename))
        patch.setattr(os, "remove", refuse(os.remove))
        yield


@pytest.mark.req("SP-GEVANNI-184")
@pytest.mark.parametrize("held", ["serve.log", "serve.log.2"])
def test_background_logging_postpones_rotation_while_a_log_is_in_use(tmp_path, monkeypatch, held):
    """No line or old log is lost while a log is open elsewhere; rotation follows its release."""
    from gevanni._windows_serve import _file_logging

    logs = tmp_path / "logs"
    logs.mkdir()
    old = {f"serve.log.{number}": f"old {number}\n" for number in (1, 2, 3)}
    for name, text in old.items():
        (logs / name).write_text(text, encoding="utf-8")

    def contents():
        return {path.name: path.read_text(encoding="utf-8") for path in logs.iterdir()}

    logger = logging.getLogger("service")
    with _file_logging(tmp_path, max_bytes=2000, backup_count=3):
        with _open_in_another_program(logs / held, monkeypatch):
            for number in range(40):
                logger.info("line %d %s", number, "x" * 80)
            files = contents()
        current = files.pop("serve.log")
        assert re.findall(r"service: line (\d+) ", current) == [str(n) for n in range(40)]
        assert files == old

        logger.info("after the release")
        files = contents()
    assert "after the release" in files.pop("serve.log")
    assert files == {
        "serve.log.1": current,
        "serve.log.2": old["serve.log.1"],
        "serve.log.3": old["serve.log.2"],
    }


@pytest.mark.req("SP-GEVANNI-184")
def test_background_logging_continues_after_the_log_could_not_be_opened(tmp_path):
    """A log call returns while the log cannot be opened, and later lines are written again."""
    from gevanni._windows_serve import _file_logging

    log = tmp_path / "logs" / "serve.log"
    logger = logging.getLogger("service")
    with _file_logging(tmp_path):
        # A rotation closes the log and opens it again. A directory in its place refuses that.
        logging.getLogger().handlers[0].close()
        log.unlink()
        log.mkdir()
        logger.info("while the log cannot be opened")
        log.rmdir()
        logger.info("after the log can be opened")
    assert "after the log can be opened" in log.read_text(encoding="utf-8")
