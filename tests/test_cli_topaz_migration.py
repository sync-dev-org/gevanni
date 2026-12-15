"""CLI integration tests for topaz migration."""

import json
from dataclasses import asdict

import httpx
import pytest
from server_fixtures import upload_input, use_job_providers
from task_support import reject_delivery
from test_topaz_migration import MODELS, parameters_for
from typer.testing import CliRunner

from gevanni.core import default_registry
from gevanni.server import JobService


@pytest.mark.req("SP-GEVANNI-200")
@pytest.mark.req("SP-GEVANNI-44")
@pytest.mark.req("SP-GEVANNI-66")
@pytest.mark.req("SP-GEVANNI-188")
@pytest.mark.parametrize("provider", ["topaz", "registered-video"])
@pytest.mark.parametrize("axis_kind", [None, "single", "group", "repeated_field"])
def test_topaz_job_records_omit_signed_urls_but_retain_assume_role(
    tmp_path, monkeypatch, create_cli, renamed_topaz_provider, provider, axis_kind
):
    """Validation, status, events and the CLI write back the same declared fields."""
    monkeypatch.setenv("TOPAZ_API_KEY", "synthetic-topaz-key")
    monkeypatch.setenv("TOPAZ_BASE_URL", "https://topaz.test/")
    if provider == "topaz":
        topaz = next(p for p in default_registry().all() if p.name == provider)
        providers = None
    else:
        topaz = renamed_topaz_provider
        providers = (topaz,)
        use_job_providers(monkeypatch, topaz)
    service = JobService(result_sink=reject_delivery)
    monkeypatch.setattr(topaz.model_for("topaz/proteus/express"), "poll_interval", 0)
    original = "https://input.test/video?signature=original"
    cell = "https://input.test/video?signature=cell"
    signed_destination = "https://output.test/result?signature=destination"
    role = {
        "provider": "s3",
        "bucket_name": "outputs",
        "key": "result.mp4",
        "aws_credentials": {"role_arn": "arn:example", "external_id": "a", "duration": 60},
    }
    destination = {"presigned_url": signed_destination} if axis_kind is None else role
    payload = {
        "app_id": "topaz/proteus/express",
        "parameters": {
            "source_external": {"presigned_url": original},
            "destination_external": destination,
            "source_container": "mp4",
            "output_width": 64,
            "output_height": 48,
        },
    }
    if axis_kind == "single":
        axis = {"field": "source_external", "values": [{"presigned_url": cell}]}
    elif axis_kind == "group":
        axis = {
            "fields": ["source_external", "output_width"],
            "value_set": [[{"presigned_url": cell}, 96]],
        }
    elif axis_kind == "repeated_field":
        written_sources = [{**role, "key": key} for key in ("first.mp4", "second.mp4")]
        axis = {
            "fields": ["source_external"] * 3,
            "value_set": [[*written_sources, {"presigned_url": cell}]],
        }
    if axis_kind:
        payload["matrix_axes"] = {"mode": "cartesian", "axes": [axis]}

    def respond(request):
        assert request.headers["X-API-Key"] == "synthetic-topaz-key"
        if request.method == "POST":
            assert request.url.path == "/video/express"
            body = json.loads(request.content)
            assert body["source"]["external"]["presignedUrl"] == (cell if axis_kind else original)
            expected = (
                {
                    "provider": "s3",
                    "bucketName": "outputs",
                    "key": "result.mp4",
                    "awsCredentials": {"roleArn": "arn:example", "externalId": "a", "duration": 60},
                }
                if axis_kind
                else {"provider": "s3", "presignedUrl": signed_destination}
            )
            assert body["destination"]["external"] == expected
            return httpx.Response(200, json={"requestId": "accepted", "status": "processing"})
        if request.method == "DELETE":
            assert request.url.path == "/video/accepted"
            return httpx.Response(204)
        assert request.method == "GET"
        assert request.url.path == "/video/accepted/status"
        return httpx.Response(200, json={"status": "complete"})

    app = create_cli(providers=providers, transport=httpx.MockTransport(respond))
    client = create_cli.service().client
    route = f"/api/providers/{provider}/jobs/validate"
    validated = client.post(route, json=payload)
    assert validated.status_code == 200, validated.text
    bad = {
        **payload,
        "parameters": {
            **payload["parameters"],
            "destination_external": {"presigned_url": {"signed": signed_destination}},
        },
    }
    rejected = client.post(route, json=bad)
    assert rejected.status_code == 422
    assert "presigned_url" in rejected.text and signed_destination not in rejected.text
    assert "input" not in rejected.json()["error"]["issues"][0]

    def assert_task(task):
        parameters = task["parameters"]
        assert "presigned_url" not in parameters["source_external"]
        assert "presigned_url" not in parameters["destination_external"]
        if axis_kind:
            assert parameters["destination_external"]["aws_credentials"] == role["aws_credentials"]
            assert task["label"]["source_external"] == {}

    (spec,) = service.validate_job(provider, payload)
    assert_task(asdict(spec))
    path = tmp_path / "submitted.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    reports = tmp_path / "reports"
    result = CliRunner().invoke(app, [provider, "run", "-c", str(path), "--out", str(reports)])
    assert result.exit_code == 0, result.output
    (saved,) = reports.glob("*/job.json")
    status = client.get(f"/api/jobs/{saved.parent.name}")
    assert status.status_code == 200
    state = status.json()
    assert state["provider"] == provider
    assert state["status"] == "completed"
    assert state["tasks"][0]["reference"]["request_id"] == "accepted"
    events = [
        json.loads(line.removeprefix("data: "))
        for line in client.get(f"/api/jobs/{saved.parent.name}/events").text.splitlines()
        if line.startswith("data: ")
    ]
    assert events == [state]
    cancelled = client.post(f"/api/jobs/{saved.parent.name}/cancel")
    assert cancelled.status_code == 200
    record = json.loads(saved.read_text(encoding="utf-8"))
    for written in (state, events[-1], cancelled.json(), record):
        assert written["job"]["parameters"]["source_external"] == {}
        assert written["job"]["parameters"]["destination_external"] == (role if axis_kind else {})
        assert_task(written["tasks"][0])
        if axis_kind:
            (written_axis,) = written["job"]["matrix_axes"]["axes"]
            if axis_kind == "single":
                assert written_axis["values"] == [{}]
            elif axis_kind == "group":
                assert written_axis["value_set"] == [[{}, 96]]
            else:
                assert written_axis["value_set"] == [[*written_sources, {}]]
    reference = record["tasks"][0]["reference"]
    for operation in ("recover", "cancel"):
        handled = client.post(
            f"/api/providers/{provider}/{operation}", json={"reference": reference}
        )
        assert handled.status_code == 200, handled.text
        assert handled.json()["result"]["request_id"] == "accepted"


@pytest.mark.req("SP-GEVANNI-61")
@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.parametrize("app_id", MODELS)
def test_cli_validates_migrated_models_offline(app_id, tmp_path, monkeypatch, create_cli):
    """CLI validation accepts each Topaz model and rejects an invalid range without a key."""
    monkeypatch.delenv("TOPAZ_API_KEY", raising=False)

    def unexpected_request(request):
        pytest.fail(f"Validation called the provider: {request.method} {request.url}")

    app = create_cli(transport=httpx.MockTransport(unexpected_request))
    parameters = parameters_for(app_id)
    if "source_path" in parameters:
        source = tmp_path / parameters["source_path"]
        source.write_bytes(b"video")
        parameters["source_path"] = upload_input(create_cli.service().client, source)
    path = tmp_path / "job.json"
    job_data = {"app_id": app_id, "parameters": parameters}
    path.write_text(json.dumps(job_data, indent=2), encoding="utf-8")
    result = CliRunner().invoke(app, ["topaz", "validate", "-c", str(path)])
    assert result.exit_code == 0, result.output
    assert app_id in result.output
    field = "creativity" if MODELS[app_id]["family"] == "image" else "output_width"
    parameters[field] = 0
    path.write_text(json.dumps(job_data, indent=2), encoding="utf-8")
    result = CliRunner().invoke(app, ["topaz", "validate", "-c", str(path)])
    assert result.exit_code != 0
    assert field in result.output
