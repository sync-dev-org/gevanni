"""Artifact records remain usable when providers omit format information."""

import asyncio
from dataclasses import replace

import pytest
from test_task_queue import TaskProvider, response, service, settled, submit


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
@pytest.mark.parametrize(
    "mime,hint,delivered_mime",
    [
        (None, "glb", "application/octet-stream"),
        ("application/x-opaque", None, "application/x-opaque"),
    ],
    ids=["missing-mime-provider-hint", "unknown-mime-without-hint"],
)
def test_missing_format_information_does_not_prevent_artifact_delivery(
    tmp_path, monkeypatch, mime, hint, delivered_mime
):
    """Missing or unknown MIME preserves completion and byte delivery through the cache."""
    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")

    async def exercise():
        async with service(
            tmp_path / "root",
            lambda r: response(count=1),
            provider=format_provider(mime, hint),
            cache_dir=tmp_path / "outside",
        ) as (client, app):
            url = await submit(client)
            body = await settled(client, app, url)
            assert body["status"] == "completed"
            artifact = body["tasks"][0]["artifacts"][0]
            assert artifact["mime_type"] == mime
            assert artifact["extension_hint"] == hint
            delivered = await client.get(artifact["url"])
            assert delivered.status_code == 200
            assert delivered.content == b"generation 1 image 1"
            assert delivered.headers["content-type"] == delivered_mime

    asyncio.run(exercise())
