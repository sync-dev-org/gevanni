import asyncio
import json
from dataclasses import replace
from pathlib import Path

import httpx
import pytest
from provider_example import ExampleModel, ExampleProvider
from pydantic import Field, ValidationInfo, field_validator
from test_iterations import SeedProvider, example_session, image_payload

from gevanni import (
    AcceptedInteractionError,
    APIError,
    ExternalReceipt,
    GenerationBatchError,
    Job,
    JobValidationError,
    MatrixResult,
    Output,
    Session,
)
from gevanni.jobs import StoredJob
from gevanni.parameters import MediaParameters


def matrix_axes(*axes):
    return {"mode": "cartesian", "axes": list(axes)}


@pytest.mark.req("SP-GEVANNI-44")
def test_matrix_job_preserves_axes_in_memory_and_when_loading_a_stored_mapping(tmp_path):
    """Both mapping forms retain single fields and synchronized groups with null values."""
    axes = matrix_axes(
        {"field": "prompt", "values": ["A", "B"]},
        {"fields": ["width", "height"], "value_set": [[1, 2], [None, 3]]},
    )
    payload = {
        "app_id": "example-image",
        "parameters": {"prompt": "base", "width": 4, "height": 5},
        "matrix_axes": axes,
    }
    for output in [{}, {"output_dir": "output", "slug": "image", "version": 2}]:
        job = Job.from_mapping({**payload, **output}, base_dir=tmp_path)
        assert job.model_dump(exclude_none=True)["matrix_axes"] == axes
        assert job.base_dir == tmp_path.resolve()


@pytest.mark.req("SP-GEVANNI-44")
@pytest.mark.parametrize(
    "axes",
    [
        {"mode": "zip", "axes": [{"field": "prompt", "values": ["A"]}]},
        matrix_axes(),
        matrix_axes({}),
        matrix_axes({"field": "prompt"}),
        matrix_axes({"values": ["A"]}),
        matrix_axes({"field": "prompt", "values": []}),
        matrix_axes({"fields": [], "value_set": [[]]}),
        matrix_axes({"fields": ["prompt"], "value_set": []}),
        matrix_axes({"fields": ["prompt", "width"], "value_set": [["A"]]}),
        matrix_axes({"field": "prompt", "value_set": [["A"]]}),
        matrix_axes({"field": "prompt", "values": ["A"], "fields": ["prompt"]}),
        matrix_axes({"field": "prompt", "values": ["A"], "unknown": True}),
        matrix_axes({"field": "absent", "values": ["A"]}),
        matrix_axes({"fields": ["prompt", "absent"], "value_set": [["A", 1]]}),
    ],
)
def test_invalid_matrix_axes_are_rejected_as_matrix_input(axes):
    """Malformed axes and references to absent parameters identify the invalid matrix input."""
    with pytest.raises(JobValidationError) as caught:
        Job(app_id="example-image", parameters={"prompt": "base", "width": 4}, matrix_axes=axes)
    assert all(issue.location != ("matrix_axes",) for issue in caught.value.issues)


class MatrixModel(ExampleModel):
    width: int = Field(default=5, ge=1)
    height: int = Field(default=6, ge=1)
    images: list[Path] = Field(default_factory=list)

    @field_validator("images")
    @classmethod
    def resolve_images(cls, values: list[Path], info: ValidationInfo):
        return MediaParameters.local_media(values, info)


class MatrixProvider(ExampleProvider):
    models = {MatrixModel.app_id: MatrixModel}

    async def create(self, job, parameters):
        response = await self.client.request(
            "POST", "generate", json=parameters.model_dump(mode="json")
        )
        return self.interpret(response.json())


def matrix_job(*axes, parameters=None, **options):
    return Job(
        app_id="example-image",
        parameters={"prompt": "base", "width": 5, "height": 6}
        if parameters is None
        else parameters,
        matrix_axes=matrix_axes(*axes),
        **options,
    )


@pytest.mark.req("SP-GEVANNI-44")
@pytest.mark.req("SP-GEVANNI-42")
def test_cartesian_cells_validate_before_sending_and_return_in_cell_order():
    """Six validated cells run within two slots and retain coordinates and null inheritance."""
    validated = []
    submitted = []
    completed = []
    active = peak = 0

    class CheckedModel(MatrixModel):
        @field_validator("width")
        @classmethod
        def record_width(cls, value):
            validated.append(value)
            return value

    class CheckedProvider(MatrixProvider):
        models = {CheckedModel.app_id: CheckedModel}

    async def exercise():
        pair_started = asyncio.Event()
        third_started = asyncio.Event()

        async def respond(request):
            nonlocal active, peak
            assert len(validated) == 6
            submitted.append(json.loads(request.content))
            number = len(submitted)
            active += 1
            peak = max(peak, active)
            if number == 2:
                pair_started.set()
            if number < 3:
                await pair_started.wait()
            if number == 1:
                await third_started.wait()
            if number == 3:
                third_started.set()
            active -= 1
            completed.append(number)
            return httpx.Response(200, json=image_payload(number))

        job = matrix_job(
            {"field": "prompt", "values": ["A", "B"]},
            {"fields": ["width", "height"], "value_set": [[3, None], [4, 7], [None, 8]]},
            parameters={"prompt": "invalid:base", "width": 5, "height": 6},
            iterations=9,
            max_concurrency=2,
        )
        async with example_session(respond, CheckedProvider) as session:
            results = await asyncio.wait_for(session.run_matrix(job), timeout=2)
        assert isinstance(results, MatrixResult)
        assert results.skipped_cells == ()
        assert [item.cell for item in results.cells] == [1, 2, 3, 4, 5, 6]
        assert [item.coords for item in results.cells] == [
            {"prompt": prompt, "width": width, "height": height}
            for prompt in ["A", "B"]
            for width, height in [(3, None), (4, 7), (None, 8)]
        ]
        assert [item.result.artifacts[0].data for item in results.cells] == [
            f"image {number}".encode() for number in range(1, 7)
        ]
        assert all(item.result.take is None for item in results.cells)
        assert [(item["prompt"], item["width"], item["height"]) for item in submitted] == [
            (prompt, width, height)
            for prompt in ["A", "B"]
            for width, height in [(3, 6), (4, 7), (5, 8)]
        ]
        assert job.parameters == {"prompt": "invalid:base", "width": 5, "height": 6}

    asyncio.run(exercise())
    assert peak == 2 and active == 0
    assert completed[0] == 2


@pytest.mark.req("SP-GEVANNI-44")
def test_invalid_cell_prevents_every_submission_and_reports_all_invalid_cells(tmp_path):
    """Every cell is checked before credentials or output directories are required."""
    from provider_example import ExampleConfig

    validated = []

    class CheckedModel(MatrixModel):
        @field_validator("width", mode="before")
        @classmethod
        def record_width(cls, value):
            validated.append(value)
            return value

    class CheckedProvider(MatrixProvider):
        models = {CheckedModel.app_id: CheckedModel}

    job = matrix_job(
        {"field": "prompt", "values": ["A", "B"]},
        {"field": "width", "values": [1, -2, 3]},
    )

    async def exercise():
        async with Session(CheckedProvider, config=ExampleConfig(api_key="")) as session:
            with pytest.raises(JobValidationError) as caught:
                await session.run_matrix(
                    job, output=Output(output_dir=tmp_path / "out", slug="image")
                )
            assert {issue.location[:2] for issue in caught.value.issues} == {
                ("cells", 2),
                ("cells", 5),
            }
        assert validated == [1, -2, 3, 1, -2, 3]
        assert not (tmp_path / "out").exists()

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-44")
@pytest.mark.req("SP-GEVANNI-35")
def test_matrix_entry_points_validate_without_authentication():
    """The matrix entry point has a fixed return type and validates independently of credentials."""
    from provider_example import ExampleConfig

    matrix = matrix_job({"field": "prompt", "values": ["A"]})
    plain = Job(app_id="example-image", parameters={"prompt": "A"})

    async def exercise():
        async with Session(MatrixProvider, config=ExampleConfig(api_key="")) as session:
            assert session.validate(matrix).status == "valid"
            for operation in [session.run, session.run_all]:
                with pytest.raises(JobValidationError) as caught:
                    await operation(matrix)
                assert "run_matrix" in caught.value.issues[0].message
            with pytest.raises(JobValidationError) as caught:
                await session.run_matrix(plain)
            assert "run_all" in caught.value.issues[0].message

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-44")
@pytest.mark.req("SP-GEVANNI-56")
def test_cell_jobs_keep_independent_input_and_output_directories(tmp_path):
    """Cell jobs and standalone child files replay into the actual cell output directory."""
    from gevanni import write_result_json

    inputs, outputs = tmp_path / "inputs", tmp_path / "outputs"
    inputs.mkdir()
    outputs.mkdir()
    source = inputs / "source.png"
    source.write_bytes(b"source image")
    job = Job.from_mapping(
        {
            "app_id": "example-image",
            "parameters": {"prompt": "base", "images": ["source.png"]},
            "matrix_axes": matrix_axes({"field": "prompt", "values": ["A"]}),
        },
        base_dir=inputs,
    )
    output = Output.from_mapping({"output_dir": "out", "slug": "demo"}, base_dir=outputs)

    async def exercise():
        events = []
        async with example_session(
            lambda request: httpx.Response(200, json=image_payload(1)), MatrixProvider
        ) as session:
            result = await session.run_matrix(job, output=output, on_event=events.append)
            cell = result.cells[0]
            folder = outputs / "out/c1-v1-1"
            assert cell.result.artifacts[0].file_path.parent == folder
            assert cell.job.output_dir == folder
            assert cell.job.base_dir == inputs
            assert MatrixProvider._local_inputs(MatrixProvider.validate(cell.job)) == (source,)
            assert all(event.job.output_dir == folder for event in events)
            report = write_result_json(cell.job, cell.result, output=cell.job, folder=folder)
            assert not report.warnings
            record = json.loads(report.paths[0].read_text())
            assert record["output_dir"] == "out/c1-v1-1"
            assert record["parameters"]["images"] == ["source.png"]
            child_path = folder / "c1-v1-1-job.json"
            payload = json.loads(child_path.read_text())
            assert payload["parameters"]["images"] == [str(source)]
            assert Path(payload["output_dir"]) == folder
            child = StoredJob.from_json(child_path)
            replay = await session.run(child)
            assert replay.artifacts[0].file_path.parent == folder / "v1-1"
            assert not (inputs / "out").exists()

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-44")
@pytest.mark.req("SP-GEVANNI-45")
@pytest.mark.parametrize("parent", ["G-0042_demo", "generic"])
def test_saved_matrix_resumes_latest_version_take_and_writes_runnable_children(
    tmp_path, monkeypatch, parent
):
    """Pending cells share a take, then advance together, and their JSON jobs run through CLI."""
    root = tmp_path / parent / "output"
    (root / "c1-v2-3").mkdir(parents=True)
    identity = parent if parent.startswith("G-") else "image"
    previous = root / f"c1-v2-3/{identity}_c1_v2-3-1.png"
    previous.write_bytes(b"previous")
    (root / "c1-v1-99").mkdir()
    (root / f"c1-v1-99/{identity}_c1_v1-99-1.png").write_bytes(b"old version")
    (root / "v2-100").mkdir()
    prefix = "G-0042_" if parent.startswith("G-") else ""
    second = root / "c2-v2-3"
    second.mkdir()
    (second / f"{prefix}c2-v2-3-job.json").write_text("compiled child only")
    source = tmp_path / "source.png"
    source.write_bytes(b"source image")
    job = Job.from_mapping(
        {
            "app_id": "example-image",
            "parameters": {"prompt": "base", "images": ["source.png"]},
            "matrix_axes": matrix_axes({"field": "prompt", "values": ["A", "B", "C"]}),
            "iterations": 7,
        },
        base_dir=tmp_path,
    )
    output = Output(output_dir=root, slug="image", version=2)
    requests = []

    def respond(request):
        requests.append(json.loads(request.content))
        return httpx.Response(200, json=image_payload(len(requests)))

    async def exercise():
        async with example_session(respond, MatrixProvider) as session:
            resumed = await session.run_matrix(job, output=output)
            assert [(item.cell, item.take) for item in resumed.skipped_cells] == [(1, 3)]
            assert [item.cell for item in resumed.cells] == [2, 3]
            for item in resumed.cells:
                assert item.result.take == 3
                folder = root / f"c{item.cell}-v2-3"
                path = folder / f"{identity}_c{item.cell}_v2-3-1.png"
                assert item.result.artifacts[0].file_path == path
                assert path.read_bytes().startswith(b"image ")
                child_path = folder / f"{prefix}c{item.cell}-v2-3-job.json"
                payload = json.loads(child_path.read_text())
                assert "matrix_axes" not in payload
                assert payload["iterations"] == 1
                assert Path(payload["output_dir"]) == folder
                assert payload["parameters"]["images"] == [str(source)]
                child = StoredJob.from_json(child_path)
                assert session.validate(child).status == "valid"
            assert previous.read_bytes() == b"previous"
            again = await session.run_matrix(job, output=output)
            assert again.skipped_cells == ()
            assert [item.result.take for item in again.cells] == [4, 4, 4]
            monkeypatch.chdir(tmp_path.parent)
            child = StoredJob.from_json(root / f"c2-v2-3/{prefix}c2-v2-3-job.json")
            standalone = await session.run(child)
            assert standalone.status == "completed"
            assert standalone.artifacts[0].file_path.is_file()

    asyncio.run(exercise())
    assert [request["prompt"] for request in requests] == ["B", "C", "A", "B", "C", "B"]

    from typer.testing import CliRunner

    from gevanni.cli import create_app
    from gevanni.providers import ProviderRegistry

    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")
    registry = ProviderRegistry()
    registry.register(MatrixProvider)
    child_path = root / f"c2-v2-3/{prefix}c2-v2-3-job.json"
    outcome = CliRunner().invoke(
        create_app(registry=registry, transport=httpx.MockTransport(respond)),
        ["example", "run", "-c", str(child_path)],
    )
    assert outcome.exit_code == 0, outcome.output
    payload = json.loads(outcome.stdout)
    assert payload["status"] == "completed"
    assert Path(payload["takes"][0]["batches"][0]["file_path"]).is_file()
    assert requests[-1] == requests[-2]


class ExternalMatrixModel(ExampleModel):
    destination: str

    def external_destination(self):
        return self.destination


class ExternalMatrixProvider(ExampleProvider):
    models = {ExternalMatrixModel.app_id: ExternalMatrixModel}

    def interpret(self, payload):
        interaction = super().interpret(payload)
        if payload.get("destination"):
            return replace(interaction, receipt=ExternalReceipt(payload["destination"]))
        return interaction


@pytest.mark.req("SP-GEVANNI-44")
@pytest.mark.req("SP-GEVANNI-42")
def test_matrix_rejects_duplicate_external_destinations_before_configuration():
    """Two cells cannot overwrite one external destination, even with iterations ignored."""
    from provider_example import ExampleConfig

    job = matrix_job(
        {"field": "prompt", "values": ["A", "B"]},
        parameters={"prompt": "base", "destination": "s3://bucket/object"},
        iterations=1,
    )

    async def exercise():
        async with Session(ExternalMatrixProvider, config=ExampleConfig(api_key="")) as session:
            for operation in [session.validate, session.run_matrix]:
                with pytest.raises(JobValidationError) as caught:
                    result = operation(job)
                    if asyncio.iscoroutine(result):
                        await result
                assert "external" in caught.value.issues[0].message.lower()

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-44")
@pytest.mark.req("SP-GEVANNI-50")
@pytest.mark.parametrize("saved", [False, True])
@pytest.mark.parametrize("receipt_suffix", ["json", "yaml"])
def test_matrix_external_receipts_are_returned_and_prove_cell_completion(
    tmp_path, saved, receipt_suffix
):
    """External receipt files count as completed cells without inspecting their contents."""
    root = tmp_path / "out"
    if saved:
        first = root / "c1-v1-1"
        first.mkdir(parents=True)
        (first / f"image_c1_v1-1.external.{receipt_suffix}").write_bytes(b"opaque receipt")
    job = matrix_job(
        {"field": "destination", "values": ["s3://bucket/a", "s3://bucket/b"]},
        parameters={"prompt": "base", "destination": "s3://bucket/base"},
        iterations=9,
    )
    requests = []

    def respond(request):
        destination = json.loads(request.content)["destination"]
        requests.append(destination)
        return httpx.Response(
            200, json={"id": destination[-1], "state": "ready", "destination": destination}
        )

    async def exercise():
        async with example_session(respond, ExternalMatrixProvider) as session:
            result = await session.run_matrix(
                job, output=Output(output_dir=root, slug="image") if saved else None
            )
        assert [item.result.receipt.destination for item in result.cells] == (
            ["s3://bucket/b"] if saved else ["s3://bucket/a", "s3://bucket/b"]
        )
        assert all(
            item.result.artifacts == () and item.result.status == "completed"
            for item in result.cells
        )
        if saved:
            assert [(item.cell, item.take) for item in result.skipped_cells] == [(1, 1)]
            assert result.cells[0].result.receipt.file_path.is_file()
        else:
            assert result.skipped_cells == ()
            assert not root.exists()
            assert all(item.result.receipt.file_path is None for item in result.cells)

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-43")
@pytest.mark.req("SP-GEVANNI-44")
@pytest.mark.parametrize("seed", [None, 0])
def test_matrix_seeds_are_distinct_per_cell_or_preserve_explicit_values(seed):
    """Automatic seeds vary across cells and remain in results while explicit seeds stay fixed."""
    parameters = {"prompt": "base"}
    if seed is not None:
        parameters["noise_seed"] = seed
    job = matrix_job({"field": "prompt", "values": ["A", "B", "C"]}, parameters=parameters)
    seeds = []

    def respond(request):
        seeds.append(json.loads(request.content)["noise_seed"])
        return httpx.Response(200, json=image_payload(len(seeds)))

    async def exercise():
        async with example_session(respond, SeedProvider) as session:
            result = await session.run_matrix(job)
        assert [item.result.metadata["seed"] for item in result.cells] == seeds
        assert len(set(seeds)) == (3 if seed is None else 1)
        if seed is not None:
            assert seeds == [seed] * 3

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-44")
@pytest.mark.req("SP-GEVANNI-39")
def test_matrix_batch_failures_retain_coordinates_successes_and_redact_secrets(tmp_path):
    """Failed matrices retain cells, skips and typed failures without secrets."""
    first = tmp_path / "out/c1-v1-1"
    first.mkdir(parents=True)
    (first / "image_c1_v1-1-1.png").write_bytes(b"old")
    job = matrix_job(
        {"field": "prompt", "values": ["skip", "synthetic-key", "poll", "success"]},
        max_concurrency=1,
    )
    submitted = []

    def respond(request):
        if request.method == "GET":
            return httpx.Response(400, json={"error": {"message": "poll synthetic-key"}})
        prompt = json.loads(request.content)["prompt"]
        submitted.append(prompt)
        if prompt == "synthetic-key":
            return httpx.Response(400, json={"error": {"message": "create synthetic-key"}})
        if prompt == "poll":
            return httpx.Response(200, json={"id": "poll-id", "state": "waiting"})
        return httpx.Response(200, json=image_payload(4))

    async def exercise():
        async with example_session(respond, MatrixProvider) as session:
            with pytest.raises(GenerationBatchError) as caught:
                await session.run_matrix(
                    job, output=Output(output_dir=tmp_path / "out", slug="image")
                )
        error = caught.value
        assert error.results[:2] == (None, None)
        assert isinstance(error.errors[0], APIError)
        assert isinstance(error.errors[1], AcceptedInteractionError)
        assert error.errors[1].request_id == "poll-id"
        assert error.results[2].status == "completed" and error.errors[2] is None
        assert [(item.cell, item.take) for item in error.matrix_result.skipped_cells] == [(1, 1)]
        assert [item.cell for item in error.matrix_result.cells] == [2, 3, 4]
        assert [item.result for item in error.matrix_result.cells] == list(error.results)
        assert "synthetic-key" not in repr(error.matrix_result)
        assert "synthetic-key" not in error.errors[0].message

    asyncio.run(exercise())
    assert submitted == ["synthetic-key", "poll", "success"]


@pytest.mark.req("SP-GEVANNI-44")
@pytest.mark.req("SP-GEVANNI-42")
@pytest.mark.parametrize("failure", [False, True])
def test_cli_emits_matrix_cells_skips_and_preserves_partial_failures(
    write_job, monkeypatch, failure
):
    """The CLI reports cells and skips, ignores iterations and retains accepted failure IDs."""
    from typer.testing import CliRunner

    from gevanni.cli import create_app
    from gevanni.providers import ProviderRegistry

    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")
    path = write_job(
        "example-image",
        {"prompt": "base"},
        matrix_axes=matrix_axes({"field": "prompt", "values": ["skip", "A", "B", "C"]}),
        iterations=7,
        max_concurrency=1,
    )
    first = path.parent / "output/c1-v1-1"
    first.mkdir(parents=True)
    (first / "robot_c1_v1-1-1.png").write_bytes(b"old")
    registry = ProviderRegistry()
    registry.register(ExampleProvider)
    submitted = []
    active = peak = 0

    async def respond(request):
        nonlocal active, peak
        if request.method == "GET":
            return httpx.Response(400, json={"error": {"message": "poll synthetic-key"}})
        prompt = json.loads(request.content)["prompt"]
        submitted.append(prompt)
        active += 1
        peak = max(peak, active)
        await asyncio.sleep(0)
        active -= 1
        if failure and prompt == "A":
            return httpx.Response(400, json={"error": {"message": "create synthetic-key"}})
        if failure and prompt == "B":
            return httpx.Response(200, json={"id": "poll-id", "state": "waiting"})
        return httpx.Response(200, json=image_payload(len(submitted)))

    result = CliRunner().invoke(
        create_app(registry=registry, transport=httpx.MockTransport(respond)),
        ["example", "run", "-c", str(path), "-n", "9", "--max-concurrency", "2"],
    )
    assert result.exit_code == (1 if failure else 0), result.output
    payload = json.loads(result.stdout)
    assert payload["matrix"] is True
    assert payload["status"] == ("failed" if failure else "completed")
    assert payload["skipped_cells"] == [{"cell": 1, "take": 1}]
    assert [item["cell"] for item in payload["cells"]] == [2, 3, 4]
    assert [item["coords"] for item in payload["cells"]] == [
        {"prompt": value} for value in ["A", "B", "C"]
    ]
    if failure:
        assert payload["cells"][0]["request_id"] is None
        assert payload["cells"][1]["request_id"] == "poll-id"
        assert "Cell 2" in result.stderr and "Cell 3" in result.stderr
    else:
        assert [item["takes"][0]["take"] for item in payload["cells"]] == [1, 1, 1]
    assert payload["cells"][2]["takes"][0]["batches"]
    assert "synthetic-key" not in result.stdout + result.stderr
    assert submitted == ["A", "B", "C"]
    assert peak == 2


@pytest.mark.req("SP-GEVANNI-44")
@pytest.mark.req("SP-GEVANNI-45")
def test_generic_output_uses_unprefixed_child_name_even_when_slug_looks_like_entry(tmp_path):
    """Only the output parent folder determines whether child JSON names use an entry ID."""
    root = tmp_path / "generic/output"
    job = matrix_job({"field": "prompt", "values": ["A"]})

    async def exercise():
        async with example_session(
            lambda request: httpx.Response(200, json=image_payload(1)), MatrixProvider
        ) as session:
            result = await session.run_matrix(
                job, output=Output(output_dir=root, slug="G-0042_demo")
            )
        assert result.cells[0].result.artifacts[0].file_path.name == "G-0042_demo_c1_v1-1-1.png"
        assert (root / "c1-v1-1/c1-v1-1-job.json").is_file()
        assert not (root / "c1-v1-1/G-0042_c1-v1-1-job.json").exists()

    asyncio.run(exercise())
