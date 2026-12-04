import json

import pytest
from pydantic import ValidationError


@pytest.mark.req("SP-GEVANNI-4")
@pytest.mark.req("SP-GEVANNI-38")
@pytest.mark.parametrize("suffix", [".yaml", ".yml"])
@pytest.mark.parametrize("content", [b"{}", b"\xff"])
def test_legacy_job_extensions_request_json_before_reading(tmp_path, suffix, content):
    """Legacy job files request JSON even when their contents cannot be decoded."""
    from gevanni.core import JobValidationError
    from gevanni.server import Job

    path = tmp_path / f"job{suffix}"
    path.write_bytes(content)
    with pytest.raises(JobValidationError) as caught:
        Job.from_json(path)
    assert any("Use a JSON job file" in issue.message for issue in caught.value.issues)
    from typer.testing import CliRunner

    from gevanni.cli import create_app

    outcome = CliRunner().invoke(create_app(), ["gemini", "validate", "-c", str(path)])
    assert outcome.exit_code == 1
    assert "Use a JSON job file" in outcome.stderr


@pytest.mark.req("SP-GEVANNI-4")
@pytest.mark.req("SP-GEVANNI-25")
@pytest.mark.parametrize(
    "content",
    [
        "app_id: sample\nparameters: {}\noutput_dir: out\nslug: sample\n",
        '{"app_id": "sample", "parameters": {}, "output_dir": "out", "slug": "sample",}',
        *[
            '{"app_id": "sample", "parameters": {"number": '
            + literal
            + '}, "output_dir": "out", "slug": "sample"}'
            for literal in ("NaN", "Infinity", "-Infinity")
        ],
    ],
)
def test_non_json_syntax_is_rejected_before_processing(tmp_path, content):
    """A job with invalid JSON syntax cannot silently send different parameter values."""
    from gevanni.core import JobValidationError
    from gevanni.server import Job

    path = tmp_path / "job.json"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(JobValidationError):
        Job.from_json(path)
    assert not (tmp_path / "out").exists()


@pytest.mark.req("SP-GEVANNI-25")
@pytest.mark.parametrize(
    "payload",
    [
        "[]",
        '{\n  "app_id": "sample",\n  "parameters": {},\n  "slug": "s"\n}\n',
        '{\n  "app_id": "sample",\n  "parameters": {},\n  "output_dir": "out"\n}\n',
        json.dumps({"app_id": "sample", "parameters": []}),
        json.dumps({"app_id": "sample", "parameters": {}, "request_id": "old"}),
    ],
)
def test_invalid_common_job_is_rejected_before_processing(tmp_path, payload):
    """Invalid common fields cannot be processed as a generation job."""
    from gevanni.server import Job

    path = tmp_path / "job.json"
    path.write_text(payload, encoding="utf-8")
    with pytest.raises((ValueError, ValidationError)):
        Job.from_json(path)
    assert not (tmp_path / "out").exists()
