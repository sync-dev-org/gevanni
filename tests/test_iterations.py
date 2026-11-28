import asyncio
import base64
import json
from typing import ClassVar

import httpx
import pytest
from provider_example import ExampleConfig, ExampleModel, ExampleProvider
from pydantic import Field

from gevanni import Job, JobValidationError, Output, Result, Session
from gevanni.jobs import StoredJob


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
            "output_dir": "output",
            "slug": "image",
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


@pytest.mark.req("SP-GEVANNI-42")
def test_run_all_bounds_active_generations_and_returns_submission_order():
    """At most two generations stay active while results retain submission order."""
    submitted = []
    completed = []
    active = 0
    peak = 0

    async def exercise():
        first_pair = asyncio.Event()
        third_started = asyncio.Event()

        async def respond(request):
            nonlocal active, peak
            assert request.method == "POST"
            number = len(submitted) + 1
            submitted.append(number)
            active += 1
            peak = max(peak, active)
            if number == 2:
                first_pair.set()
            if number <= 2:
                await first_pair.wait()
            if number == 1:
                await third_started.wait()
            if number == 3:
                third_started.set()
            active -= 1
            completed.append(number)
            return httpx.Response(200, json=image_payload(number))

        async with example_session(respond) as session:
            results = await asyncio.wait_for(
                session.run_all(
                    Job(
                        app_id="example-image",
                        parameters={"prompt": "image"},
                        iterations=3,
                        max_concurrency=2,
                    )
                ),
                timeout=2,
            )
        assert isinstance(results, tuple)
        assert [result.request_id for result in results] == ["image-1", "image-2", "image-3"]
        assert [result.artifacts[0].data for result in results] == [
            b"image 1",
            b"image 2",
            b"image 3",
        ]

    asyncio.run(exercise())
    assert submitted == [1, 2, 3]
    assert completed[0] == 2
    assert peak == 2
    assert active == 0


@pytest.mark.req("SP-GEVANNI-42")
@pytest.mark.req("SP-GEVANNI-45")
def test_concurrent_saved_generations_reserve_distinct_takes_across_versions(tmp_path):
    """Parallel downloads reserve consecutive takes without overwriting earlier versions."""
    root = tmp_path / "G-0001_demo" / "output"
    (root / "v1-4").mkdir(parents=True)
    previous = root / "v1-4/old.png"
    previous.write_bytes(b"previous")
    created = []

    async def exercise():
        downloads = 0
        both_reserved = asyncio.Event()

        async def respond(request):
            nonlocal downloads
            if request.method == "POST":
                number = len(created) + 1
                created.append(number)
                return httpx.Response(
                    200,
                    json={
                        "id": f"image-{number}",
                        "state": "ready",
                        "images": [{"url": f"https://cdn.test/{number}"}],
                    },
                )
            downloads += 1
            if downloads == 2:
                assert {path.name for path in root.iterdir()} >= {"v2-5", "v2-6"}
                both_reserved.set()
            if downloads <= 2:
                await both_reserved.wait()
            return httpx.Response(200, content=request.url.path.encode())

        job = StoredJob(
            app_id="example-image",
            parameters={"prompt": "image"},
            output_dir=root,
            slug="different",
            version=2,
            iterations=3,
            max_concurrency=2,
        )
        async with example_session(respond) as session:
            results = await asyncio.wait_for(session.run_all(job), timeout=2)
        assert sorted(result.take for result in results) == [5, 6, 7]
        for result in results:
            path = root / f"v2-{result.take}/G-0001_demo_v2-{result.take}-1.png"
            assert result.artifacts[0].file_path == path
            assert path.read_bytes() == b"/" + result.request_id.removeprefix("image-").encode()

    asyncio.run(exercise())
    assert previous.read_bytes() == b"previous"


@pytest.mark.req("SP-GEVANNI-42")
def test_run_rejects_multiple_generations_and_run_all_always_returns_tuple():
    """Single calls keep Result while run_all always returns a collection."""
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json=image_payload(len(requests)))

    async def exercise():
        job = Job(app_id="example-image", parameters={"prompt": "image"})
        async with example_session(respond) as session:
            with pytest.raises(JobValidationError) as caught:
                await session.run(job.model_copy(update={"iterations": 2}))
            assert "run_all" in str(caught.value.issues[0].message)
            assert requests == []
            assert isinstance(await session.run(job), Result)
            results = await session.run_all(job)
            assert isinstance(results, tuple) and len(results) == 1
            assert results[0].request_id == "image-2"

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-42")
@pytest.mark.req("SP-GEVANNI-39")
def test_errors_and_timeouts_release_slots_and_preserve_all_outcomes():
    """Submission failures and timeouts retain ordered errors while later generations finish."""
    from gevanni import AcceptedInteractionError, APIError, GenerationBatchError

    submitted = []

    async def respond(request):
        if request.method == "GET":
            return httpx.Response(200, json={"id": "image-2", "state": "waiting"})
        number = len(submitted) + 1
        submitted.append(number)
        if number == 1:
            return httpx.Response(400, json={"error": {"message": "bad synthetic-key"}})
        if number == 2:
            return httpx.Response(200, json={"id": "image-2", "state": "waiting"})
        if number == 3:
            return httpx.Response(200, json={"id": "image-3", "state": "blocked"})
        return httpx.Response(200, json=image_payload(number))

    async def exercise():
        async with example_session(respond, poll_timeout=0.01) as session:
            with pytest.raises(GenerationBatchError) as caught:
                await session.run_all(
                    Job(
                        app_id="example-image",
                        parameters={"prompt": "image"},
                        iterations=4,
                        max_concurrency=1,
                    )
                )
        error = caught.value
        assert error.results[:2] == (None, None)
        assert [result.status for result in error.results[2:]] == ["rejected", "completed"]
        assert isinstance(error.errors[0], APIError)
        assert error.errors[0].status_code == 400
        assert "synthetic-key" not in error.errors[0].message
        assert isinstance(error.errors[1], AcceptedInteractionError)
        assert error.errors[1].request_id == "image-2"
        assert error.errors[1].status == "in_progress"
        assert "Timed out" in str(error.errors[1].cause)
        assert error.errors[2:] == (None, None)

    asyncio.run(exercise())
    assert submitted == [1, 2, 3, 4]


class SeedModel(ExampleModel):
    seed_field: ClassVar[str | None] = "noise_seed"
    noise_seed: int | None = Field(default=None, ge=0, le=2**31 - 1)


class SeedProvider(ExampleProvider):
    models = {SeedModel.app_id: SeedModel}


@pytest.mark.req("SP-GEVANNI-43")
@pytest.mark.parametrize("seed", [None, 0, 51])
def test_seed_declaration_assigns_distinct_seeds_or_reuses_explicit_value(monkeypatch, seed):
    """Only declared models receive automatic seeds and each result retains the submitted seed."""
    monkeypatch.setattr(
        "gevanni.runner.random.sample", lambda population, count: [19, 8, 40][:count]
    )
    requests = []

    def respond(request):
        requests.append(json.loads(request.content))
        return httpx.Response(200, json=image_payload(len(requests)))

    parameters = {"prompt": "image"}
    if seed is not None:
        parameters["noise_seed"] = seed

    async def exercise():
        async with example_session(respond, SeedProvider) as session:
            results = await session.run_all(
                Job(app_id="example-image", parameters=parameters, iterations=3)
            )
        expected = [19, 8, 40] if seed is None else [seed] * 3
        assert [request["noise_seed"] for request in requests] == expected
        assert [result.metadata["seed"] for result in results] == expected
        assert "noise_seed" not in parameters if seed is None else parameters["noise_seed"] == seed

    asyncio.run(exercise())


class ExternalModel(ExampleModel):
    destination: str

    def external_destination(self):
        return self.destination


class ExternalProvider(ExampleProvider):
    models = {ExternalModel.app_id: ExternalModel}


@pytest.mark.req("SP-GEVANNI-42")
def test_duplicate_external_destination_is_rejected_before_client_configuration():
    """Repeated external output is invalid without resolving credentials or sending a generation."""
    job = Job(
        app_id="example-image",
        parameters={"prompt": "image", "destination": "s3://b/key"},
        iterations=2,
    )

    async def exercise():
        # Missing credentials expose any attempt to configure a client before validation.
        async with Session(ExternalProvider, config=ExampleConfig(api_key="")) as session:
            for operation in [session.validate, session.run_all]:
                with pytest.raises(JobValidationError) as caught:
                    result = operation(job)
                    if asyncio.iscoroutine(result):
                        await result
                assert "external" in caught.value.issues[0].message.lower()

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-42")
@pytest.mark.parametrize("flags", [[], ["-n", "3", "--max-concurrency", "2"]])
def test_cli_runs_iterations_from_yaml_or_option_overrides(write_job, monkeypatch, flags):
    """CLI options override the job generation count and concurrency limit."""
    from ruamel.yaml import YAML
    from typer.testing import CliRunner

    from gevanni.cli import create_app
    from gevanni.providers import ProviderRegistry

    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")
    path = write_job("example-image", {"prompt": "image"}, iterations=2, max_concurrency=1)
    registry = ProviderRegistry()
    registry.register(ExampleProvider)
    active = 0
    peak = 0
    submitted = []

    async def respond(request):
        nonlocal active, peak
        number = len(submitted) + 1
        submitted.append(number)
        active += 1
        peak = max(peak, active)
        await asyncio.sleep(0)
        active -= 1
        return httpx.Response(200, json=image_payload(number))

    result = CliRunner().invoke(
        create_app(registry=registry, transport=httpx.MockTransport(respond)),
        ["example", "run", "-c", str(path), *flags],
    )
    assert result.exit_code == 0, result.output
    payload = YAML(typ="safe").load(result.stdout)
    count, concurrency = (3, 2) if flags else (2, 1)
    assert len(payload["results"]) == count
    assert [item["request_id"] for item in payload["results"]] == [
        f"image-{number}" for number in range(1, count + 1)
    ]
    assert peak == concurrency


@pytest.mark.req("SP-GEVANNI-42")
@pytest.mark.req("SP-GEVANNI-39")
def test_cli_batch_errors_preserve_success_and_accepted_and_unaccepted_failures(
    write_job, monkeypatch
):
    """A failed batch retains every position, recoverable ID and saved successful output."""
    from ruamel.yaml import YAML
    from typer.testing import CliRunner

    from gevanni.cli import create_app
    from gevanni.providers import ProviderRegistry

    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")
    registry = ProviderRegistry()
    registry.register(ExampleProvider)
    submitted = []

    def respond(request):
        if request.method == "GET":
            return httpx.Response(400, json={"error": {"message": "poll synthetic-key"}})
        number = len(submitted) + 1
        submitted.append(number)
        if number == 1:
            return httpx.Response(400, json={"error": {"message": "create synthetic-key"}})
        if number == 2:
            return httpx.Response(200, json={"id": "image-2", "state": "waiting"})
        return httpx.Response(200, json=image_payload(number))

    path = write_job("example-image", {"prompt": "image"}, iterations=3)
    result = CliRunner().invoke(
        create_app(registry=registry, transport=httpx.MockTransport(respond)),
        ["example", "run", "-c", str(path)],
    )
    assert result.exit_code == 1, result.output
    payload = YAML(typ="safe").load(result.stdout)
    assert payload["results"][0] is None
    assert payload["results"][1] == {"request_id": "image-2", "takes": [], "status": "in_progress"}
    assert payload["results"][2]["status"] == "completed"
    assert payload["results"][2]["takes"][0]["batches"]
    assert "Generation 1" in result.stderr and "Generation 2" in result.stderr
    assert "synthetic-key" not in result.stdout + result.stderr
    assert submitted == [1, 2, 3]


@pytest.mark.req("SP-GEVANNI-45")
@pytest.mark.req("SP-GEVANNI-43")
@pytest.mark.parametrize("provider", ["gemini", "vertex-ai"])
def test_google_generation_uses_folder_identity_without_adding_seeds(tmp_path, provider):
    """Both Google providers use the common folder identity while preserving their seed defaults."""
    from test_library import LocalCredentials, image_response

    from gevanni import GeminiConfig, VertexAIConfig

    requests = []

    def respond(request):
        requests.append(json.loads(request.content))
        return httpx.Response(200, json=image_response())

    config = (
        GeminiConfig(api_key="synthetic-key", base_url="https://google.test")
        if provider == "gemini"
        else VertexAIConfig(
            project="synthetic-project",
            base_url="https://google.test",
            credentials=LocalCredentials(),
        )
    )

    async def exercise():
        async with Session(
            provider, config=config, transport=httpx.MockTransport(respond)
        ) as session:
            job = Job(app_id="gemini-omni-1.2-flash", parameters={"prompt": "image"}, iterations=3)
            results = await session.run_all(
                job,
                output=Output(
                    output_dir=tmp_path / "G-0001_demo/output",
                    slug="other",
                ),
            )
        assert len(results) == 3
        assert sorted(result.take for result in results) == [1, 2, 3]
        for result in results:
            assert result.artifacts[0].file_path.name == f"G-0001_demo_v1-{result.take}-1.png"
            assert "seed" not in result.metadata

    asyncio.run(exercise())
    assert all("seed" not in request.get("generation_config", {}) for request in requests)


@pytest.mark.req("SP-GEVANNI-35")
def test_cancelled_generation_does_not_return_an_exception_as_a_typed_result():
    """Async cancellation propagates without occupying a position promised to hold Result."""

    async def respond(request):
        raise asyncio.CancelledError()

    async def exercise():
        async with example_session(respond) as session:
            with pytest.raises(asyncio.CancelledError):
                await session.run_all(
                    Job(app_id="example-image", parameters={"prompt": "image"}, iterations=2)
                )

    asyncio.run(exercise())
