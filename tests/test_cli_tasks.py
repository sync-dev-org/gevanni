import hashlib
import json

import httpx
import pytest
from test_cli import cli_app
from test_cli_gemini_models import inline, interaction
from test_server_job_service import MODEL, fal_response
from typer.testing import CliRunner


def two_images(request):
    images = [inline("image", "image/png", f"generation 1 image {n}".encode()) for n in (1, 2)]
    return httpx.Response(200, json=interaction("gemini-nano-banana-2.1", images))


@pytest.mark.req("SP-GEVANNI-66")
@pytest.mark.req("SP-GEVANNI-100")
def test_cli_submits_tasks_without_output_settings(tmp_path, cli_service, monkeypatch):
    """CLI results identify artifacts and their source task."""
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-key")
    service = cli_service(transport=httpx.MockTransport(two_images))
    path = tmp_path / "job.json"
    path.write_text(
        json.dumps({"app_id": "gemini-nano-banana-2.1", "parameters": {"prompt": "Bird"}}),
        encoding="utf-8",
    )
    cli = cli_app()
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "gemini",
            "run",
            "-c",
            str(path),
            "--server",
            service.url,
            "--out",
            str(tmp_path / "run"),
        ],
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["tasks"][0]["number"] == 1
    assert len(payload["tasks"][0]["artifacts"]) == 2
    assert payload["tasks"][0]["artifacts"][0]["url"].startswith("/api/artifacts/")


@pytest.mark.req("SP-GEVANNI-66")
@pytest.mark.req("SP-GEVANNI-70")
def test_cli_downloads_one_artifact_without_overwriting_existing_file(
    tmp_path, cli_service, monkeypatch
):
    """A CLI download uses task/artifact identity and keeps existing caller files intact."""
    import time

    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-key")
    service = cli_service(transport=httpx.MockTransport(two_images))
    accepted = service.client.post(
        "/api/providers/gemini/jobs",
        json={"app_id": "gemini-nano-banana-2.1", "parameters": {"prompt": "Bird"}},
    ).json()
    for _ in range(400):
        status = service.client.get(accepted["status_url"]).json()
        if status["status"] not in {"queued", "in_progress"}:
            break
        time.sleep(0.005)
    target = tmp_path / "download.png"
    cli = cli_app()
    args = [
        "gemini",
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
def test_cli_exports_job_artifacts_under_the_caller_selected_directory(
    tmp_path, cli_service, monkeypatch
):
    """Export saves job artifacts locally and preserves them on a repeated export."""
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-key")
    root = tmp_path / "service"
    service = cli_service(root=root, transport=httpx.MockTransport(two_images))
    path = tmp_path / "job.json"
    path.write_text(
        json.dumps({"app_id": "gemini-nano-banana-2.1", "parameters": {"prompt": "Bird"}}),
        encoding="utf-8",
    )
    cli = cli_app()
    runner = CliRunner()
    generated = runner.invoke(
        cli,
        [
            "gemini",
            "run",
            "-c",
            str(path),
            "--server",
            service.url,
            "--out",
            str(tmp_path / "run"),
        ],
    )
    assert generated.exit_code == 0, generated.output
    identifier = json.loads(generated.stdout)["id"]
    caller = tmp_path / "caller"
    caller.mkdir()
    monkeypatch.chdir(caller)
    arguments = [
        "gemini",
        "export",
        "--job-id",
        identifier,
        "--out",
        "exports",
        "--server",
        service.url,
    ]
    exported = runner.invoke(cli, arguments)
    assert exported.exit_code == 0, exported.output
    names = [f"exports/{identifier}/1-{n}.png" for n in (1, 2)]
    assert [(caller / n).read_bytes() for n in names] == [
        b"generation 1 image 1",
        b"generation 1 image 2",
    ]
    assert (caller / "exports" / identifier / "job.json").is_file()
    assert not (root / "exports").exists()
    failed = runner.invoke(cli, arguments)
    assert failed.exit_code == 1, failed.output
    assert (caller / names[0]).read_bytes() == b"generation 1 image 1"


@pytest.mark.req("SP-GEVANNI-176")
@pytest.mark.req("SP-GEVANNI-188")
@pytest.mark.req("SP-GEVANNI-199")
def test_cli_recovers_live_job_and_direct_reference_through_standard_service(
    tmp_path, cli_service, monkeypatch
):
    """Both CLI inputs recover existing provider bytes through the standard server."""
    monkeypatch.setenv("FAL_KEY", "synthetic-key")
    monkeypatch.setenv("FAL_QUEUE_RUN_HOST", "https://provider.test")
    requests = []

    def respond(request):
        requests.append((request.method, request.url.path))
        return fal_response(request)

    service = cli_service(transport=httpx.MockTransport(respond))
    submitted = service.client.post(
        "/api/providers/fal/jobs",
        json={"app_id": MODEL, "parameters": {"prompt": "Bird"}},
    )
    assert submitted.status_code == 202, submitted.text
    accepted = submitted.json()
    assert service.client.get(f"{accepted['status_url']}/events").status_code == 200
    snapshot = service.client.get(accepted["status_url"]).json()
    reference = snapshot["tasks"][0]["reference"]
    requests.clear()

    local_dir = tmp_path / "jobs"
    direct_dir = tmp_path / "requests"
    for args in (
        ["--job-id", accepted["id"], "--out", str(local_dir)],
        ["--reference", json.dumps(reference), "--out", str(direct_dir)],
    ):
        result = CliRunner().invoke(
            cli_app(),
            ["fal", "retry", "--server", service.url, *args],
        )
        assert result.exit_code == 0, result.output

    local = local_dir / accepted["id"]
    record = json.loads((local / "job.json").read_bytes())
    info = record["tasks"][0]["artifacts"][0]
    assert (local / info["filename"]).read_bytes() == b"generated"
    assert info["sha256"] == hashlib.sha256(b"generated").hexdigest()

    checksum = hashlib.sha256(reference["request_id"].encode("utf-8")).hexdigest()
    recovered = direct_dir / f"request-{checksum}"
    result = json.loads((recovered / "result.json").read_bytes())
    assert result["request_id"] == reference["request_id"]
    assert result["reference"]["model"] == MODEL
    files = list(recovered.glob("*.pdf"))
    assert len(files) == 2
    assert all(path.read_bytes() == b"generated" for path in files)
    assert [method for method, _ in requests] == ["GET"] * 8
