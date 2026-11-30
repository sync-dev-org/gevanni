import json

import google.auth
import httpx
import pytest
from typer.testing import CliRunner

_INVALID_JOBS = {
    "empty_schema": "{}\n",
    "unknown_model": (
        json.dumps({"app_id": "unknown", "parameters": {}, "output_dir": "output", "slug": "image"})
    ),
    "invalid_json": '{"broken": [\n',
    "invalid_parameters": (
        json.dumps(
            {
                "app_id": "gemini-nano-banana-2.1",
                "parameters": {},
                "output_dir": "output",
                "slug": "image",
            }
        )
    ),
}


@pytest.fixture
def offline_cli(monkeypatch):
    """Keep diagnostic checks independent of authentication and network access."""
    from gevanni.cli import create_app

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
    return create_app(transport=httpx.MockTransport(forbidden)), calls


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
        (
            "output",
            {"output_dir": "out", "slug": "../escape"},
            [(("slug",), "Value error, slug must be a single filename component")],
        ),
        (
            "output",
            {"output_dir": "out", "slug": "../escape", "version": 0},
            [
                (("slug",), "Value error, slug must be a single filename component"),
                (("version",), "Input should be greater than or equal to 1"),
            ],
        ),
        (
            "output",
            {},
            [(("output_dir",), "Field required"), (("slug",), "Field required")],
        ),
        (
            "stored_job",
            {},
            [
                (("app_id",), "Field required"),
                (("output_dir",), "Field required"),
                (("slug",), "Field required"),
                (("parameters",), "Field required"),
            ],
        ),
        (
            "stored_job",
            {"app_id": "", "output_dir": "out", "slug": "../escape", "parameters": []},
            [
                (("app_id",), "String should have at least 1 character"),
                (("slug",), "Value error, slug must be a single filename component"),
                (("parameters",), "Input should be a valid dictionary"),
            ],
        ),
        (
            "output_job",
            {},
            [
                (("app_id",), "Field required"),
                (("output_dir",), "Field required"),
                (("slug",), "Field required"),
            ],
        ),
    ],
)
def test_schema_failures_preserve_each_field_reason_and_order(
    tmp_path, schema_name, payload, expected, route
):
    """Each input route preserves known field names, failure reasons and their schema order."""
    from gevanni import Job, JobValidationError, Output
    from gevanni.jobs import OutputJob, StoredJob

    schema = {"job": Job, "output": Output, "stored_job": StoredJob, "output_job": OutputJob}[
        schema_name
    ]
    with pytest.raises(JobValidationError) as caught:
        if route == "constructor":
            schema(**payload)
        elif route == "mapping":
            schema.from_mapping(payload, base_dir=tmp_path)
        else:
            path = tmp_path / "job.json"
            with path.open("w") as file:
                json.dump(payload, file, indent=2)
            schema.from_json(path)
    assert [(issue.location, issue.message) for issue in caught.value.issues] == expected


@pytest.mark.req("SP-GEVANNI-23")
@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.parametrize("provider", ["gemini", "vertex-ai"])
@pytest.mark.parametrize("operation", ["validate", "run", "fetch"])
def test_cli_lists_missing_schema_fields_in_the_original_order(
    tmp_path, monkeypatch, offline_cli, provider, operation
):
    """CLI diagnostics retain each missing field and its original order after configuration."""
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-key")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "synthetic-project")
    app, calls = offline_cli
    path = tmp_path / "job.json"
    path.write_text("{}\n")
    args = [provider, operation, "-c", str(path)]
    if operation == "fetch":
        args += ["--request-id", "known-id"]
    result = CliRunner().invoke(app, args)
    expected = "app_id: Field required\noutput_dir: Field required\nslug: Field required\n"
    if operation != "fetch":
        expected += "parameters: Field required\n"
    assert (result.exit_code, result.stdout, result.stderr) == (1, "", expected)
    assert calls == []


@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.req("SP-GEVANNI-23")
@pytest.mark.parametrize(
    "provider,expected",
    [
        ("gemini", "GEMINI_API_KEY is required\n"),
        ("vertex-ai", "GOOGLE_CLOUD_PROJECT is required\n"),
    ],
)
@pytest.mark.parametrize(
    "operation,job_failure",
    [
        ("run", "empty_schema"),
        ("run", "unknown_model"),
        ("run", "invalid_json"),
        ("run", "invalid_parameters"),
        ("fetch", "empty_schema"),
        ("fetch", "unknown_model"),
        ("fetch", "invalid_json"),
    ],
)
def test_cli_reports_missing_configuration_before_invalid_job(
    tmp_path, offline_cli, provider, expected, operation, job_failure
):
    """CLI run and fetch report missing provider configuration before reading an invalid job."""
    app, calls = offline_cli
    path = tmp_path / "job.json"
    path.write_text(_INVALID_JOBS[job_failure])
    args = [provider, operation, "-c", str(path)]
    if operation == "fetch":
        args += ["--request-id", "known-id"]
    result = CliRunner().invoke(app, args)
    assert (result.exit_code, result.stdout, result.stderr) == (1, "", expected)
    assert calls == []


@pytest.mark.req("SP-GEVANNI-23")
@pytest.mark.parametrize("provider", ["gemini", "vertex-ai"])
@pytest.mark.parametrize("operation", ["fetch", "cancel"])
def test_cli_reports_empty_interaction_id_before_configuration_or_job(
    tmp_path, offline_cli, provider, operation
):
    """An empty interaction ID is rejected before missing configuration or invalid job input."""
    app, calls = offline_cli
    args = [provider, operation, "--request-id", ""]
    if operation == "fetch":
        path = tmp_path / "job.json"
        path.write_text(_INVALID_JOBS["invalid_json"])
        args += ["-c", str(path)]
    result = CliRunner().invoke(app, args)
    assert (result.exit_code, result.stdout, result.stderr) == (
        1,
        "",
        "The interaction ID must not be empty\n",
    )
    assert calls == []
