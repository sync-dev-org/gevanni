import asyncio
import json

import httpx
import pytest
from provider_example import ExampleProvider
from ruamel.yaml import YAML
from test_iterations import example_session, image_payload
from test_matrix import MatrixProvider, matrix_axes, matrix_job
from typer.testing import CliRunner

from gevanni import GenerationBatchError, Output
from gevanni.cli import create_app
from gevanni.jobs import StoredJob
from gevanni.providers import ProviderRegistry


async def expect_waiting(task):
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(asyncio.shield(task), timeout=0.02)


@pytest.fixture
def g_entry_alias_outputs(tmp_path):
    root = tmp_path / "stored"
    root.mkdir()
    outputs = []
    for name in ("first", "second"):
        alias = tmp_path / f"G-0001_{name}" / "output"
        alias.parent.mkdir()
        alias.symlink_to(root, target_is_directory=True)
        outputs.append(Output(output_dir=alias, slug=name))
    return outputs


@pytest.mark.req("SP-GEVANNI-44")
@pytest.mark.req("SP-GEVANNI-45")
def test_g_entry_alias_uses_the_next_take_after_all_cells_succeed(g_entry_alias_outputs):
    """Changing a G-entry alias advances the take while retaining each call's saved names."""
    first_output, second_output = g_entry_alias_outputs
    job = matrix_job({"field": "prompt", "values": ["A", "B"]}, max_concurrency=1)
    submitted = []

    def respond(request):
        submitted.append(json.loads(request.content)["prompt"])
        return httpx.Response(200, json=image_payload(len(submitted)))

    async def exercise():
        async with example_session(respond, MatrixProvider) as session:
            first = await session.run_matrix(job, output=first_output)
            second = await session.run_matrix(job, output=second_output)
        for take, (output, result) in enumerate(
            [(first_output, first), (second_output, second)], start=1
        ):
            assert result.skipped_cells == ()
            assert [item.result.take for item in result.cells] == [take, take]
            for item in result.cells:
                path = item.result.artifacts[0].file_path
                assert path == (
                    output.output_dir
                    / f"c{item.cell}-v1-{take}"
                    / f"{output.output_dir.parent.name}_c{item.cell}_v1-{take}-1.png"
                )
                assert path.read_bytes() == f"image {(take - 1) * 2 + item.cell}".encode()
        assert submitted == ["A", "B", "A", "B"]
        assert len(list(first_output.output_dir.rglob("*.png"))) == 4

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-44")
@pytest.mark.req("SP-GEVANNI-45")
def test_g_entry_alias_resumes_only_failed_cells_before_the_next_take(g_entry_alias_outputs):
    """Aliases share completed cells, including a take whose cells were saved under both names."""
    first_output, second_output = g_entry_alias_outputs
    job = matrix_job({"field": "prompt", "values": ["A", "B"]}, max_concurrency=1)
    submitted = []

    def respond(request):
        submitted.append(json.loads(request.content)["prompt"])
        if len(submitted) == 2:
            return httpx.Response(400, json={"error": {"message": "invalid B"}})
        return httpx.Response(200, json=image_payload(len(submitted)))

    async def exercise():
        async with example_session(respond, MatrixProvider) as session:
            with pytest.raises(GenerationBatchError) as caught:
                await session.run_matrix(job, output=first_output)
            saved = caught.value.results[0].artifacts[0].file_path
            assert caught.value.results[1] is None
            resumed = await session.run_matrix(job, output=second_output)
            assert [(item.cell, item.take) for item in resumed.skipped_cells] == [(1, 1)]
            assert [(item.cell, item.result.take) for item in resumed.cells] == [(2, 1)]
            assert submitted == ["A", "B", "B"]
            assert saved.read_bytes() == b"image 1"
            completed = resumed.cells[0].result.artifacts[0].file_path
            assert completed.name == "G-0001_second_c2_v1-1-1.png"
            assert completed.read_bytes() == b"image 3"

            next_result = await session.run_matrix(job, output=first_output)
        assert next_result.skipped_cells == ()
        assert [item.result.take for item in next_result.cells] == [2, 2]
        assert submitted == ["A", "B", "B", "A", "B"]
        assert saved.read_bytes() == b"image 1"
        assert completed.read_bytes() == b"image 3"
        assert len(list(first_output.output_dir.rglob("*.png"))) == 4

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-36")
@pytest.mark.req("SP-GEVANNI-44")
@pytest.mark.parametrize("shared_session", [False, True])
def test_overlapping_matrices_preserve_both_takes_across_output_aliases(tmp_path, shared_session):
    """Calls sharing a real output folder serialize across aliases, slugs and sessions."""
    root = tmp_path / "output"
    root.mkdir()
    alias = tmp_path / "alias"
    alias.symlink_to(root, target_is_directory=True)
    submitted = []

    class OtherProvider(MatrixProvider):
        name = "other"

    async def exercise():
        first_started = asyncio.Event()
        release_first = asyncio.Event()

        async def respond(request):
            prompt = json.loads(request.content)["prompt"]
            submitted.append(prompt)
            number = len(submitted)
            if prompt.startswith("first"):
                if len(submitted) == 2:
                    first_started.set()
                await release_first.wait()
            return httpx.Response(200, json=image_payload(number))

        first_job = matrix_job({"field": "prompt", "values": ["first-A", "first-B"]})
        second_job = matrix_job({"field": "prompt", "values": ["second-A", "second-B"]})
        async with (
            example_session(respond, MatrixProvider) as first_session,
            example_session(respond, OtherProvider) as other_session,
        ):
            second_session = first_session if shared_session else other_session
            first = asyncio.create_task(
                first_session.run_matrix(first_job, output=Output(output_dir=root, slug="first"))
            )
            await asyncio.wait_for(first_started.wait(), timeout=2)
            second = asyncio.create_task(
                second_session.run_matrix(
                    second_job, output=Output(output_dir=alias, slug="second")
                )
            )
            try:
                await expect_waiting(second)
                assert submitted == ["first-A", "first-B"]
            finally:
                release_first.set()
                results = await asyncio.wait_for(
                    asyncio.gather(first, second, return_exceptions=True), timeout=2
                )
        for take, result in enumerate(results, start=1):
            assert not isinstance(result, BaseException)
            assert result.skipped_cells == ()
            assert [item.result.take for item in result.cells] == [take, take]
        paths = sorted(root.rglob("*.png"))
        assert len(paths) == 4
        assert {path.read_bytes() for path in paths} == {f"image {n}".encode() for n in range(1, 5)}
        assert {path.parent.name for path in paths} == {"c1-v1-1", "c2-v1-1", "c1-v1-2", "c2-v1-2"}

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-36")
@pytest.mark.req("SP-GEVANNI-44")
def test_queued_matrix_resumes_the_first_calls_failed_cells_in_the_same_take(tmp_path):
    """A queued call skips the first call's saved cells and retries only its failed cells."""
    submitted = []
    output = Output(output_dir=tmp_path / "output", slug="image")
    job = matrix_job({"field": "prompt", "values": ["A", "B"]}, max_concurrency=1)

    async def exercise():
        started = asyncio.Event()
        release = asyncio.Event()
        failed_once = False

        async def respond(request):
            nonlocal failed_once
            prompt = json.loads(request.content)["prompt"]
            submitted.append(prompt)
            if len(submitted) == 1:
                started.set()
                await release.wait()
            if prompt == "B" and not failed_once:
                failed_once = True
                return httpx.Response(400, json={"error": {"message": "invalid B"}})
            return httpx.Response(200, json=image_payload(len(submitted)))

        async with example_session(respond, MatrixProvider) as session:
            first = asyncio.create_task(session.run_matrix(job, output=output))
            await asyncio.wait_for(started.wait(), timeout=2)
            second = asyncio.create_task(session.run_matrix(job, output=output))
            try:
                await expect_waiting(second)
                assert submitted == ["A"]
            finally:
                release.set()
                results = await asyncio.wait_for(
                    asyncio.gather(first, second, return_exceptions=True), timeout=2
                )
        assert isinstance(results[0], GenerationBatchError)
        assert results[0].results[0].status == "completed"
        assert results[0].results[1] is None
        resumed = results[1]
        assert [(item.cell, item.take) for item in resumed.skipped_cells] == [(1, 1)]
        assert [(item.cell, item.result.take) for item in resumed.cells] == [(2, 1)]
        assert submitted == ["A", "B", "B"]
        assert len(list(output.output_dir.rglob("*.png"))) == 2

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-36")
@pytest.mark.req("SP-GEVANNI-44")
@pytest.mark.parametrize("scope", ["destination", "version", "memory"])
def test_independent_matrix_outputs_continue_while_another_call_waits(tmp_path, scope):
    """Another output folder, version or in-memory call proceeds while a saved call is blocked."""
    root = tmp_path / "output"
    first_job = matrix_job({"field": "prompt", "values": ["held"]})
    second_job = matrix_job({"field": "prompt", "values": ["free"]})
    output = (
        None
        if scope == "memory"
        else Output(
            output_dir=tmp_path / "other" if scope == "destination" else root,
            version=2 if scope == "version" else 1,
            slug="image",
        )
    )

    async def exercise():
        started = asyncio.Event()
        release = asyncio.Event()

        async def respond(request):
            prompt = json.loads(request.content)["prompt"]
            if prompt == "held":
                started.set()
                await release.wait()
            return httpx.Response(200, json=image_payload(prompt))

        async with example_session(respond, MatrixProvider) as session:
            first = asyncio.create_task(
                session.run_matrix(first_job, output=Output(output_dir=root, slug="image"))
            )
            await asyncio.wait_for(started.wait(), timeout=2)
            try:
                free = await asyncio.wait_for(
                    session.run_matrix(second_job, output=output), timeout=2
                )
                if output is None:
                    assert free.cells[0].result.artifacts[0].data == b"image free"
                else:
                    assert free.cells[0].result.artifacts[0].file_path.is_file()
                assert not first.done()
            finally:
                release.set()
                await asyncio.wait_for(first, timeout=2)

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-36")
@pytest.mark.req("SP-GEVANNI-44")
def test_cancelled_matrix_drains_downloads_before_releasing_its_output(tmp_path):
    """Cancellation waits for active download cleanup before the queued matrix resumes."""
    output = Output(output_dir=tmp_path / "output", slug="image")
    job = matrix_job({"field": "prompt", "values": ["A"]})
    submitted = []

    async def exercise():
        downloading = asyncio.Event()
        cleanup_started = asyncio.Event()
        release_cleanup = asyncio.Event()
        never = asyncio.Event()

        async def respond(request):
            if request.method == "GET":
                downloading.set()
                try:
                    await never.wait()
                finally:
                    cleanup_started.set()
                    await release_cleanup.wait()
                return httpx.Response(200, content=b"unused")
            submitted.append(request)
            if len(submitted) == 1:
                return httpx.Response(
                    200,
                    json={
                        "id": "first",
                        "state": "ready",
                        "images": [{"url": "https://cdn.test/first.png"}],
                    },
                )
            return httpx.Response(200, json=image_payload(2))

        async with example_session(respond, MatrixProvider) as session:
            first = asyncio.create_task(session.run_matrix(job, output=output))
            await asyncio.wait_for(downloading.wait(), timeout=2)
            second = asyncio.create_task(session.run_matrix(job, output=output))
            try:
                await expect_waiting(second)
                first.cancel()
                await asyncio.wait_for(cleanup_started.wait(), timeout=2)
                await expect_waiting(second)
                assert len(submitted) == 1
            finally:
                release_cleanup.set()
                if not cleanup_started.is_set():
                    first.cancel()
                results = await asyncio.wait_for(
                    asyncio.gather(first, second, return_exceptions=True), timeout=2
                )
        assert isinstance(results[0], asyncio.CancelledError)
        assert [(item.cell, item.result.take) for item in results[1].cells] == [(1, 1)]
        assert results[1].skipped_cells == ()
        assert results[1].cells[0].result.artifacts[0].file_path.read_bytes() == b"image 2"
        assert len(submitted) == 2

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-36")
def test_cancelling_a_matrix_waiter_keeps_the_active_call_protected(tmp_path):
    """Cancelling a waiting call leaves the active call protected and later calls can finish."""
    output = Output(output_dir=tmp_path / "output", slug="image")
    job = matrix_job({"field": "prompt", "values": ["A"]})
    submitted = []

    async def exercise():
        started = asyncio.Event()
        release = asyncio.Event()

        async def respond(request):
            submitted.append(request)
            number = len(submitted)
            if number == 1:
                started.set()
                await release.wait()
            return httpx.Response(200, json=image_payload(number))

        async with example_session(respond, MatrixProvider) as session:
            first = asyncio.create_task(session.run_matrix(job, output=output))
            await asyncio.wait_for(started.wait(), timeout=2)
            waiter = asyncio.create_task(session.run_matrix(job, output=output))
            successor = None
            try:
                await expect_waiting(waiter)
                waiter.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await waiter
                successor = asyncio.create_task(session.run_matrix(job, output=output))
                await expect_waiting(successor)
                assert len(submitted) == 1
            finally:
                release.set()
                results = await asyncio.wait_for(
                    asyncio.gather(
                        first,
                        waiter,
                        *([successor] if successor is not None else []),
                        return_exceptions=True,
                    ),
                    timeout=2,
                )
        assert results[0].cells[0].result.take == 1
        assert results[2].cells[0].result.take == 2
        assert len(list(output.output_dir.rglob("*.png"))) == 2

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-44")
@pytest.mark.req("SP-GEVANNI-45")
@pytest.mark.req("SP-GEVANNI-50")
@pytest.mark.parametrize("parent", ["generic", "G-0042_demo"])
@pytest.mark.parametrize(
    ("relative", "completed"),
    [
        (".DS_Store", False),
        ("run.log", False),
        ("memo.txt", False),
        ("unrelated.external.yaml", False),
        ("c1-v1-1-job.yaml", False),
        ("image_c2_v1-1-1.png", False),
        ("image_c1_v2-1-1.png", False),
        ("image_c1_v1-2.external.yaml", False),
        ("notes/image_v1-1-1.png", False),
        ("v1-1/unrelated.external.yaml", False),
        ("image_c1_v1-1-1.png", True),
        ("image_c1_v1-1-1.tar.gz", True),
        ("image_c1_v1-1.external.yaml", True),
        ("v1-1/image_v1-1-1.png", True),
        ("v1-2/image_v1-2.external.yaml", True),
    ],
)
def test_matrix_resume_uses_only_artifacts_in_their_generated_locations(
    tmp_path, relative, completed, parent
):
    """Resume accepts generated media and receipts from matrix and child runs."""
    root = tmp_path / parent / "output"
    evidence = root / "c1-v1-1" / relative
    evidence.parent.mkdir(parents=True)
    evidence.write_bytes(b"opaque evidence")
    job = matrix_job({"field": "prompt", "values": ["A", "B"]})
    submitted = []

    def respond(request):
        submitted.append(json.loads(request.content)["prompt"])
        return httpx.Response(200, json=image_payload(len(submitted)))

    async def exercise():
        async with example_session(respond, MatrixProvider) as session:
            result = await session.run_matrix(job, output=Output(output_dir=root, slug="image"))
        assert [(item.cell, item.take) for item in result.skipped_cells] == (
            [(1, 1)] if completed else []
        )
        assert [item.result.take for item in result.cells] == ([1] if completed else [1, 1])
        assert submitted == (["B"] if completed else ["A", "B"])
        if not relative.endswith("-job.yaml"):
            assert evidence.read_bytes() == b"opaque evidence"

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-44")
@pytest.mark.parametrize("parent", ["generic", "G-0042_demo"])
def test_child_job_output_alone_proves_completion_when_the_matrix_resumes(tmp_path, parent):
    """A standalone child run completes its original cell while another cell remains pending."""
    root = tmp_path / parent / "output"
    folder = root / "c1-v1-1"
    folder.mkdir(parents=True)
    prefix = "G-0042_" if parent.startswith("G-") else ""
    path = folder / f"{prefix}c1-v1-1-job.yaml"
    with path.open("w") as file:
        YAML(typ="safe").dump(
            {
                "app_id": "example-image",
                "parameters": {"prompt": "A"},
                "iterations": 1,
                "output_dir": str(folder),
                "slug": "image",
                "version": 1,
            },
            file,
        )
    submitted = []

    def respond(request):
        submitted.append(json.loads(request.content)["prompt"])
        return httpx.Response(200, json=image_payload(len(submitted)))

    async def exercise():
        async with example_session(respond, MatrixProvider) as session:
            child = await session.run(StoredJob.from_yaml(path))
            assert child.artifacts[0].file_path == folder / "v1-1/image_v1-1-1.png"
            result = await session.run_matrix(
                matrix_job({"field": "prompt", "values": ["A", "B"]}),
                output=Output(output_dir=root, slug="image"),
            )
        assert [(item.cell, item.take) for item in result.skipped_cells] == [(1, 1)]
        assert [(item.cell, item.result.take) for item in result.cells] == [(2, 1)]
        assert submitted == ["A", "B"]

    asyncio.run(exercise())


class ConnectionProvider(ExampleProvider):
    config_type = None

    @classmethod
    def connection(cls):
        raise ValueError("Example connection settings are required")


@pytest.mark.req("SP-GEVANNI-35")
@pytest.mark.req("SP-GEVANNI-44")
@pytest.mark.parametrize("provider", [ExampleProvider, ConnectionProvider])
def test_cli_matrix_reports_every_invalid_cell_before_loading_credentials(
    write_job, monkeypatch, provider
):
    """Matrix input errors are reported for all cells before credentials or connection settings."""
    monkeypatch.delenv("EXAMPLE_API_KEY", raising=False)
    path = write_job(
        "example-image",
        {"prompt": "base"},
        matrix_axes=matrix_axes({"field": "prompt", "values": ["invalid:A", "B", "invalid:C"]}),
    )
    registry = ProviderRegistry()
    registry.register(provider)
    calls = []

    def respond(request):
        calls.append(request)
        return httpx.Response(500)

    result = CliRunner().invoke(
        create_app(registry=registry, transport=httpx.MockTransport(respond)),
        ["example", "run", "-c", str(path), "-n", "5", "--max-concurrency", "1"],
    )
    assert result.exit_code == 1
    assert "cells.1.prompt" in result.stderr and "cells.3.prompt" in result.stderr
    assert "invalid:A" in result.stderr and "invalid:C" in result.stderr
    assert "EXAMPLE_API_KEY" not in result.stderr and "connection settings" not in result.stderr
    assert not (path.parent / "output").exists()
    assert calls == []


@pytest.mark.req("SP-GEVANNI-35")
def test_non_matrix_run_preserves_credential_diagnostics_before_invalid_job_input(
    write_job, monkeypatch
):
    """A non-matrix run keeps its credential diagnostic ahead of malformed job fields."""
    monkeypatch.delenv("EXAMPLE_API_KEY", raising=False)
    path = write_job("example-image", [])
    registry = ProviderRegistry()
    registry.register(ExampleProvider)
    result = CliRunner().invoke(create_app(registry=registry), ["example", "run", "-c", str(path)])
    assert result.exit_code == 1
    assert "EXAMPLE_API_KEY" in result.stderr
    assert "parameters" not in result.stderr
