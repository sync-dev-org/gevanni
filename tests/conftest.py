import json
from pathlib import Path

import pytest
from cli_fixtures import create_cli as create_cli
from core_fixtures import external_storage_secrets as external_storage_secrets
from server_fixtures import cli_service as cli_service
from server_fixtures import recover_cli as recover_cli


@pytest.fixture
def raw_response():
    def load(name):
        return json.loads((Path(__file__).parent / "fixtures" / f"{name}.json").read_text())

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
        with path.open("w") as file:
            json.dump(payload, file, indent=2)
        return path

    return write
