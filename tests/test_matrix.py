from pathlib import Path

import pytest
from provider_example import ExampleModel
from pydantic import Field, ValidationInfo, field_validator
from test_provider_declarations import ExampleProvider

from gevanni.core import JobValidationError
from gevanni.core.parameters import MediaParameters
from gevanni.server import Job


def matrix_axes(*axes):
    return {"mode": "cartesian", "axes": list(axes)}


@pytest.mark.req("SP-GEVANNI-44")
def test_matrix_job_preserves_axes_in_memory_and_when_loading_a_stored_mapping(tmp_path):
    """Both mapping forms retain single fields and synchronized groups with null values."""
    axes = matrix_axes(
        {"field": "prompt", "values": ["A", "B"]},
        {"fields": ["width", "height"], "value_set": [[1, 2], [None, 3]]},
    )
    payload = {
        "app_id": "example-image",
        "parameters": {"prompt": "base", "width": 4, "height": 5},
        "matrix_axes": axes,
    }
    for output in [{}]:
        job = Job.from_mapping({**payload, **output}, base_dir=tmp_path)
        assert job.model_dump(exclude_none=True)["matrix_axes"] == axes
        assert job.base_dir == tmp_path.resolve()


@pytest.mark.req("SP-GEVANNI-44")
@pytest.mark.parametrize(
    "axes",
    [
        {"mode": "zip", "axes": [{"field": "prompt", "values": ["A"]}]},
        matrix_axes(),
        matrix_axes({}),
        matrix_axes({"field": "prompt"}),
        matrix_axes({"values": ["A"]}),
        matrix_axes({"field": "prompt", "values": []}),
        matrix_axes({"fields": [], "value_set": [[]]}),
        matrix_axes({"fields": ["prompt"], "value_set": []}),
        matrix_axes({"fields": ["prompt", "width"], "value_set": [["A"]]}),
        matrix_axes({"field": "prompt", "value_set": [["A"]]}),
        matrix_axes({"field": "prompt", "values": ["A"], "fields": ["prompt"]}),
        matrix_axes({"field": "prompt", "values": ["A"], "unknown": True}),
    ],
)
def test_invalid_matrix_axes_are_rejected_as_matrix_input(axes):
    """Malformed axes identify the invalid matrix input."""
    with pytest.raises(JobValidationError) as caught:
        Job(app_id="example-image", parameters={"prompt": "base", "width": 4}, matrix_axes=axes)
    assert all(issue.location != ("matrix_axes",) for issue in caught.value.issues)


@pytest.mark.req("SP-GEVANNI-44")
def test_job_accepts_image_size_written_only_in_the_matrix(tmp_path):
    """A Gemini image job can specify its image size solely in a single-field axis."""
    payload = {
        "app_id": "gemini-3.1-flash-image",
        "parameters": {"prompt": "x"},
        "matrix_axes": matrix_axes({"field": "image_size", "values": ["1K"]}),
    }
    job = Job.from_mapping(payload, base_dir=tmp_path)
    assert job.model_dump(exclude_unset=True, exclude_none=True) == payload


class MatrixModel(ExampleModel):
    width: int = Field(default=5, ge=1)
    height: int = Field(default=6, ge=1)
    images: list[Path] = Field(default_factory=list)

    @field_validator("images")
    @classmethod
    def resolve_images(cls, values: list[Path], info: ValidationInfo):
        return MediaParameters.local_media(values, info)


class MatrixProvider(ExampleProvider):
    models = {MatrixModel.app_id: MatrixModel}

    async def create(self, job, parameters):
        response = await self.client.request(
            "POST", "generate", json=parameters.model_dump(mode="json")
        )
        return self.interpret(response.json())


def matrix_job(*axes, parameters=None, **options):
    return Job(
        app_id="example-image",
        parameters={"prompt": "base", "width": 5, "height": 6}
        if parameters is None
        else parameters,
        matrix_axes=matrix_axes(*axes),
        **options,
    )
