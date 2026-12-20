"""Runway cancellation through the public core session."""

import asyncio

import httpx
import pytest

from gevanni.core import AcceptedInteractionError, APIError, RunwayConfig, Session

CONFIG = RunwayConfig(api_key="synthetic-key", base_url="http://runway.test")


@pytest.mark.req("SP-GEVANNI-218")
@pytest.mark.parametrize(
    ("before", "after", "expected", "methods"),
    [
        ("PENDING", "CANCELLED", "cancelled", ["GET", "DELETE", "GET"]),
        ("THROTTLED", "CANCELLED", "cancelled", ["GET", "DELETE", "GET"]),
        ("RUNNING", "CANCELLED", "cancelled", ["GET", "DELETE", "GET"]),
        ("RUNNING", "RUNNING", "in_progress", ["GET", "DELETE", "GET"]),
        ("RUNNING", "SUCCEEDED", "completed", ["GET", "DELETE", "GET"]),
        ("SUCCEEDED", None, "completed", ["GET"]),
        ("FAILED", None, "failed", ["GET"]),
        ("CANCELLED", None, "cancelled", ["GET"]),
    ],
)
def test_runway_cancels_only_active_tasks(before, after, expected, methods):
    """Send DELETE only for active tasks and return the provider-observed state."""
    calls = []

    def respond(request):
        assert request.url.path == "/v1/tasks/task"
        assert request.headers["X-Runway-Version"] == "2024-11-06"
        calls.append(request.method)
        if request.method == "DELETE":
            return httpx.Response(204)
        return httpx.Response(
            200,
            json={
                "status": before if len(calls) == 1 else after,
                "output": ["https://cdn.test/opaque"],
            },
        )

    async def run():
        async with Session(
            "runway", config=CONFIG, transport=httpx.MockTransport(respond)
        ) as session:
            return await session.cancel("task")

    result = asyncio.run(run())
    assert result.status == expected
    assert result.provider_status == (after or before)
    assert calls == methods


@pytest.mark.req("SP-GEVANNI-218")
@pytest.mark.parametrize("failure", ["delete", "confirmation"])
def test_runway_cancel_failure_reports_whether_delete_was_acknowledged(failure):
    """Keep failed DELETE and failed confirmation distinct, without replaying DELETE."""
    calls = []

    def respond(request):
        calls.append(request.method)
        if len(calls) == 1:
            return httpx.Response(200, json={"status": "RUNNING"})
        if request.method == "DELETE":
            return httpx.Response(503 if failure == "delete" else 204)
        return httpx.Response(404, json={"error": "Task not found"})

    async def run():
        async with Session(
            "runway", config=CONFIG, transport=httpx.MockTransport(respond)
        ) as session:
            if failure == "delete":
                with pytest.raises(APIError) as caught:
                    await session.cancel("task")
                assert caught.value.status_code == 503
            else:
                with pytest.raises(AcceptedInteractionError) as caught:
                    await session.cancel("task")
                error = caught.value
                assert error.status == "in_progress"
                assert error.reference.request_id == "task"
                assert error.result.provider_status == "RUNNING"
                assert error.result.metadata["cancellation_requested"] is True
                assert "accepted the cancellation request" in str(error)
                assert "could not be confirmed" in str(error)
                assert error.cause.status_code == 404
                assert error.cause.message == "Task not found"

    asyncio.run(run())
    assert calls == (["GET", "DELETE"] if failure == "delete" else ["GET", "DELETE", "GET"])
