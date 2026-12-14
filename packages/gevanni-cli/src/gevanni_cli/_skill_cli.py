"""Install and remove the packaged Claude Code skill without service dependencies."""

import os
import shutil
from importlib.resources import as_file, files
from pathlib import Path
from tempfile import TemporaryDirectory

MARKER = ".gevanni-skill"


def skill_directory() -> Path:
    config = os.environ.get("CLAUDE_CONFIG_DIR")
    root = Path(config).expanduser() if config else Path.home() / ".claude"
    return root.absolute() / "skills" / "gevanni"


def _require_owned(destination: Path) -> None:
    if destination.is_symlink() or not (destination / MARKER).is_file():
        raise ValueError(
            f"Refusing to change {destination}: it is a link or has no {MARKER} file "
            "identifying a gevanni installation. Back up and move that path yourself, "
            "or choose another Claude Code configuration with CLAUDE_CONFIG_DIR."
        )


def install_skill() -> Path:
    destination = skill_directory()
    if destination.exists() or destination.is_symlink():
        _require_owned(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    # Prepare all new resources before removing an older managed installation.
    with TemporaryDirectory(prefix=".gevanni-skill-", dir=destination.parent) as temporary:
        staged = Path(temporary) / "gevanni"
        with as_file(files("gevanni_cli").joinpath("skills", "gevanni")) as source:
            shutil.copytree(source, staged)
        (staged / MARKER).write_text("Installed by gev skill install.\n", encoding="utf-8")
        if destination.exists() or destination.is_symlink():
            _require_owned(destination)
            shutil.rmtree(destination)
        staged.replace(destination)
    return destination


def uninstall_skill() -> tuple[Path, bool]:
    destination = skill_directory()
    if not destination.exists() and not destination.is_symlink():
        return destination, False
    _require_owned(destination)
    shutil.rmtree(destination)
    return destination, True
