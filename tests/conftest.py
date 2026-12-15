import json
import mimetypes
from pathlib import Path

import pytest
from cli_fixtures import create_cli as create_cli
from server_fixtures import cli_service as cli_service


@pytest.fixture
def topaz_express_job():
    """A video job that needs no local file or upload."""
    return {
        "app_id": "topaz/proteus/express",
        "parameters": {
            "source_container": "mp4",
            "source_external": {"presigned_url": "https://source.test/in?signature=sample"},
            "output_width": 64,
            "output_height": 48,
            "output_frame_rate": 24,
        },
    }


@pytest.fixture
def registered_topaz_registry():
    """Expose the Topaz models under a name absent from the default registry."""
    from gevanni.core import ProviderRegistry, default_registry

    topaz = next(provider for provider in default_registry().all() if provider.name == "topaz")

    class RegisteredProvider(topaz):
        name = "registered-video"

    registry = ProviderRegistry()
    registry.register(RegisteredProvider)
    return registry


@pytest.fixture(params=["builtin", "overridden"])
def host_mime_types(request, monkeypatch):
    """Supply host MIME tables without WebP or with conflicting file associations."""
    database = mimetypes.MimeTypes()
    if request.param == "overridden":
        for extension in (".png", ".webp", ".mp3"):
            database.add_type("application/x-host", extension)
        database.types_map_inv[True]["image/webp"] = [".host-webp"]
        database.types_map_inv[True]["audio/mpeg"] = [".host-audio"]
    monkeypatch.setattr(mimetypes, "_db", database)
    return database


@pytest.fixture
def raw_response():
    def load(name):
        return json.loads(
            (Path(__file__).parent / "fixtures" / f"{name}.json").read_text(encoding="utf-8")
        )

    return load


@pytest.fixture
def write_job(tmp_path):
    def write(app_id="gemini-nano-banana-2.1", parameters=None, **overrides):
        path = tmp_path / "job.json"
        payload = {
            "app_id": app_id,
            "parameters": {"prompt": "A friendly robot"} if parameters is None else parameters,
        }
        payload.update(overrides)
        with path.open("w", encoding="utf-8") as file:
            json.dump(payload, file, indent=2)
        return path

    return write
