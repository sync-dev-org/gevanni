import json

import pytest

_INVALID_JOBS = {
    "empty_schema": "{}\n",
    "unknown_model": json.dumps({"app_id": "unknown", "parameters": {}}),
    "invalid_json": '{"broken": [\n',
    "invalid_parameters": json.dumps({"app_id": "gemini-nano-banana-2.1", "parameters": {}}),
}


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
