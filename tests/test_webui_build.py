import runpy
import subprocess
from pathlib import Path, PureWindowsPath

import pytest


@pytest.mark.req("SP-GEVANNI-95")
@pytest.mark.parametrize("difference", [None, "changed", "missing", "extra"])
@pytest.mark.parametrize("windows_paths", [False, True], ids=["native", "windows"])
def test_release_check_rejects_outdated_or_incomplete_webui(
    tmp_path, monkeypatch, difference, windows_paths, capsys
):
    """Release checks report package paths with slashes on every OS and accept matching builds."""
    check = runpy.run_path(str(Path(__file__).parents[1] / "scripts" / "check_webui.py"))["check"]
    packaged = tmp_path / "src" / "gevanni" / "server" / "webui"
    packaged.mkdir(parents=True)
    (tmp_path / "webui").mkdir()
    (packaged / "index.html").write_bytes(b"<script src='/assets/app.js'></script>")
    (packaged / "assets").mkdir()
    (packaged / "assets" / "app.js").write_bytes(b"app")
    if difference == "changed":
        (packaged / "assets" / "app.js").write_bytes(b"old")
    elif difference == "missing":
        (packaged / "assets" / "app.js").unlink()
    elif difference == "extra":
        (packaged / "assets" / "old.js").write_bytes(b"obsolete")
    before = {p.relative_to(packaged): p.read_bytes() for p in packaged.rglob("*") if p.is_file()}

    def build(command, *, cwd, check):
        assert command[:5] == ["npm", "run", "build", "--", "--outDir"]
        assert command[-1] == "--emptyOutDir"
        assert cwd == tmp_path / "webui"
        assert check is True
        output = Path(command[5])
        (output / "assets").mkdir()
        (output / "index.html").write_bytes(b"<script src='/assets/app.js'></script>")
        (output / "assets" / "app.js").write_bytes(b"app")

    monkeypatch.setattr(subprocess, "run", build)
    with monkeypatch.context() as platform:
        if windows_paths:
            relative_to = Path.relative_to
            platform.setattr(
                Path,
                "relative_to",
                lambda path, *args, **kwargs: PureWindowsPath(relative_to(path, *args, **kwargs)),
            )
        assert check(tmp_path) == (0 if difference is None else 1)
    assert before == {
        p.relative_to(packaged): p.read_bytes() for p in packaged.rglob("*") if p.is_file()
    }
    message = capsys.readouterr().out
    assert ("match" if difference is None else "assets/") in message
    assert "\\" not in message
