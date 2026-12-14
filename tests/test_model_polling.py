import asyncio
from typing import ClassVar

import httpx
import pytest
from provider_example import ExampleConfig, ExampleModel
from test_provider_declarations import ExampleProvider

from gevanni.core import AcceptedInteractionError, InteractionReference, Session
from gevanni.server import Job


class SlowModel(ExampleModel):
    app_id = "slow-model"
    poll_interval: ClassVar[float] = 15.0
    poll_timeout: ClassVar[float] = 0.01


class PollProvider(ExampleProvider):
    models = {SlowModel.app_id: SlowModel, ExampleModel.app_id: ExampleModel}


@pytest.mark.req("SP-GEVANNI-26")
@pytest.mark.parametrize(
    "model,explicit,expected",
    [("slow-model", None, 15), ("slow-model", 0, 0), ("example-image", None, 2)],
)
def test_polling_uses_model_interval_unless_the_session_overrides_it(
    monkeypatch, model, explicit, expected
):
    """Declared model intervals, explicit overrides, and the default cadence govern real polling."""
    delays = []

    async def sleep(delay):
        delays.append(delay)

    monkeypatch.setattr(asyncio, "sleep", sleep)

    def respond(request):
        return httpx.Response(
            200,
            json={
                "id": "generation",
                "state": "waiting" if request.method == "POST" else "stopped",
            },
        )

    async def exercise():
        async with Session(
            PollProvider,
            config=ExampleConfig(api_key="test-key"),
            transport=httpx.MockTransport(respond),
            poll_interval=explicit,
        ) as session:
            result = await session.run(Job(app_id=model, parameters={"prompt": "test"}))
        assert result.status == "cancelled"

    asyncio.run(exercise())
    assert delays == [expected]


@pytest.mark.req("SP-GEVANNI-26")
@pytest.mark.parametrize("explicit,expected", [(None, "timeout"), (1, "cancelled")])
def test_model_timeout_can_be_overridden_for_one_session(explicit, expected):
    """A model deadline bounds delayed status retrieval and an explicit session deadline wins."""

    async def respond(request):
        if request.method == "GET":
            await asyncio.sleep(0.05)
        return httpx.Response(
            200,
            json={
                "id": "generation",
                "state": "waiting" if request.method == "POST" else "stopped",
            },
        )

    async def exercise():
        async with Session(
            PollProvider,
            config=ExampleConfig(api_key="test-key"),
            transport=httpx.MockTransport(respond),
            poll_interval=0,
            poll_timeout=explicit,
        ) as session:
            if expected == "timeout":
                with pytest.raises(AcceptedInteractionError) as caught:
                    await session.run(Job(app_id=SlowModel.app_id, parameters={"prompt": "test"}))
                assert "Timed out waiting for the interaction" in str(caught.value.cause)
            else:
                result = await session.run(
                    Job(app_id=SlowModel.app_id, parameters={"prompt": "test"})
                )
                assert result.status == expected

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-47")
@pytest.mark.req("SP-GEVANNI-49")
def test_external_destination_survives_polling_and_receives_recursive_redaction():
    """Output destinations survive status updates and hide credentials in public references."""

    class ExternalProvider(ExampleProvider):
        def interpret(self, payload):
            from dataclasses import replace

            interaction = super().interpret(payload)
            if payload["state"] == "waiting":
                interaction = replace(
                    interaction,
                    reference=InteractionReference(
                        "id", external_destination="s3://test-key/output"
                    ),
                )
            return interaction

    def respond(request):
        return httpx.Response(
            200, json={"id": "id", "state": "waiting" if request.method == "POST" else "stopped"}
        )

    async def exercise():
        async with Session(
            ExternalProvider,
            config=ExampleConfig(api_key="test-key"),
            transport=httpx.MockTransport(respond),
            poll_interval=0,
        ) as session:
            result = await session.run(
                Job(app_id=ExampleModel.app_id, parameters={"prompt": "test"})
            )
        assert result.reference.external_destination == "s3://[REDACTED]/output"

    asyncio.run(exercise())
