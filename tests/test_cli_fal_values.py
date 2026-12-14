"""CLI integration tests for fal values."""

import json

import pytest
from test_fal_values import BY_APP, KOTOBA, value_transport
from typer.testing import CliRunner


@pytest.mark.req("SP-GEVANNI-75")
@pytest.mark.req("SP-GEVANNI-71")
def test_service_stores_value_json_without_writing_a_result_file(tmp_path, monkeypatch, create_cli):
    """The service stores a value-only result as JSON and writes no separate result file."""
    monkeypatch.setenv("FAL_KEY", "synthetic-private-key")
    monkeypatch.setenv("FAL_QUEUE_RUN_HOST", "queue.test")
    path = tmp_path / "job.json"
    path.write_text(
        json.dumps({"app_id": KOTOBA, "parameters": BY_APP[KOTOBA]["parameters"]}, indent=2),
        encoding="utf-8",
    )
    value = {"text": "transcript"}
    result = CliRunner().invoke(
        create_cli(transport=value_transport(value, [])), ["fal", "run", "-c", str(path)]
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["status"] == "completed"
    artifact = payload["tasks"][0]["artifacts"][0]
    assert artifact["mime_type"] == "application/json"
    assert create_cli.service().client.get(artifact["url"]).json() == value
    assert not (tmp_path / "out").exists()
