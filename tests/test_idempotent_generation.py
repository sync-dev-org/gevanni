import asyncio
import base64

import httpx
import pytest
from provider_example import ExampleConfig, ExampleModel
from task_support import artifact_bytes
from test_provider_declarations import ExampleProvider

from gevanni.core import AcceptedInteractionError, APIError, Job, Session


@pytest.mark.req("SP-GEVANNI-53")
@pytest.mark.parametrize("idempotent", [False, True])
@pytest.mark.parametrize("created_state", ["ready", "blocked", "waiting"])
def test_declared_idempotency_refreshes_accepted_creation_state_before_returning(
    monkeypatch, idempotent, created_state
):
    """Idempotent creation responses are confirmed once; waiting jobs use the usual poll."""
    requests = []

    class SampleProvider(ExampleProvider):
        idempotency_header = "Idempotency-Key" if idempotent else None

        async def create(self, job, parameters):
            response = await self.client.request("POST", "create", json={}, create=True)
            return self.interpret(response.json())

    def respond(request):
        requests.append(request)
        if request.method == "POST":
            return httpx.Response(
                200,
                json={
                    "id": "accepted",
                    "state": created_state,
                    "images": [{"data": base64.b64encode(b"stale").decode()}],
                },
            )
        return httpx.Response(
            200,
            json={
                "id": "accepted",
                "state": "ready",
                "images": [{"data": base64.b64encode(b"current").decode()}],
            },
        )

    async def sleep(delay):
        pass

    monkeypatch.setattr(asyncio, "sleep", sleep)

    async def exercise():
        async with Session(
            SampleProvider,
            config=ExampleConfig(api_key="test-key"),
            transport=httpx.MockTransport(respond),
        ) as session:
            result = await session.run(
                Job(app_id=ExampleModel.app_id, parameters={"prompt": "draw"})
            )
            if idempotent or created_state == "waiting":
                assert result.status == "completed"
                assert await artifact_bytes(result.artifacts[0]) == b"current"
            elif created_state == "ready":
                assert await artifact_bytes(result.artifacts[0]) == b"stale"
            else:
                assert result.status == "rejected"

    asyncio.run(exercise())
    assert [r.method for r in requests] == (
        ["POST", "GET"] if idempotent or created_state == "waiting" else ["POST"]
    )


@pytest.mark.req("SP-GEVANNI-53")
def test_only_the_failed_creation_request_is_repeated_inside_a_multirequest_submission(monkeypatch):
    """Retrying a generation request preserves its key and never repeats the earlier upload."""
    requests, creates, delays = [], [], []

    class SampleProvider(ExampleProvider):
        idempotency_header = "Idempotency-Key"

        async def create(self, job, parameters):
            creates.append(job)
            await self.client.request("POST", "upload", content=b"image")
            response = await self.client.request(
                "POST", "create", json={"input": "uploaded"}, create=True
            )
            return self.interpret(response.json())

    def respond(request):
        requests.append(request)
        if request.url.path == "/upload":
            assert "Idempotency-Key" not in request.headers
            return httpx.Response(200)
        if request.url.path == "/create":
            if len([r for r in requests if r.url.path == "/create"]) == 1:
                return httpx.Response(503)
            return httpx.Response(200, json={"id": "accepted", "state": "ready"})
        return httpx.Response(
            200,
            json={
                "id": "accepted",
                "state": "ready",
                "images": [{"data": base64.b64encode(b"current").decode()}],
            },
        )

    async def sleep(delay):
        delays.append(delay)

    monkeypatch.setattr(asyncio, "sleep", sleep)

    async def exercise():
        async with Session(
            SampleProvider,
            config=ExampleConfig(api_key="test-key"),
            transport=httpx.MockTransport(respond),
        ) as session:
            result = await session.run(
                Job(app_id=ExampleModel.app_id, parameters={"prompt": "draw"})
            )
            assert await artifact_bytes(result.artifacts[0]) == b"current"

    asyncio.run(exercise())
    assert len(creates) == 1
    assert [r.url.path for r in requests] == [
        "/upload",
        "/create",
        "/create",
        "/generations/accepted",
    ]
    assert requests[1].headers["Idempotency-Key"] == requests[2].headers["Idempotency-Key"]
    assert requests[1].content == requests[2].content
    assert len(delays) == 1


@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.req("SP-GEVANNI-53")
def test_failed_creation_confirmation_retains_the_accepted_id_and_last_state():
    """A failed status refresh retains the accepted ID and last known state."""

    class SampleProvider(ExampleProvider):
        idempotency_header = "Idempotency-Key"

    def respond(request):
        if request.method == "POST":
            return httpx.Response(200, json={"id": "accepted", "state": "ready"})
        return httpx.Response(401, json={"error": {"code": "DENIED", "message": "no access"}})

    async def exercise():
        async with Session(
            SampleProvider,
            config=ExampleConfig(api_key="test-key"),
            transport=httpx.MockTransport(respond),
        ) as session:
            with pytest.raises(AcceptedInteractionError) as caught:
                await session.run(Job(app_id=ExampleModel.app_id, parameters={"prompt": "draw"}))
        assert (caught.value.request_id, caught.value.status) == ("accepted", "completed")
        assert isinstance(caught.value.cause, APIError)
        assert caught.value.cause.code == "DENIED"

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-48")
@pytest.mark.req("SP-GEVANNI-53")
def test_synchronous_results_from_an_idempotent_provider_do_not_require_a_status_request():
    """A synchronous generation without an accepted ID is returned without a refresh."""

    class SampleProvider(ExampleProvider):
        idempotency_header = "Idempotency-Key"

    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "state": "ready",
                "images": [{"data": base64.b64encode(b"synchronous").decode()}],
            },
        )

    async def exercise():
        async with Session(
            SampleProvider,
            config=ExampleConfig(api_key="test-key"),
            transport=httpx.MockTransport(respond),
        ) as session:
            result = await session.run(
                Job(app_id=ExampleModel.app_id, parameters={"prompt": "draw"})
            )
            assert await artifact_bytes(result.artifacts[0]) == b"synchronous"

    asyncio.run(exercise())
    assert len(requests) == 1
