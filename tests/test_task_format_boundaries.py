"""Artifact records remain usable when providers omit format information."""

import asyncio
import json
from dataclasses import replace

import httpx
import pytest
from test_task_queue import TaskProvider, job, response, service, submit
from typer.testing import CliRunner

from gevanni.cli import create_app
from gevanni.core import ProviderRegistry


def format_provider(mime, hint):
    class FormatProvider(TaskProvider):
        def interpret(self, payload):
            result = super().interpret(payload)
            return replace(
                result,
                media=tuple(
                    replace(item, mime_type=mime, extension_hint=hint) for item in result.media
                ),
            )

    return FormatProvider


@pytest.mark.req("SP-GEVANNI-36")
@pytest.mark.req("SP-GEVANNI-51")
@pytest.mark.req("SP-GEVANNI-66")
@pytest.mark.req("SP-GEVANNI-70")
@pytest.mark.req("SP-GEVANNI-85")
@pytest.mark.parametrize(
    "mime,hint,suffix,delivered_mime",
    [
        (None, "glb", ".glb", "application/octet-stream"),
        ("application/x-opaque", None, ".bin", "application/x-opaque"),
    ],
    ids=["missing-mime-provider-hint", "unknown-mime-without-hint"],
)
def test_format_information_does_not_prevent_job_history_or_delivery(
    tmp_path, monkeypatch, mime, hint, suffix, delivered_mime
):
    """Missing or unknown MIME preserves completion, listing, bytes and a usable download name."""
    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")

    async def exercise():
        async with service(
            tmp_path / "root",
            lambda r: response(count=1),
            provider=format_provider(mime, hint),
            store_dir=tmp_path / "outside",
        ) as (client, app):
            urls = [await submit(client), await submit(client)]
            await asyncio.gather(*(app.state.jobs.tasks[u.rsplit("/", 1)[1]] for u in urls))
            body = (await client.get(urls[0])).json()
            assert body["status"] == "completed"
            artifact = body["tasks"][0]["artifacts"][0]
            assert artifact["filename"].endswith(suffix)
            assert artifact["mime_type"] == mime
            assert artifact["extension_hint"] == hint
            history = await client.get("/api/jobs")
            assert history.status_code == 200
            assert {item["id"] for item in history.json()["jobs"]} == {
                u.rsplit("/", 1)[1] for u in urls
            }
            delivered = await client.get(artifact["url"])
            assert delivered.status_code == 200
            assert delivered.content == b"generation 1 image 1"
            assert delivered.headers["content-type"] == delivered_mime
            assert artifact["filename"] in delivered.headers["content-disposition"]
            assert not list((tmp_path / "outside/tmp").glob("lend-*"))

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-51")
@pytest.mark.req("SP-GEVANNI-66")
@pytest.mark.req("SP-GEVANNI-70")
def test_cli_uses_provider_extension_for_missing_mime_through_download(
    tmp_path, cli_service, monkeypatch
):
    """CLI output identifies the provider format and its artifact can be downloaded unchanged."""
    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")
    registry = ProviderRegistry()
    registry.register(format_provider(None, "glb"))
    running = cli_service(
        registry=registry, transport=httpx.MockTransport(lambda r: response(count=1))
    )
    config = tmp_path / "job.json"
    config.write_text(json.dumps(job()))
    cli = create_app(registry=registry)
    result = CliRunner().invoke(cli, ["example", "run", "-c", str(config), "--server", running.url])
    assert result.exit_code == 0, result.output
    body = json.loads(result.stdout)
    artifact = body["tasks"][0]["artifacts"][0]
    assert artifact["filename"].endswith(".glb")
    destination = tmp_path / artifact["filename"]
    downloaded = CliRunner().invoke(
        cli,
        [
            "example",
            "download",
            "--job-id",
            body["id"],
            "--task",
            "1",
            "--artifact",
            "1",
            "--output",
            str(destination),
            "--server",
            running.url,
        ],
    )
    assert downloaded.exit_code == 0, downloaded.output
    assert destination.suffix == ".glb"
    assert destination.read_bytes() == b"generation 1 image 1"
