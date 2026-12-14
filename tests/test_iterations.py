import base64
from typing import ClassVar

import httpx
import pytest
from provider_example import ExampleConfig, ExampleModel
from pydantic import Field
from test_provider_declarations import ExampleProvider

from gevanni.core import JobValidationError, Session
from gevanni.server import Job


def image_payload(number):
    return {
        "id": f"image-{number}",
        "state": "ready",
        "images": [{"data": base64.b64encode(f"image {number}".encode()).decode()}],
    }


def example_session(respond, provider=ExampleProvider, **options):
    return Session(
        provider,
        config=ExampleConfig(api_key="synthetic-key", base_url="https://example.test"),
        transport=httpx.MockTransport(respond),
        poll_interval=0,
        **options,
    )


@pytest.mark.req("SP-GEVANNI-42")
def test_job_execution_defaults_and_stored_mapping_preserve_limits(tmp_path):
    """Jobs default to one generation and eight slots and retain explicit mapping limits."""
    assert (
        Job(app_id="example-image", parameters={}).iterations,
        Job(app_id="example-image", parameters={}).max_concurrency,
    ) == (1, 8)
    job = Job.from_mapping(
        {
            "app_id": "example-image",
            "parameters": {"prompt": "image"},
            "iterations": 3,
            "max_concurrency": 2,
        },
        base_dir=tmp_path,
    )
    assert (job.iterations, job.max_concurrency, job.base_dir) == (3, 2, tmp_path.resolve())


@pytest.mark.req("SP-GEVANNI-42")
@pytest.mark.parametrize("field", ["iterations", "max_concurrency"])
@pytest.mark.parametrize("value", [0, -1, True, "2", 1.5])
def test_job_rejects_non_positive_or_non_integer_execution_limits(field, value):
    """Generation counts and concurrency limits must be positive integers before submission."""
    with pytest.raises(JobValidationError) as caught:
        Job(app_id="example-image", parameters={}, **{field: value})
    assert any(issue.location == (field,) for issue in caught.value.issues)


class SeedModel(ExampleModel):
    seed_field: ClassVar[str | None] = "noise_seed"
    noise_seed: int | None = Field(default=None, ge=0, le=2**31 - 1)


class SeedProvider(ExampleProvider):
    models = {SeedModel.app_id: SeedModel}
