"""Validate and expand whole jobs through the public server library."""

import pytest
from task_support import reject_delivery

from gevanni.core import JobValidationError
from gevanni.server import JobService

MODEL = "alibaba/qwen-image-3/text-to-image"


@pytest.mark.req("SP-GEVANNI-42")
@pytest.mark.req("SP-GEVANNI-43")
@pytest.mark.req("SP-GEVANNI-44")
def test_grouped_axis_and_single_axis_form_the_cartesian_product():
    """Grouped replacements, nulls and a fixed seed survive expansion in task order."""
    tasks = JobService(result_sink=reject_delivery).validate_job(
        "fal",
        {
            "app_id": MODEL,
            "parameters": {
                "prompt": "original",
                "negative_prompt": "",
                "num_images": 1,
                "seed": 57,
            },
            "iterations": 5,
            "matrix_axes": {
                "mode": "cartesian",
                "axes": [
                    {
                        "fields": ["prompt", "negative_prompt"],
                        "value_set": [["bird", "clouds"], [None, "rain"]],
                    },
                    {"field": "num_images", "values": [1, 2, 3]},
                ],
            },
        },
    )
    assert [task.number for task in tasks] == list(range(1, 7))
    assert [task.parameters["prompt"] for task in tasks] == ["bird"] * 3 + ["original"] * 3
    assert [task.parameters["negative_prompt"] for task in tasks] == ["clouds"] * 3 + ["rain"] * 3
    assert [task.parameters["num_images"] for task in tasks] == [1, 2, 3] * 2
    assert [task.seed for task in tasks] == [57] * 6
    assert tasks[-1].label == {"prompt": None, "negative_prompt": "rain", "num_images": 3}


@pytest.mark.req("SP-GEVANNI-44")
@pytest.mark.parametrize(
    "axis",
    [
        pytest.param({"field": "image_size", "values": ["1K", "2K"]}, id="field"),
        pytest.param(
            {"fields": ["prompt", "image_size"], "value_set": [["A", "1K"], ["B", "2K"]]},
            id="fields",
        ),
    ],
)
def test_matrix_supplies_missing_parameter_values_to_tasks(axis):
    """Both axis forms supply values for fields omitted from the job parameters."""
    tasks = JobService(result_sink=reject_delivery).validate_job(
        "gemini",
        {
            "app_id": "gemini-3.1-flash-image",
            "parameters": {"prompt": "base"},
            "matrix_axes": {"mode": "cartesian", "axes": [axis]},
        },
    )
    assert [task.parameters["image_size"] for task in tasks] == ["1K", "2K"]


@pytest.mark.req("SP-GEVANNI-197")
@pytest.mark.parametrize("metadata", [None, [], "value", {"score": [float("nan")]}])
def test_job_rejects_metadata_that_cannot_be_forwarded_as_a_json_object(metadata):
    """Only a JSON object can be passed to the result destination as client metadata."""
    with pytest.raises(JobValidationError) as error:
        JobService(result_sink=reject_delivery).validate_job(
            "fal", {"app_id": MODEL, "parameters": {"prompt": "bird"}, "client_metadata": metadata}
        )
    assert error.value.issues[0].location[0] == "client_metadata"
