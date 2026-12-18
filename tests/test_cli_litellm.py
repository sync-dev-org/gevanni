"""CLI integration tests for litellm."""

import json

import httpx
import pytest
from server_fixtures import upload_input
from test_litellm import GEMINI_IMAGE_MODELS, KEY, PNG, respond_to_generation
from test_litellm import litellm_environment as litellm_environment
from typer.testing import CliRunner

from gevanni.core import Job, JobValidationError, Session


@pytest.mark.req("SP-GEVANNI-23")
@pytest.mark.req("SP-GEVANNI-152")
def test_litellm_cli_runs_through_the_default_registry(write_job, raw_response, create_cli):
    """The registered litellm subcommand validates and generates a saved image through the CLI."""
    requests = []
    respond = respond_to_generation(raw_response)

    def record(request):
        requests.append(request)
        return respond(request)

    path = write_job("gemini-nano-banana-2.1", {"prompt": "A robot"})
    app = create_cli(transport=httpx.MockTransport(record))
    cli = CliRunner()
    discovered = cli.invoke(app, ["providers"])
    assert discovered.exit_code == 0, discovered.output
    assert "litellm" in discovered.stdout.splitlines()
    valid = cli.invoke(app, ["litellm", "validate", "--config", str(path)])
    assert valid.exit_code == 0, valid.output
    assert requests == []
    result = cli.invoke(app, ["litellm", "run", "--config", str(path)])
    assert result.exit_code == 0, result.output
    assert [str(r.url) for r in requests] == ["https://litellm.test/v1/images/generations"]
    assert json.loads(result.stdout)["tasks"][0]["artifacts"][0]["mime_type"] == "image/png"
    assert KEY not in result.output


@pytest.mark.req("SP-GEVANNI-152")
@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("model", GEMINI_IMAGE_MODELS)
def test_nano_banana_edit_validates_reference_counts_through_python_rest_and_cli(
    tmp_path, model, write_job, create_cli
):
    """A single reference and lists of 1 or 16 pass. Out-of-range counts report only image."""
    app_id = model + "/edit"
    image = tmp_path / "ref.png"
    image.write_bytes(PNG)
    transport = httpx.MockTransport(
        lambda request: pytest.fail(f"Unexpected provider request: {request.url}")
    )
    session = Session("litellm", transport=transport)
    app = create_cli(transport=transport)
    client = create_cli.service().client
    uploaded = upload_input(client, image, "image/png")
    cli = CliRunner()

    for count in (None, 0, 1, 16, 17):
        local = {
            "prompt": "A robot",
            "image": str(image) if count is None else [str(image)] * count,
        }
        stored = {"prompt": "A robot", "image": uploaded if count is None else [uploaded] * count}
        job = Job(app_id=app_id, parameters=local)
        response = client.post(
            "/api/providers/litellm/jobs/validate", json={"app_id": app_id, "parameters": stored}
        )
        result = cli.invoke(app, ["litellm", "validate", "--config", str(write_job(app_id, local))])
        if count in (0, 17):
            with pytest.raises(JobValidationError) as caught:
                session.validate(job)
            [issue] = caught.value.issues
            assert issue.location == ("image",)
            assert response.status_code == 422, response.text
            error = response.json()["error"]
            assert error["type"] == "job_validation"
            assert error["issues"] == [{"location": ["image"], "message": issue.message}]
            assert result.exit_code == 1, result.output
            assert str(count) in issue.message
            diagnosis = result.stderr.strip().removeprefix("Service request failed (HTTP 422): ")
            assert diagnosis == f"image: {issue.message}"
        else:
            assert session.validate(job).app_id == app_id
            assert response.status_code == 200, response.text
            assert result.exit_code == 0, result.output
