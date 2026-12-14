"""The service embeds each settled task before the cache publishes the result."""

import base64
import io
import json

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from server_fixtures import standard_app
from test_image_metadata import jpeg_parts, png_chunks, read_record


@pytest.mark.req("SP-GEVANNI-97")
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

    app = standard_app(
        tmp_path / "root", cache_dir=tmp_path / "shared", transport=httpx.MockTransport(respond)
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
            if body["status"] not in {"queued", "in_progress"}:
                break
            time.sleep(0.005)
        assert body["status"] == "completed", body
        ref.pop("cache_id")
        assert body["job"] == payload
        assert len(body["tasks"]) == 2
        for task in body["tasks"]:
            artifact = task["artifacts"][0]
            data = client.get(artifact["url"]).content
            record = read_record(data)
            assert record["schema_version"] == 4
            assert record["parameters"] == {
                key: task["parameters"][key] for key in record["parameters"]
            }
            assert record["input_files"] == task["input_files"]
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
