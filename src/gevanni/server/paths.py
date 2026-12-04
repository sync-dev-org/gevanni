"""Resolve content store paths and confine input, export and record paths to the root."""

from pathlib import Path


def resolve_store_dir(path: str | Path) -> Path:
    """Normalize a content store directory, including one that does not yet exist."""
    return Path(path).resolve()


def resolve_path(root: Path, path: str | Path) -> Path:
    """Resolve a local path and reject destinations outside the real service root."""
    try:
        root = root.resolve()
        resolved = (root / path).resolve()
    except (OSError, RuntimeError, ValueError):
        raise ValueError("Path cannot be resolved within the service root") from None
    if not resolved.is_relative_to(root):
        raise ValueError("Local paths must stay within the service root")
    return resolved
