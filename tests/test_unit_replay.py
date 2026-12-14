"""Provider input constraints apply to every task of a whole job."""

import asyncio

import httpx
import pytest
from task_support import reject_delivery
from test_topaz import video_parameters

from gevanni.core import JobValidationError
from gevanni.server import JobService


@pytest.mark.req("SP-GEVANNI-42")
@pytest.mark.req("SP-GEVANNI-102")
def test_topaz_job_validation_preserves_explicit_parameter_conflicts(tmp_path):
    """Provider rules still distinguish explicitly supplied options, including nulls."""
    source = tmp_path / "input.mp4"
    source.write_bytes(b"video")
    with pytest.raises(JobValidationError) as raised:
        JobService(result_sink=reject_delivery).validate_job(
            "topaz",
            {
                "app_id": "topaz/proteus",
                "parameters": video_parameters(
                    source, video_bitrate=None, dynamic_compression_level=None
                ),
            },
            base_dir=tmp_path,
        )
    assert any(
        "video_bitrate cannot be combined with dynamic_compression_level" in issue.message
        for issue in raised.value.issues
    )


@pytest.mark.req("SP-GEVANNI-42")
@pytest.mark.req("SP-GEVANNI-50")
def test_jobs_that_repeat_an_external_output_destination_are_rejected_before_sending(
    tmp_path, monkeypatch
):
    """Two tasks cannot both write a shared external output location."""
    source = tmp_path / "input.mp4"
    source.write_bytes(b"video")

    async def forbid_http(*_):
        pytest.fail("A job with duplicate output destinations contacted a provider")

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", forbid_http)

    async def exercise():
        service = JobService(result_sink=reject_delivery)
        with pytest.raises(JobValidationError) as raised:
            await service.submit(
                "topaz",
                {
                    "app_id": "topaz/proteus",
                    "parameters": video_parameters(
                        source, destination_external={"presigned_url": "https://files.test/out.mp4"}
                    ),
                    "iterations": 2,
                },
            )
        assert any("same external destination" in issue.message for issue in raised.value.issues)

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-56")
@pytest.mark.req("SP-GEVANNI-192")
@pytest.mark.parametrize("options", [{}, {"video_bitrate": None}])
def test_topaz_result_record_preserves_omitted_and_explicit_video_options(
    tmp_path, monkeypatch, options
):
    """A saved record validates for a new job with the same explicit Topaz options."""
    from gevanni.core import InputFile, ProviderRegistry, TopazConfig, default_registry
    from gevanni.server import ResultAcknowledgement

    source = tmp_path / "video.mp4"
    source.write_bytes(b"original video")
    model = "topaz/proteus"
    topaz = next(provider for provider in default_registry().all() if provider.name == "topaz")

    class FastVideo(topaz.model_for(model)):
        poll_interval = 0

    class Topaz(topaz):
        models = {model: FastVideo}

    registry = ProviderRegistry()
    registry.register(Topaz)

    async def respond(_, request):
        assert request.url.host == "provider.test"
        path = request.url.path
        if path == "/video/":
            return httpx.Response(200, json={"requestId": "video-1"})
        if path.endswith("/accept"):
            return httpx.Response(200, json={"urls": ["https://provider.test/upload"]})
        if path == "/upload":
            assert request.content == source.read_bytes()
            return httpx.Response(200, headers={"ETag": '"part"'})
        if path.endswith("/complete-upload/"):
            return httpx.Response(204)
        if path.endswith("/status"):
            return httpx.Response(
                200,
                json={
                    "status": "complete",
                    "download": {"url": "https://provider.test/output.mp4"},
                },
            )
        assert path == "/output.mp4"
        return httpx.Response(200, content=b"generated video")

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", respond)

    async def exercise():
        finished = asyncio.Event()
        records = []

        async def save(delivery):
            for artifact in delivery.artifacts:
                assert b"".join([chunk async for chunk in artifact.chunks]) == b"generated video"
            records.append(delivery.record)
            return ResultAcknowledgement()

        service = JobService(
            registry=registry,
            result_sink=save,
            provider_config=lambda _: TopazConfig(
                api_key="fake-key", base_url="https://provider.test"
            ),
            on_attempt=lambda event: finished.set() if event.phase == "finished" else None,
        )
        original = {"app_id": model, "parameters": video_parameters(source, **options)}
        plan = service.validate_job("topaz", original)
        accepted = await service.submit("topaz", original)
        await asyncio.wait_for(finished.wait(), 6)
        assert service.get_job(accepted.job_id).status == "completed"
        (record,) = records
        assert "dynamic_compression_level" not in record["parameters"]
        assert ("video_bitrate" in record["parameters"]) == ("video_bitrate" in options)
        reconstructed = service.validate_job(
            "topaz",
            {"app_id": record["app_id"], "parameters": record["parameters"]},
            input_resolver=lambda value: InputFile(source, value["filename"], value["mime_type"]),
        )
        assert reconstructed[0].parameters["video_bitrate"] == plan[0].parameters["video_bitrate"]
        assert (
            reconstructed[0].parameters["dynamic_compression_level"]
            == (plan[0].parameters["dynamic_compression_level"])
        )

    asyncio.run(exercise())
