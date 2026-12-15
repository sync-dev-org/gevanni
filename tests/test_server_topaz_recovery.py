"""Recover and cancel Topaz attempts through the standard REST service."""

import asyncio
import json

import httpx
import pytest
from server_fixtures import standard_app

from gevanni.core import default_registry


@pytest.mark.req("SP-GEVANNI-47")
@pytest.mark.req("SP-GEVANNI-176")
@pytest.mark.req("SP-GEVANNI-200")
@pytest.mark.parametrize(
    ("external_id", "api_key"),
    [
        pytest.param("x", "synthetic-topaz-key", id="external-id"),
        pytest.param("external-delivery", "x", id="api-key"),
    ],
)
def test_topaz_attempt_can_be_recovered_and_cancelled_with_its_reference(
    tmp_path, monkeypatch, topaz_express_job, external_id, api_key
):
    """Recover and cancel using the original ID and model despite overlapping short values."""
    monkeypatch.setenv("TOPAZ_API_KEY", api_key)
    monkeypatch.setenv("TOPAZ_BASE_URL", "https://topaz.test")
    topaz_express_job["parameters"]["destination_external"] = {
        "bucket_name": "outputs",
        "key": "output.mp4",
        "aws_credentials": {"role_arn": "arn:example", "external_id": external_id},
    }
    request_id = "express-accepted"
    model = topaz_express_job["app_id"]
    registry = default_registry()
    topaz = next(provider for provider in registry.all() if provider.name == "topaz")
    monkeypatch.setattr(topaz.model_for(model), "poll_interval", 0)
    video_path = f"/video/{request_id}"
    status_path = f"{video_path}/status"
    requests = []

    def respond(request):
        assert request.url.host == "topaz.test"
        assert request.headers["X-API-Key"] == api_key
        operation = (request.method, request.url.path)
        requests.append(operation)
        if operation == ("POST", "/video/express"):
            payload = json.loads(request.content)
            assert payload["destination"]["external"]["awsCredentials"]["externalId"] == external_id
            return httpx.Response(200, json={"requestId": request_id, "status": "processing"})
        if operation == ("DELETE", video_path):
            return httpx.Response(204)
        assert operation == ("GET", status_path)
        return httpx.Response(200, json={"status": "complete"})

    async def exercise():
        app = standard_app(tmp_path, transport=httpx.MockTransport(respond))
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://service.test"
            ) as client,
        ):
            route = "/api/providers/topaz"
            response = await client.post(f"{route}/jobs", json=topaz_express_job)
            assert response.status_code == 202, response.text
            status_url = response.json()["status_url"]
            # Wait for the generation to finish before counting follow-up requests.
            async with asyncio.timeout(5):
                (await client.get(f"{status_url}/events")).raise_for_status()
            snapshot = (await client.get(status_url)).raise_for_status().json()
            assert snapshot["status"] == "completed", snapshot
            (task,) = snapshot["tasks"]
            (attempt,) = task["attempts"]
            (accepted,) = [event for event in attempt["events"] if event["phase"] == "accepted"]
            reference = accepted["reference"]
            assert (reference["request_id"], reference["model"]) == (request_id, model)

            requests.clear()
            response = await client.post(f"{route}/recover", json={"reference": reference})
            assert response.status_code == 200, response.text
            assert ("GET", status_path) in requests

            requests.clear()
            response = await client.post(f"{route}/cancel", json={"reference": reference})
            assert response.status_code == 200, response.text
            assert ("DELETE", video_path) in requests

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-50")
@pytest.mark.req("SP-GEVANNI-176")
@pytest.mark.req("SP-GEVANNI-200")
@pytest.mark.parametrize("operation", ["generate", "recover"])
@pytest.mark.parametrize(
    "key",
    ["abc#2.mp4", "abc?2.mp4", "abc%23.mp4", "abc 2.mp4", "/folder/abc.mp4"],
)
def test_topaz_s3_receipt_preserves_the_written_key(
    tmp_path, monkeypatch, topaz_express_job, operation, key
):
    """Generation and reference-only recovery return the exact S3 bucket and object key."""
    monkeypatch.setenv("TOPAZ_API_KEY", "synthetic-topaz-key")
    monkeypatch.setenv("TOPAZ_BASE_URL", "https://topaz.test")
    topaz_express_job["parameters"]["destination_external"] = {
        "bucket_name": "demo",
        "key": key,
        "aws_credentials": {"role_arn": "arn:example", "external_id": "fixture-id"},
    }
    model = topaz_express_job["app_id"]
    topaz = next(provider for provider in default_registry().all() if provider.name == "topaz")
    monkeypatch.setattr(topaz.model_for(model), "poll_interval", 0)
    destination = f"s3://demo/{key}"
    calls = []

    def respond(request):
        assert request.url.host == "topaz.test"
        calls.append((request.method, request.url.path))
        if request.method == "POST":
            external = json.loads(request.content)["destination"]["external"]
            assert (external["bucketName"], external["key"]) == ("demo", key)
            return httpx.Response(200, json={"requestId": "accepted", "status": "processing"})
        return httpx.Response(200, json={"status": "complete"})

    async def exercise():
        app = standard_app(tmp_path, transport=httpx.MockTransport(respond))
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://service.test"
            ) as client,
        ):
            route = "/api/providers/topaz"
            if operation == "recover":
                reference = {
                    "request_id": "accepted",
                    "model": model,
                    "external_destination": destination,
                }
                response = await client.post(f"{route}/recover", json={"reference": reference})
                assert calls == [("GET", "/video/accepted/status")]
                return response.raise_for_status().json()["result"]

            response = await client.post(f"{route}/jobs", json=topaz_express_job)
            status_url = response.raise_for_status().json()["status_url"]
            async with asyncio.timeout(5):
                (await client.get(f"{status_url}/events")).raise_for_status()
            snapshot = (await client.get(status_url)).raise_for_status().json()
            (task,) = snapshot["tasks"]
            return task["provider_result"]

    result = asyncio.run(exercise())
    assert result["status"] == "completed"
    receipt = result["receipt"]
    assert receipt["metadata"]["bucket_name"] == "demo"
    assert receipt["metadata"]["key"] == key
    assert receipt["destination"] == destination


@pytest.mark.req("SP-GEVANNI-42")
def test_topaz_job_validation_distinguishes_s3_keys(tmp_path, topaz_express_job):
    """Topaz rejects repeated S3 destinations while accepting distinct object keys."""
    destination = {
        "bucket_name": "outputs",
        "aws_credentials": {"role_arn": "arn:example", "external_id": "fixture-id"},
    }
    axis = {
        "field": "destination_external",
        "values": [{**destination, "key": key} for key in ("abc#2.mp4", "abc?2.mp4")],
    }
    topaz_express_job["parameters"]["destination_external"] = axis["values"][0]
    topaz_express_job["matrix_axes"] = {"mode": "cartesian", "axes": [axis]}

    def reject_provider_request(request):
        pytest.fail(f"Job validation contacted the provider: {request.url}")

    async def exercise():
        app = standard_app(tmp_path, transport=httpx.MockTransport(reject_provider_request))
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://service.test"
            ) as client,
        ):
            route = "/api/providers/topaz/jobs/validate"
            response = await client.post(route, json=topaz_express_job)
            assert response.status_code == 200, response.text

            axis["values"][1] = axis["values"][0]
            response = await client.post(route, json=topaz_express_job)
            assert response.status_code == 422, response.text
            assert "Multiple tasks target the same external destination" in response.text

    asyncio.run(exercise())
