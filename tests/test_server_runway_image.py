"""REST discovery of the Runway image, mesh and recipe parameters."""

import json
import subprocess
import sys
from pathlib import Path

import httpx
import pytest


@pytest.mark.req("SP-GEVANNI-215")
@pytest.mark.req("SP-GEVANNI-161")
@pytest.mark.req("SP-GEVANNI-162")
@pytest.mark.req("SP-GEVANNI-167")
def test_runway_rest_lists_image_mesh_and_recipe_schemas_with_ui_fields(cli_service):
    """List the OpenAPI models and publish the main, multiline and seed fields over REST."""
    groups = {
        "text_to_image",
        "image_upscale",
        "image_to_vector",
        "text_to_mesh",
        "image_to_mesh",
        "recipes",
    }
    fixture = Path(__file__).with_name("fixtures") / "runway-openapi-models.json"
    expected = {
        model
        for model in json.loads(fixture.read_text())["models"]
        if model.split("/", 1)[0] in groups
    }
    client = cli_service().client
    response = client.get("/api/providers/runway/models")
    assert response.status_code == 200
    registered = {model for model in response.json()["models"] if model.split("/", 1)[0] in groups}
    assert registered == expected

    for model in sorted(expected - {"text_to_image/gen4_image"}):
        response = client.get("/api/providers/runway/schema", params={"model": model})
        assert response.status_code == 200, model
        schema = response.json()
        for branch in schema.get("oneOf", [schema]):
            properties = branch["properties"]
            assert branch["required"] or any(
                field.get("ui", {}).get("important") is True for field in properties.values()
            ), model
            for name in properties.keys() & {
                "prompt",
                "promptText",
                "negativePromptText",
                "productInfo",
                "userConcept",
            }:
                assert properties[name]["ui"]["field"] == "textarea", (model, name)
            seed = next((name for name in ("seed", "modelSeed") if name in properties), None)
            assert {
                name for name, field in properties.items() if field.get("ui", {}).get("seed")
            } == ({seed} if seed else set()), model


@pytest.mark.req("SP-GEVANNI-51")
@pytest.mark.parametrize(
    ("model", "parameters", "suffix"),
    [
        ("text_to_mesh/tripo3d_h3_1", {"promptText": "A paper boat", "modelSeed": 41}, ".glb"),
        ("image_to_vector/ideogram_vector", {"imageUri": "https://cdn.test/raster.png"}, ".svg"),
    ],
)
def test_runway_rest_and_gev_save_mesh_and_vector_with_the_provider_suffix(
    cli_service, tmp_path, monkeypatch, model, parameters, suffix
):
    """Download a mesh or vector through REST and write it with the same extension through gev."""
    monkeypatch.setenv("RUNWAYML_API_SECRET", "synthetic-runway-key")
    monkeypatch.setenv("RUNWAYML_BASE_URL", "https://runway.test")
    endpoint, model_name = model.rsplit("/", 1)
    remote_file = f"/output{suffix}"

    def respond(request):
        if request.url.path == f"/v1/{endpoint}":
            assert request.method == "POST"
            assert json.loads(request.content) == parameters | {"model": model_name}
            return httpx.Response(200, json={"id": "task"})
        if request.url.path == "/v1/tasks/task":
            return httpx.Response(
                200,
                json={"status": "SUCCEEDED", "output": [f"https://cdn.test{remote_file}"]},
            )
        assert request.url.path == remote_file
        return httpx.Response(
            200, content=b"artifact", headers={"Content-Type": "application/octet-stream"}
        )

    service = cli_service(root=tmp_path / "server", transport=httpx.MockTransport(respond))
    job = tmp_path / "job.json"
    job.write_text(json.dumps({"app_id": model, "parameters": parameters}))
    output = tmp_path / "output"
    gev = Path(sys.executable).with_name("gev")
    result = subprocess.run(
        [str(gev), "runway", "run", "-c", str(job), "--server", service.url, "--out", str(output)],
        check=False,
        capture_output=True,
        text=True,
        timeout=35,
    )
    assert result.returncode == 0, result.stderr + result.stdout
    (artifact,) = output.rglob(f"*{suffix}")
    assert artifact.read_bytes() == b"artifact"
    downloaded = service.client.get(f"/api/jobs/{artifact.parent.name}/tasks/1/artifacts/1")
    assert downloaded.status_code == 200, downloaded.text
    assert f'{suffix}"' in downloaded.headers["Content-Disposition"]
    assert downloaded.content == b"artifact"


@pytest.mark.req("SP-GEVANNI-215")
@pytest.mark.req("SP-GEVANNI-217")
@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("mode", "mode_fields"),
    [
        ("auto", {"prompt": "Follow a paper boat."}),
        ("custom", {"shots": [{"prompt": "A wide shot", "duration": s} for s in (3, 3, 4)]}),
    ],
)
@pytest.mark.parametrize("suffix", ["png", "mp3"])
def test_runway_multi_shot_first_frame_uses_its_json_location(
    cli_service, tmp_path, monkeypatch, mode, mode_fields, suffix
):
    """Upload PNG first frames in both modes and reject audio before contacting Runway."""
    monkeypatch.setenv("RUNWAYML_API_SECRET", "synthetic-runway-key")
    monkeypatch.setenv("RUNWAYML_BASE_URL", "https://runway.test")
    frame = tmp_path / f"frame.{suffix}"
    image = b"synthetic-image" * 40
    frame.write_bytes(image)
    uploaded = "runway://uploaded-frame"
    parameters = {
        "version": "2026-06",
        "mode": mode,
        "firstFrame": {"uri": frame.name},
        **mode_fields,
    }
    calls = []

    def respond(request):
        path = request.url.path
        calls.append((request.method, path))
        if path == "/v1/uploads":
            assert json.loads(request.content) == {"type": "ephemeral", "filename": frame.name}
            return httpx.Response(
                200,
                json={
                    "uploadUrl": "https://form.test/upload",
                    "fields": {"key": "frame-key"},
                    "runwayUri": uploaded,
                },
            )
        if path == "/upload":
            assert b"frame-key" in request.content and image in request.content
            return httpx.Response(204)
        if path == "/v1/recipes/multi_shot_video":
            assert json.loads(request.content) == parameters | {"firstFrame": {"uri": uploaded}}
            return httpx.Response(200, json={"id": "recipe-task"})
        if path == "/v1/tasks/recipe-task":
            return httpx.Response(
                200, json={"status": "SUCCEEDED", "output": ["https://cdn.test/recipe.mp4"]}
            )
        assert path == "/recipe.mp4"
        return httpx.Response(200, content=b"video")

    service = cli_service(root=tmp_path / "server", transport=httpx.MockTransport(respond))
    job = tmp_path / "job.json"
    job.write_text(json.dumps({"app_id": "recipes/multi_shot_video", "parameters": parameters}))
    output = tmp_path / "output"
    gev = Path(sys.executable).with_name("gev")
    result = subprocess.run(
        [str(gev), "runway", "run", "-c", str(job), "--server", service.url, "--out", str(output)],
        check=False,
        capture_output=True,
        text=True,
        timeout=35,
    )

    if suffix == "png":
        assert result.returncode == 0, result.stderr + result.stdout
        assert [path for method, path in calls if method == "POST"] == [
            "/v1/uploads",
            "/upload",
            "/v1/recipes/multi_shot_video",
        ]
        (artifact,) = output.rglob("*.mp4")
        assert artifact.read_bytes() == b"video"
        recorded = service.client.get(f"/api/jobs/{artifact.parent.name}").json()
        (task,) = recorded["tasks"]
        assert {
            key: value for key, value in task["parameters"].items() if key in {"prompt", "shots"}
        } == mode_fields
    else:
        assert result.returncode != 0
        assert "firstFrame.uri" in result.stderr
        assert "audio/mpeg" in result.stderr and "image" in result.stderr
        assert calls == []
