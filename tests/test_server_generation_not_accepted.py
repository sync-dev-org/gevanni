"""Python, REST and SSE report the same knowledge of a failed generation's acceptance."""

import asyncio

import httpx
import pytest
from test_server_job_service import CONFIG, discard, fal_response, job
from test_server_job_service import http_boundary as http_boundary
from test_server_rest_u3 import sse_data

from gevanni.core import FalConfig
from gevanni.server import JobService, ResultDeliveryError, create_standard_app


@pytest.mark.req("SP-GEVANNI-66")
@pytest.mark.req("SP-GEVANNI-74")
@pytest.mark.req("SP-GEVANNI-230")
@pytest.mark.parametrize(
    ("failure", "error_type", "not_accepted"),
    [
        ("refused", "api_error", True),
        ("configuration", "configuration", True),
        ("configuration_source", "configuration", True),
        ("lost_answer", "transport_error", False),
        ("after_acceptance", "accepted_interaction", False),
        ("storage", "storage", False),
    ],
)
def test_python_rest_and_sse_agree_on_a_generation_that_was_not_accepted(
    tmp_path, http_boundary, monkeypatch, failure, error_type, not_accepted
):
    """The field is present only when the provider is known not to have accepted the job."""
    monkeypatch.delenv("FAL_KEY", raising=False)

    def respond(request):
        if failure == "refused":
            return httpx.Response(422, json={"detail": "refused"})
        if failure == "lost_answer":
            raise httpx.ReadTimeout("lost", request=request)
        if failure == "after_acceptance" and request.method == "GET":
            return httpx.Response(401, json={"detail": "denied"})
        assert "configuration" not in failure, "A job without settings contacted the provider"
        return fal_response(request)

    http_boundary(respond)

    def config(_):
        if failure == "configuration_source":
            raise OSError("The settings are unreachable")
        return FalConfig() if failure == "configuration" else CONFIG

    async def refuse_result(delivery):
        await discard(delivery)
        raise ResultDeliveryError("The destination is full.", reason="capacity_exceeded")

    async def run_in_python():
        done = asyncio.Event()
        service = JobService(
            result_sink=refuse_result if failure == "storage" else discard,
            provider_config=config,
            on_attempt=lambda event: done.set() if event.phase == "finished" else None,
        )
        accepted = await service.submit("fal", job())
        await asyncio.wait_for(done.wait(), 5)
        return service.get_job(accepted.job_id).tasks[0].failure

    async def run_over_rest():
        app = create_standard_app(
            tmp_path,
            provider_config=config,
            cache_max_bytes=1 if failure == "storage" else 1_000_000,
        )
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://service.test"
            ) as client,
        ):
            accepted = (await client.post("/api/providers/fal/jobs", json=job())).json()
            stream = await client.get(f"{accepted['status_url']}/events")
            state = (await client.get(accepted["status_url"])).json()
            return state["tasks"][0]["error"], sse_data(stream)[-1]["tasks"][0]["error"]

    in_python = asyncio.run(run_in_python()).details
    in_rest, in_sse = asyncio.run(run_over_rest())
    assert in_rest["type"] == error_type
    expected = {"generation_not_accepted": True} if not_accepted else {}
    for error in (in_python, in_rest, in_sse):
        assert {
            name: value for name, value in error.items() if name == "generation_not_accepted"
        } == expected
        assert "generation_not_accepted" not in error.get("cause", {})
