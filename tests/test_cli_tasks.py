import json

import httpx
import pytest
from test_task_queue import TaskProvider, response
from typer.testing import CliRunner

from gevanni.cli import create_app
from gevanni.core import ProviderRegistry


@pytest.mark.req("SP-GEVANNI-66")
@pytest.mark.req("SP-GEVANNI-116")
def test_cli_submits_tasks_without_output_settings_and_retries_same_job(
    tmp_path, cli_service, monkeypatch
):
    """CLI results identify task artifacts and retry uses the existing job ID."""
    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")
    registry = ProviderRegistry()
    registry.register(TaskProvider)
    service = cli_service(registry=registry, transport=httpx.MockTransport(lambda r: response()))
    path = tmp_path / "job.json"
    path.write_text(
        json.dumps({"app_id": "example-image", "parameters": {"prompt": "Bird"}}), encoding="utf-8"
    )
    cli = create_app(registry=registry)
    runner = CliRunner()
    result = runner.invoke(cli, ["example", "run", "-c", str(path), "--server", service.url])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["tasks"][0]["number"] == 1
    assert len(payload["tasks"][0]["artifacts"]) == 2
    assert payload["tasks"][0]["artifacts"][0]["digest"].startswith("sha256:")
    retried = runner.invoke(
        cli, ["example", "retry", "--job-id", payload["id"], "--server", service.url]
    )
    assert retried.exit_code == 0, retried.output
    assert json.loads(retried.stdout)["id"] == payload["id"]


@pytest.mark.req("SP-GEVANNI-66")
@pytest.mark.req("SP-GEVANNI-70")
def test_cli_downloads_one_artifact_without_overwriting_existing_file(
    tmp_path, cli_service, monkeypatch
):
    """A CLI download uses task/artifact identity and keeps existing caller files intact."""
    import time

    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")
    registry = ProviderRegistry()
    registry.register(TaskProvider)
    service = cli_service(registry=registry, transport=httpx.MockTransport(lambda r: response()))
    accepted = service.client.post(
        "/api/providers/example/jobs",
        json={"app_id": "example-image", "parameters": {"prompt": "Bird"}},
    ).json()
    for _ in range(400):
        status = service.client.get(accepted["status_url"]).json()
        if status["status"] != "running":
            break
        time.sleep(0.005)
    target = tmp_path / "download.png"
    cli = create_app(registry=registry)
    args = [
        "example",
        "download",
        "--job-id",
        accepted["id"],
        "--task",
        "1",
        "--artifact",
        "2",
        "--output",
        str(target),
        "--server",
        service.url,
    ]
    result = CliRunner().invoke(cli, args)
    assert result.exit_code == 0, result.output
    assert target.read_bytes() == b"generation 1 image 2"
    original = target.read_bytes()
    assert CliRunner().invoke(cli, args).exit_code == 1
    assert target.read_bytes() == original


@pytest.mark.req("SP-GEVANNI-45")
@pytest.mark.req("SP-GEVANNI-100")
def test_cli_exports_job_artifacts_under_the_service_root(tmp_path, cli_service, monkeypatch):
    """Export sends a service directory and job ID over HTTP, preserving existing files on retry."""
    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")
    registry = ProviderRegistry()
    registry.register(TaskProvider)
    root = tmp_path / "service"
    service = cli_service(
        root=root, registry=registry, transport=httpx.MockTransport(lambda r: response())
    )
    path = tmp_path / "job.json"
    path.write_text(
        json.dumps({"app_id": "example-image", "parameters": {"prompt": "Bird"}}), encoding="utf-8"
    )
    cli = create_app(registry=registry)
    runner = CliRunner()
    generated = runner.invoke(cli, ["example", "run", "-c", str(path), "--server", service.url])
    assert generated.exit_code == 0, generated.output
    identifier = json.loads(generated.stdout)["id"]
    caller = tmp_path / "caller"
    caller.mkdir()
    monkeypatch.chdir(caller)
    arguments = [
        "example",
        "export",
        "--job-id",
        identifier,
        "--directory",
        "exports",
        "--server",
        service.url,
    ]
    exported = runner.invoke(cli, arguments)
    assert exported.exit_code == 0, exported.output
    names = [f"exports/{identifier}/1-{n}.png" for n in (1, 2)]
    assert json.loads(exported.stdout) == {"id": identifier, "files": names}
    assert [(root / n).read_bytes() for n in names] == [
        b"generation 1 image 1",
        b"generation 1 image 2",
    ]
    assert not (caller / "exports").exists()
    failed = runner.invoke(cli, arguments)
    assert failed.exit_code == 1, failed.output
    assert "409" in failed.output
    assert (root / names[0]).read_bytes() == b"generation 1 image 1"
