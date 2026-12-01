"""Confine local input, export and record paths to the real service root."""

from pathlib import Path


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
