"""The schemas in Runway's public OpenAPI that gevanni's models must match."""

import json
from pathlib import Path


def documented_models() -> dict[str, dict]:
    """Return the request schema of every documented model."""
    snapshot = Path(__file__).with_name("fixtures") / "runway-openapi-models.json"
    return json.loads(snapshot.read_text())["models"]
