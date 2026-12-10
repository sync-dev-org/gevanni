"""Execute serialized tasks through the same validated preparation as service retries."""

import asyncio
import io
import json

import httpx
import pytest
from digestore import Store
from test_topaz import video_parameters

from gevanni.core import JobValidationError, TopazConfig, default_registry
from gevanni.server import GenerationUnit, Job, Session

TopazProvider = next(provider for provider in default_registry().all() if provider.name == "topaz")


@pytest.mark.req("SP-GEVANNI-61")
@pytest.mark.req("SP-GEVANNI-102")
@pytest.mark.req("SP-GEVANNI-106")
@pytest.mark.req("SP-GEVANNI-114")
@pytest.mark.req("SP-GEVANNI-111")
@pytest.mark.req("SP-GEVANNI-112")
@pytest.mark.parametrize(
    "specified",
    [
        {},
        {"video_bitrate": None},
        {"dynamic_compression_level": None},
        {"video_bitrate": "10m"},
    ],
    ids=["omitted", "bitrate-null", "compression-null", "bitrate"],
)
@pytest.mark.parametrize("descriptor", [False, True], ids=["relative-path", "descriptor"])
def test_topaz_unit_json_replays_explicit_fields_and_upload_bytes(tmp_path, specified, descriptor):
    """Restored units preserve omitted versus explicit null options and the original video input."""
    source = tmp_path / "input.mp4"
    source.write_bytes(b"original-video")
    store = Store(tmp_path / "store")
    values = video_parameters(source, **specified)
    values["source_path"] = "input.mp4"
    if descriptor:
        saved = store.put(io.BytesIO(source.read_bytes()))
        values["source_path"] = {
            "digest": "sha256:" + saved.sha256,
            "filename": "input.mp4",
            "mime_type": "video/mp4",
        }
    payloads, uploads = [], []

    def respond(request):
        if request.url.path == "/video/":
            payloads.append(json.loads(request.content))
            return httpx.Response(200, json={"requestId": "video-1"})
        if request.url.path.endswith("/accept"):
            return httpx.Response(200, json={"urls": ["https://storage.test/upload"]})
        if request.method == "PUT":
            uploads.append(request.content)
            return httpx.Response(200, headers={"ETag": '"etag-1"'})
        if request.url.path.endswith("/complete-upload/"):
            return httpx.Response(204)
        if request.url.host == "storage.test":
            return httpx.Response(200, content=b"enhanced-video")
        return httpx.Response(
            200,
            json={
                "status": "complete",
                "download": {"url": "https://storage.test/result.mp4"},
            },
        )

    async def exercise():
        async with Session(
            TopazProvider,
            store=store,
            config=TopazConfig(api_key="synthetic-key", base_url="https://topaz.test"),
            transport=httpx.MockTransport(respond),
            poll_interval=0,
        ) as session:
            original = session.expand(
                Job.from_mapping(
                    {"app_id": "topaz/proteus", "parameters": values}, base_dir=tmp_path
                )
            ).units[0]
            content = original.to_json()
            restored = GenerationUnit.from_json(content, base_dir=tmp_path)
            for unit in (original, restored):
                events = []
                result = await session.run_unit(unit, on_event=events.append)
                assert result.status == "completed"
                assert result.artifacts[0].data == b"enhanced-video"
                assert events
                assert all(
                    set(event.job.model_dump()) == {"app_id", "parameters"} for event in events
                )
            assert payloads[0] == payloads[1]
            assert uploads == [b"original-video", b"original-video"]
            output = payloads[1]["output"]
            if not specified:
                assert output["dynamicCompressionLevel"] == "High"
            else:
                assert "dynamicCompressionLevel" not in output
            if specified.get("video_bitrate"):
                assert output["videoBitrate"] == "10m"
            else:
                assert "videoBitrate" not in output
            assert json.loads(content)["job"]["parameters"]["source_path"] == values["source_path"]
            assert "lend-" not in content
            assert not list((tmp_path / "store/tmp").glob("lend-*"))

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-43")
@pytest.mark.req("SP-GEVANNI-74")
@pytest.mark.req("SP-GEVANNI-102")
@pytest.mark.parametrize("matrix", [False, True], ids=["iterations", "matrix"])
def test_unit_replay_preserves_nested_explicitness_seeds_defaults_and_secret_context(
    tmp_path, matrix
):
    """Changed defaults cannot alter a restored unit's fixed values or nested explicit options."""
    from provider_example import ExampleConfig
    from pydantic import BaseModel, Field
    from test_matrix import MatrixModel, MatrixProvider
    from test_task_queue import response

    class Options(BaseModel):
        token: str
        mode: str | None = "default"

        def configured_secret_values(self):
            return {self.token}

    class Parameters(MatrixModel):
        seed_field = "seed"
        seed: int | None = None
        options: list[Options]
        labels: dict[str, str] = Field(default_factory=dict)

    class ContextProvider(MatrixProvider):
        models = {Parameters.app_id: Parameters}

        async def create(self, job, parameters):
            return self.interpret(
                (
                    await self.client.request(
                        "POST",
                        "generate",
                        json={
                            "values": parameters.model_dump(mode="json"),
                            "options": [
                                p.model_dump(exclude_unset=True) for p in parameters.options
                            ],
                        },
                    )
                ).json()
            )

    source = tmp_path / "frame:one.png"
    source.write_bytes(b"input")
    secret = "synthetic-context-secret"
    values = {
        "prompt": "Bird",
        "images": ["./frame:one.png"],
        "options": [{"token": secret}, {"token": secret, "mode": None}],
        "labels": {"fields": "ordinary", "children": "ordinary"},
    }
    payload = {"app_id": Parameters.app_id, "parameters": values, "iterations": 2}
    if matrix:
        payload["matrix_axes"] = {
            "mode": "cartesian",
            "axes": [{"field": "prompt", "values": [None, "Other"]}],
        }
    seen = []

    def respond(request):
        seen.append(json.loads(request.content))
        return response()

    async def exercise():
        async with Session(
            ContextProvider,
            config=ExampleConfig(api_key="synthetic-key"),
            transport=httpx.MockTransport(respond),
        ) as session:
            units = session.expand(Job.from_mapping(payload, base_dir=tmp_path)).units
            contents = [u.to_json() for u in units]
            assert all(
                secret not in content and "./frame:one.png" in content for content in contents
            )
            assert len({u.job.parameters["seed"] for u in units}) == 2

            class ChangedDefaults(Parameters):
                width: int = 99

            ContextProvider.models = {Parameters.app_id: ChangedDefaults}
            for unit, content in zip(units, contents, strict=True):
                restored = GenerationUnit.from_json(
                    content, base_dir=tmp_path, context={"parameters": values}
                )
                result = await session.run_unit(restored)
                assert result.status == "completed"
                assert seen[-1]["values"]["seed"] == unit.job.parameters["seed"]
                assert seen[-1]["values"]["width"] == 5
                assert seen[-1]["values"]["images"] == [str(source)]
                assert seen[-1]["options"] == [{"token": secret}, {"token": secret, "mode": None}]
                assert secret in session.secrets
                assert secret not in restored.to_json()
            assert [p["values"]["prompt"] for p in seen] == (
                ["Bird", "Other"] if matrix else ["Bird", "Bird"]
            )

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-61")
@pytest.mark.req("SP-GEVANNI-102")
def test_unit_expansion_keeps_rejecting_explicit_topaz_conflicts(tmp_path):
    """Explicit fields still undergo the provider's mutually exclusive input validation."""
    source = tmp_path / "input.mp4"
    source.write_bytes(b"video")
    with pytest.raises(JobValidationError) as raised:
        Session(TopazProvider).expand(
            Job.from_mapping(
                {
                    "app_id": "topaz/proteus",
                    "parameters": video_parameters(
                        source, video_bitrate=None, dynamic_compression_level=None
                    ),
                },
                base_dir=tmp_path,
            )
        )
    assert any(
        "video_bitrate cannot be combined with dynamic_compression_level" in issue.message
        for issue in raised.value.issues
    )


@pytest.mark.req("SP-GEVANNI-43")
@pytest.mark.req("SP-GEVANNI-63")
@pytest.mark.req("SP-GEVANNI-102")
@pytest.mark.req("SP-GEVANNI-106")
@pytest.mark.req("SP-GEVANNI-109")
@pytest.mark.req("SP-GEVANNI-116")
@pytest.mark.parametrize("matrix", [False, True], ids=["iterations", "matrix"])
@pytest.mark.parametrize("descriptor", [False, True], ids=["relative-path", "descriptor"])
def test_topaz_upload_failure_survives_restart_until_retry_matches_public_unit_execution(
    tmp_path, monkeypatch, matrix, descriptor
):
    """Restart preserves upload failures; explicit retry and run_unit reuse the fixed inputs."""
    from test_task_queue import service, settled

    from gevanni.server.store import JobStore

    monkeypatch.setenv("TOPAZ_API_KEY", "synthetic-key")
    monkeypatch.setenv("TOPAZ_BASE_URL", "https://topaz.test")
    source = tmp_path / "input.mp4"
    source.write_bytes(b"video-input")
    store = Store(tmp_path / "store")
    values = video_parameters(source, video_bitrate=None)
    values["source_path"] = "./input.mp4"
    if descriptor:
        saved = store.put(io.BytesIO(source.read_bytes()))
        values["source_path"] = {
            "digest": "sha256:" + saved.sha256,
            "filename": "input.mp4",
            "mime_type": "video/mp4",
        }
    payload = {
        "app_id": "topaz/proteus",
        "parameters": values,
        "iterations": 2,
        "max_concurrency": 1,
    }
    if matrix:
        payload["matrix_axes"] = {
            "mode": "cartesian",
            "axes": [{"field": "output_width", "values": [None, 128]}],
        }

    class FastVideo(TopazProvider.model_for("topaz/proteus")):
        poll_interval = 0

    class FastTopaz(TopazProvider):
        models = {"topaz/proteus": FastVideo}

    plan = Session(FastTopaz, store=store).expand(Job.from_mapping(payload, base_dir=tmp_path))
    fixed = [u.job.parameters for u in plan.units]
    payloads, uploads, calls = [], [], []
    fail_upload = True
    deleted = set()

    def respond(request):
        calls.append((request.method, request.url.path))
        if request.url.path == "/video/":
            payloads.append(json.loads(request.content))
            return httpx.Response(200, json={"requestId": str(len(payloads))})
        if request.url.path.endswith("/accept"):
            identifier = request.url.path.split("/")[-2]
            return httpx.Response(200, json={"urls": ["https://storage.test/upload/" + identifier]})
        if request.method == "PUT":
            uploads.append(request.content)
            if fail_upload:
                durable = next(iter(JobStore(tmp_path).records.values()))
                task = next(
                    t
                    for t in durable["tasks"]
                    if t["attempts"]
                    and t["attempts"][-1]["reference"]["request_id"]
                    == request.url.path.split("/")[-1]
                )
                assert task["attempts"][-1]["submitted_at"] is None
                return httpx.Response(400, json={"error": "upload failed"})
            return httpx.Response(200, headers={"ETag": "part"})
        if request.method == "DELETE":
            deleted.add(request.url.path.split("/")[-1])
            return httpx.Response(204)
        if request.url.path.endswith("/status"):
            identifier = request.url.path.split("/")[-2]
            if identifier in {"1", "2"}:
                return httpx.Response(
                    200,
                    json={"status": "canceling"}
                    if identifier in deleted
                    else {"status": "requested", "uploadId": "pending"},
                )
            return httpx.Response(
                200,
                json={"status": "complete", "download": {"url": "https://storage.test/output.mp4"}},
            )
        if request.url.path.endswith("/complete-upload/"):
            return httpx.Response(204)
        return httpx.Response(200, content=b"output-video")

    async def exercise():
        nonlocal fail_upload
        async with service(tmp_path, respond, provider=FastTopaz) as (client, app):
            reply = await client.post("/api/providers/topaz/jobs", json=payload)
            assert reply.status_code == 202, reply.text
            url = reply.json()["status_url"]
            first = await settled(client, app, url)
            assert [t["status"] for t in first["tasks"]] == ["failed", "failed"]
            assert [t["parameters"] for t in first["tasks"]] == fixed
            assert all(t["attempts"][0]["submitted_at"] is None for t in first["tasks"])
            assert all(t["error"]["type"] == "accepted_interaction" for t in first["tasks"])
        before_restart = list(calls)
        fail_upload = False
        async with service(tmp_path, respond, provider=FastTopaz) as (client, app):
            restarted = await settled(client, app, url)
            assert restarted["status"] == "failed", restarted
            assert restarted["tasks"] == first["tasks"]
            assert calls == before_restart

            reply = await client.post(url + "/retry")
            assert reply.status_code == 202, reply.text
            assert reply.json()["tasks"] == [
                {"number": number, "next_operation": "send", "attempt": 2} for number in (1, 2)
            ]
            recovered = await settled(client, app, url)
            assert recovered["status"] == "completed", recovered
            assert [t["parameters"] for t in recovered["tasks"]] == fixed
            assert [len(t["attempts"]) for t in recovered["tasks"]] == [2, 2]
            assert all(t["attempts"][0]["submitted_at"] is None for t in recovered["tasks"])
            for task, before in zip(recovered["tasks"], first["tasks"], strict=True):
                assert task["attempts"][0] == before["attempts"][0]
                assert (await client.get(task["artifacts"][0]["url"])).content == b"output-video"
        async with Session(
            FastTopaz, store=store, transport=httpx.MockTransport(respond)
        ) as session:
            for unit in plan.units:
                restored = GenerationUnit.from_json(unit.to_json(), base_dir=tmp_path)
                assert (await session.run_unit(restored)).artifacts[0].data == b"output-video"
                assert "lend-" not in restored.to_json()
        assert payloads[:2] == payloads[2:4] == payloads[4:]
        assert uploads == [b"video-input"] * 6
        assert deleted == set()
        assert not list((tmp_path / "store/tmp").glob("lend-*"))

    asyncio.run(exercise())
