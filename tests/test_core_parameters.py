"""A caller may pass settled parameters only for the selected provider model."""

import asyncio
import base64

import httpx
import pytest
from provider_example import ExampleConfig
from test_provider_declarations import ExampleProvider

from gevanni.core import Job, JobValidationError, Model, Session


@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.req("SP-GEVANNI-102")
def test_settled_parameters_of_a_different_model_are_rejected_before_sending():
    """Passing parameters of another model fails validation without sending a generation."""
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "id": "one",
                "state": "ready",
                "images": [{"data": base64.b64encode(b"image").decode()}],
            },
        )

    async def exercise():
        async with Session(
            ExampleProvider,
            config=ExampleConfig(api_key="synthetic-key"),
            transport=httpx.MockTransport(respond),
        ) as session:
            with pytest.raises(JobValidationError):
                await session.run(
                    Job(app_id="example-image", parameters={"prompt": "image"}),
                    parameters=Model(),
                )
        assert requests == []

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-35")
@pytest.mark.req("SP-GEVANNI-39")
def test_unknown_model_is_a_validation_failure_before_credentials_or_sending():
    """An unknown model is rejected as job validation before credentials or HTTP are needed."""

    async def exercise():
        async with Session(ExampleProvider) as session:
            with pytest.raises(JobValidationError):
                await session.run(Job(app_id="unknown-model", parameters={"prompt": "image"}))

    asyncio.run(exercise())
