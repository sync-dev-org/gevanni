import json

import google.auth
import httpx
import pytest
from typer.testing import CliRunner

_INVALID_JOBS = {
    "empty_schema": "{}\n",
    "unknown_model": json.dumps({"app_id": "unknown", "parameters": {}}),
    "invalid_json": '{"broken": [\n',
    "invalid_parameters": json.dumps({"app_id": "gemini-nano-banana-2.1", "parameters": {}}),
}


@pytest.fixture
def offline_cli(monkeypatch, create_cli):
    """Keep diagnostic checks independent of authentication and network access."""
    for name in (
        "GEMINI_API_KEY",
        "GOOGLE_GEMINI_BASE_URL",
        "GOOGLE_CLOUD_PROJECT",
        "GOOGLE_CLOUD_LOCATION",
        "GOOGLE_VERTEX_BASE_URL",
    ):
        monkeypatch.delenv(name, raising=False)
    calls = []

    def forbidden(*args, **kwargs):
        calls.append("external")
        raise AssertionError("Diagnostics must not authenticate or send requests")

    monkeypatch.setattr(google.auth, "default", forbidden)
    return (create_cli(transport=httpx.MockTransport(forbidden)), calls)


@pytest.mark.req("SP-GEVANNI-38")
@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.parametrize("route", ["constructor", "mapping", "json"])
@pytest.mark.parametrize(
    "schema_name,payload,expected",
    [
        (
            "job",
            {"app_id": "", "parameters": {}},
            [(("app_id",), "String should have at least 1 character")],
        ),
        (
            "job",
            {"app_id": "model", "parameters": []},
            [(("parameters",), "Input should be a valid dictionary")],
        ),
        (
            "job",
            {"app_id": "model", "parameters": {}, "unknown": True},
            [(("unknown",), "Extra inputs are not permitted")],
        ),
        (
            "job",
            {"app_id": "", "parameters": [], "unknown": True},
            [
                (("app_id",), "String should have at least 1 character"),
                (("parameters",), "Input should be a valid dictionary"),
                (("unknown",), "Extra inputs are not permitted"),
            ],
        ),
    ],
)
def test_schema_failures_preserve_each_field_reason_and_order(
    tmp_path, schema_name, payload, expected, route
):
    """Each input route preserves known field names, failure reasons and their schema order."""
    from gevanni.core import JobValidationError
    from gevanni.server import Job

    schema = Job
    with pytest.raises(JobValidationError) as caught:
        if route == "constructor":
            schema(**payload)
        elif route == "mapping":
            schema.from_mapping(payload, base_dir=tmp_path)
        else:
            path = tmp_path / "job.json"
            with path.open("w", encoding="utf-8") as file:
                json.dump(payload, file, indent=2)
            schema.from_json(path)
    assert [(issue.location, issue.message) for issue in caught.value.issues] == expected


@pytest.mark.req("SP-GEVANNI-23")
@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.parametrize("provider", ["gemini", "vertex-ai"])
@pytest.mark.parametrize("operation", ["validate", "run"])
def test_cli_lists_missing_schema_fields_in_the_original_order(
    tmp_path, monkeypatch, offline_cli, provider, operation
):
    """CLI diagnostics retain each missing field and its original order after configuration."""
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-key")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "synthetic-project")
    (app, calls) = offline_cli
    path = tmp_path / "job.json"
    path.write_text("{}\n", encoding="utf-8")
    args = [provider, operation, "-c", str(path)]
    result = CliRunner().invoke(app, args)
    expected = "app_id: Field required\n"
    expected += "parameters: Field required\n"
    assert result.exit_code == 1 and result.stdout == ""
    assert result.stderr.endswith(expected)
    assert calls == []


@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.req("SP-GEVANNI-23")
@pytest.mark.parametrize("provider", ["gemini", "vertex-ai"])
@pytest.mark.parametrize(
    "operation,job_failure",
    [
        ("run", "empty_schema"),
        ("run", "unknown_model"),
        ("run", "invalid_json"),
        ("run", "invalid_parameters"),
    ],
)
def test_cli_reports_invalid_job_before_service_provider_configuration(
    tmp_path, offline_cli, provider, operation, job_failure
):
    """The service validates a submitted job before resolving its provider configuration."""
    (app, calls) = offline_cli
    path = tmp_path / "job.json"
    path.write_text(_INVALID_JOBS[job_failure], encoding="utf-8")
    args = [provider, operation, "-c", str(path)]
    result = CliRunner().invoke(app, args)
    expected = {
        "empty_schema": "Field required",
        "unknown_model": "Unknown model",
        "invalid_json": "line 2",
        "invalid_parameters": "prompt",
    }[job_failure]
    assert result.exit_code == 1 and result.stdout == ""
    assert expected in result.stderr
    assert "GEMINI_API_KEY" not in result.stderr and "GOOGLE_CLOUD_PROJECT" not in result.stderr
    assert calls == []


@pytest.mark.req("SP-GEVANNI-23")
@pytest.mark.parametrize("provider", ["gemini", "vertex-ai"])
@pytest.mark.parametrize("operation", ["fetch", "cancel"])
def test_cli_reports_empty_job_id_before_configuration_or_job(
    tmp_path, offline_cli, provider, operation
):
    """An empty service job ID is rejected before contacting the service."""
    (app, calls) = offline_cli
    args = [provider, operation, "--job-id", ""]
    result = CliRunner().invoke(app, args)
    assert (result.exit_code, result.stdout, result.stderr) == (
        1,
        "",
        "The job ID must not be empty\n",
    )
    assert calls == []
