"""The service embeds each settled task before digestore chooses the content key."""

import base64
import hashlib
import io
import json

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from test_image_metadata import jpeg_parts, png_chunks, read_record

from gevanni.server import create_app


@pytest.mark.req("SP-GEVANNI-97")
@pytest.mark.req("SP-GEVANNI-104")
@pytest.mark.req("SP-GEVANNI-114")
@pytest.mark.parametrize("format", ["PNG", "JPEG"])
@pytest.mark.parametrize("matrix", [False, True])
def test_embedded_task_record_matches_settled_input_and_stored_digest(
    tmp_path, monkeypatch, format, matrix
):
    """Metadata is task-local, replayable and lossless; digest identifies the final embedded
    bytes."""
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-key")
    buffer = io.BytesIO()
    Image.new("RGB", (8, 6), (10, 70, 120)).save(buffer, format=format)
    original = buffer.getvalue()
    mime = "image/png" if format == "PNG" else "image/jpeg"

    def respond(request):
        return httpx.Response(
            200,
            json={
                "id": "accepted",
                "status": "completed",
                "steps": [
                    {
                        "type": "model_output",
                        "content": [
                            {
                                "type": "image",
                                "mime_type": mime,
                                "data": base64.b64encode(original).decode(),
                            }
                        ],
                    }
                ],
            },
        )

    app = create_app(
        tmp_path / "root", store_dir=tmp_path / "shared", transport=httpx.MockTransport(respond)
    )
    with TestClient(app) as client:
        ref = client.post("/api/uploads", files={"file": ("reference.png", original, mime)}).json()[
            "input"
        ]
        payload = {
            "app_id": "gemini-nano-banana-2.1",
            "parameters": {"prompt": "Bird", "images": [ref]},
            "iterations": 2,
        }
        if matrix:
            payload["matrix_axes"] = {
                "mode": "cartesian",
                "axes": [{"field": "prompt", "values": ["One", "Two"]}],
            }
        url = client.post("/api/providers/gemini/jobs", json=payload).json()["status_url"]
        import time

        for _ in range(400):
            body = client.get(url).json()
            if body["status"] != "running":
                break
            time.sleep(0.005)
        assert body["status"] == "completed", body
        assert body["job"] == payload
        assert len(body["tasks"]) == 2
        for task in body["tasks"]:
            assert not task["helper_warnings"]
            artifact = task["artifacts"][0]
            data = client.get(artifact["url"]).content
            record = read_record(data)
            assert artifact["digest"] == "sha256:" + hashlib.sha256(data).hexdigest()
            assert artifact["size_bytes"] == len(data)
            assert record["schema_version"] == 3
            assert record["parameters"] == task["parameters"]
            assert record["input_files"] == [{"input": ref, "sha256": ref["digest"][7:]}]
            assert len(record["results"]) == 1
            assert record["generator"]["provider"] == "gemini"
            assert {"output_dir", "slug", "version"}.isdisjoint(record)
            assert "synthetic-key" not in json.dumps(record)
            if format == "PNG":
                assert [c for c in png_chunks(data) if c[0] == b"IDAT"] == [
                    c for c in png_chunks(original) if c[0] == b"IDAT"
                ]
            else:
                assert jpeg_parts(data)[1] == jpeg_parts(original)[1]
        assert not (tmp_path / "root/output").exists()


@pytest.mark.req("SP-GEVANNI-63")
@pytest.mark.req("SP-GEVANNI-97")
def test_embedding_uses_recorded_input_hash_after_original_input_disappears(tmp_path, monkeypatch):
    """Once accepted, retrieval and embedding need no further reads of the caller's input file."""
    import time

    from test_image_metadata import image_bytes
    from test_library import image_response

    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-key")
    original = image_bytes()
    root = tmp_path / "root"
    root.mkdir()
    source = root / "reference.png"
    source.write_bytes(original)

    def respond(request):
        source.unlink()
        return httpx.Response(200, json=image_response(data=original))

    with TestClient(create_app(root, transport=httpx.MockTransport(respond))) as client:
        reply = client.post(
            "/api/providers/gemini/jobs",
            json={
                "app_id": "gemini-nano-banana-2.1",
                "parameters": {"prompt": "Bird", "images": ["reference.png"]},
            },
        )
        assert reply.status_code == 202
        url = reply.json()["status_url"]
        for _ in range(400):
            body = client.get(url).json()
            if body["status"] != "running":
                break
            time.sleep(0.005)
        assert body["status"] == "completed", body
        task = body["tasks"][0]
        assert task["helper_warnings"] == []
        record = read_record(client.get(task["artifacts"][0]["url"]).content)
        assert record["input_files"] == [
            {"path": "reference.png", "sha256": hashlib.sha256(original).hexdigest()}
        ]
