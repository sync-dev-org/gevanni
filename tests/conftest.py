import json
from pathlib import Path

import pytest
from ruamel.yaml import YAML


@pytest.fixture
def raw_response():
    def load(name):
        return json.loads((Path(__file__).parent / "fixtures" / f"{name}.json").read_text())

    return load


@pytest.fixture
def write_job(tmp_path):
    def write(app_id="gemini-nano-banana-2.1", parameters=None, **overrides):
        path = tmp_path / "job.yaml"
        payload = {
            "app_id": app_id,
            "parameters": {"prompt": "A friendly robot"} if parameters is None else parameters,
            "output_dir": "output",
            "slug": "robot",
        }
        payload.update(overrides)
        with path.open("w") as file:
            YAML(typ="safe").dump(payload, file)
        return path

    return write
