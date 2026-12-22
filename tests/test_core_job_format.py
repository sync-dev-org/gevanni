import json

import pytest

from gevanni.core import Job, JobValidationError


@pytest.mark.req("SP-GEVANNI-224")
@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig"])
def test_core_reads_utf8_jobs_with_an_optional_bom(tmp_path, encoding):
    """The same provider job validates and preserves its values with or without a leading BOM."""
    payload = {"app_id": "example-model", "parameters": {"prompt": "Café\ufeffimage"}}
    path = tmp_path / "job.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding=encoding)

    job = Job.from_json(path)

    assert job.model_dump() == payload
    assert job.base_dir == tmp_path


@pytest.mark.req("SP-GEVANNI-224")
@pytest.mark.parametrize(
    "prefix",
    ["\ufeff\ufeff{", "{\ufeff"],
    ids=["two-leading-boms", "bom-between-json-tokens"],
)
def test_core_rejects_bom_outside_the_start_of_job_file(tmp_path, prefix):
    """An extra BOM outside a JSON string produces the usual job validation error."""
    path = tmp_path / "job.json"
    path.write_text(prefix + '"app_id": "example-model", "parameters": {}}', encoding="utf-8")

    with pytest.raises(JobValidationError):
        Job.from_json(path)
