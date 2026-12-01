import asyncio
import json

import httpx
import pytest
from test_iterations import SeedProvider, example_session, image_payload
from test_matrix import MatrixProvider, matrix_job

from gevanni.core import JobValidationError
from gevanni.server import Job, Output, Session


@pytest.mark.req("SP-GEVANNI-102")
@pytest.mark.parametrize("seed", [None, 0, 51])
def test_expanded_units_keep_seed_and_position_after_json_round_trip(tmp_path, seed):
    """A unit keeps its assigned seed, original position and in-memory output after reload."""
    from gevanni.server import GenerationUnit

    sent = []
    events = []

    def respond(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200, json=image_payload(len(sent)))

    async def exercise():
        parameters = {"prompt": "Bird"}
        if seed is not None:
            parameters["noise_seed"] = seed
        async with example_session(respond, SeedProvider) as session:
            plan = session.expand(Job(app_id="example-image", parameters=parameters, iterations=3))
            async with plan as units:
                assigned = [u.parameters.noise_seed for u in units]
                assert len(set(assigned)) == (3 if seed is None else 1)
                if seed is not None:
                    assert assigned == [seed] * 3
                loaded = [GenerationUnit.from_json(u.to_json(), base_dir=tmp_path) for u in units]
                results = [await session.run_unit(u, on_event=events.append) for u in loaded]
        assert [(r.iteration, r.cell) for r in results] == [(1, None), (2, None), (3, None)]
        assert [r.metadata["seed"] for r in results] == assigned
        assert [p["noise_seed"] for p in sent] == assigned
        assert [r.artifacts[0].data for r in results] == [b"image 1", b"image 2", b"image 3"]
        assert [(e.iteration, e.cell) for e in events if e.kind == "finished"] == [
            (1, None),
            (2, None),
            (3, None),
        ]
        assert list(tmp_path.iterdir()) == []

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-102")
def test_expansion_validates_every_cell_before_allocating_output_or_sending(tmp_path):
    """A bad final Cartesian cell prevents any output allocation or provider request."""
    job = matrix_job(
        {"field": "prompt", "values": ["A", "B"]},
        {"field": "width", "values": [1, 2, -1]},
    )
    session = Session(MatrixProvider)
    with pytest.raises(JobValidationError):
        session.expand(job, output=Output(output_dir=tmp_path / "out", slug="bird"))
    assert list(tmp_path.iterdir()) == []


@pytest.mark.req("SP-GEVANNI-102")
def test_single_matrix_units_share_take_and_keep_cell_notifications(tmp_path):
    """Individually executed cells retain their shared layout and original cell identity."""
    requests = []
    events = []

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json=image_payload(len(requests)))

    async def exercise():
        async with (
            example_session(respond, MatrixProvider) as session,
            session.expand(
                matrix_job({"field": "prompt", "values": ["A", "B"]}),
                output=Output(output_dir=tmp_path / "output", slug="bird"),
            ) as units,
        ):
            results = await asyncio.gather(
                *(session.run_unit(u, on_event=events.append) for u in units)
            )
        assert [(r.iteration, r.cell) for r in results] == [(None, 1), (None, 2)]
        assert [r.take for r in results] == [1, 1]
        assert {r.artifacts[0].file_path.parent.name for r in results} == {"c1-v1-1", "c2-v1-1"}
        assert sorted((e.iteration or 0, e.cell) for e in events if e.kind == "finished") == [
            (0, 1),
            (0, 2),
        ]

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-102")
def test_unit_json_keeps_defaults_and_paths_and_can_restore_execution_secrets(tmp_path):
    """Reload keeps written paths, settled defaults and caller-supplied credentials."""
    from provider_example import ExampleConfig
    from test_matrix import MatrixModel

    from gevanni.core.providers.topaz.models import ExternalStorage
    from gevanni.server import GenerationUnit

    class ContextModel(MatrixModel):
        destination_external: ExternalStorage

    class ContextProvider(MatrixProvider):
        models = {ContextModel.app_id: ContextModel}

    input_root, output_root = tmp_path / "input", tmp_path / "destination"
    input_root.mkdir()
    output_root.mkdir()
    (input_root / "frame:one.png").write_bytes(b"input")
    parameters = {
        "prompt": "Bird",
        "images": ["frame:one.png"],
        "destination_external": {"presigned_url": "https://storage.test/video?secret=private"},
    }
    seen = []

    def respond(request):
        seen.append(json.loads(request.content))
        return httpx.Response(200, json=image_payload(1))

    async def exercise():
        async with Session(
            ContextProvider,
            config=ExampleConfig(api_key="synthetic-key", base_url="https://example.test"),
            transport=httpx.MockTransport(respond),
        ) as session:
            plan = session.expand(
                Job.from_mapping(
                    {"app_id": "example-image", "parameters": parameters}, base_dir=input_root
                ),
                output=Output.from_mapping(
                    {"output_dir": "out", "slug": "bird"}, base_dir=output_root
                ),
            )
            async with plan as units:
                content = units[0].to_json()
                assert "private" not in content
                payload = json.loads(content)
                assert payload["job"]["parameters"]["images"] == ["frame:one.png"]
                assert payload["parameters"]["width"] == 5
                assert payload["output"]["output_dir"] == "out"
                with pytest.raises(JobValidationError):
                    GenerationUnit.from_json(content, base_dir=input_root)
                loaded = GenerationUnit.from_json(
                    content,
                    base_dir=input_root,
                    output_base_dir=output_root,
                    context={"parameters": parameters},
                )
                assert "private" not in loaded.to_json()

                class ChangedDefaults(ContextModel):
                    width: int = 99

                ContextProvider.models = {ChangedDefaults.app_id: ChangedDefaults}
                result = await session.run_unit(loaded)
        assert seen[0]["width"] == 5
        assert seen[0]["images"] == [str(input_root / "frame:one.png")]
        assert seen[0]["destination_external"]["presigned_url"].endswith("secret=private")
        assert result.artifacts[0].file_path == output_root / "out/v1-1/bird_v1-1-1.png"
        assert result.artifacts[0].file_path.read_bytes() == b"image 1"

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-102")
@pytest.mark.parametrize("accepted", [False, True])
def test_unit_errors_and_notifications_retain_original_position(tmp_path, accepted):
    """A selected iteration retains its position in submission errors and accepted timeouts."""
    from gevanni.core import AcceptedInteractionError, APIError

    events = []

    def respond(request):
        if accepted:
            return httpx.Response(200, json={"id": "waiting", "state": "waiting"})
        return httpx.Response(400, json={"error": {"message": "bad request"}})

    async def exercise():
        async with example_session(respond, poll_timeout=0.005) as session:
            async with session.expand(
                Job(app_id="example-image", parameters={"prompt": "Bird"}, iterations=3)
            ) as units:
                with pytest.raises(AcceptedInteractionError if accepted else APIError) as caught:
                    await session.run_unit(units[1], on_event=events.append)
            assert (caught.value.iteration, caught.value.cell) == (2, None)
            finished = events[-1]
            assert finished.kind == "finished"
            assert (finished.iteration, finished.cell) == (2, None)
            assert (finished.error.iteration, finished.error.cell) == (2, None)
            if accepted:
                assert caught.value.request_id == "waiting"
                assert (caught.value.result.iteration, caught.value.result.cell) == (2, None)

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-63")
@pytest.mark.req("SP-GEVANNI-102")
def test_fetch_unit_waits_and_preserves_layout_position_and_existing_output(tmp_path):
    """Retrieval polls an accepted unit and rejoins its saved file without changing the take."""
    from gevanni.core import InteractionReference
    from gevanni.server import GenerationUnit
    from gevanni.server.media import _output_stem

    states = iter(["waiting", "ready", "ready"])
    events = []

    def respond(request):
        assert request.method == "GET"
        state = next(states)
        return httpx.Response(200, json={**image_payload(1), "state": state})

    async def exercise():
        async with example_session(respond) as session:
            plan = session.expand(
                Job(app_id="example-image", parameters={"prompt": "Bird"}),
                output=Output(output_dir=tmp_path / "out", slug="bird"),
            )
            async with plan as units:
                content = units[0].to_json()
            from dataclasses import replace

            loaded = replace(GenerationUnit.from_json(content, base_dir=tmp_path), take=1)
            result = await session.fetch_unit(
                loaded, InteractionReference("1"), on_event=events.append
            )
            assert result.iteration == 1
            assert result.artifacts[0].file_path == _output_stem(
                loaded.output, loaded.take
            ).with_name("bird_v1-1-1.png")
            result.artifacts[0].file_path.write_bytes(b"preserved")
            again = await session.fetch_unit(loaded, result.reference)
            assert again.artifacts[0].file_path == result.artifacts[0].file_path
            assert again.artifacts[0].file_path.read_bytes() == b"preserved"
            assert [e.kind for e in events] == ["finished"]

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-63")
@pytest.mark.req("SP-GEVANNI-47")
@pytest.mark.parametrize("wait", [False, True])
def test_fetch_unit_deadline_includes_first_status_request(tmp_path, wait):
    """A hung first recovery query times out with its retained reference and original position."""
    from gevanni.core import AcceptedInteractionError, InteractionReference

    async def respond(request):
        await asyncio.Event().wait()

    async def exercise():
        async with example_session(respond, poll_timeout=0.005) as session:
            units = session.expand(
                Job(app_id="example-image", parameters={"prompt": "Bird"}, iterations=2)
            ).units
            with pytest.raises(AcceptedInteractionError) as caught:
                await asyncio.wait_for(
                    session.fetch_unit(units[1], InteractionReference("retained"), wait=wait), 0.2
                )
            assert caught.value.request_id == "retained"
            assert (caught.value.iteration, caught.value.cell) == (2, None)
            assert "Timed out waiting for the interaction" in str(caught.value.cause)

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-47")
@pytest.mark.parametrize("operation", ["run", "fetch_unit"])
def test_poll_failure_retains_last_observed_progress(operation):
    """Polling failure retains the last known provider metadata for execution and recovery."""
    from dataclasses import replace

    from provider_example import ExampleProvider

    from gevanni.core import AcceptedInteractionError, InteractionReference

    class ProgressProvider(ExampleProvider):
        def interpret(self, payload):
            return replace(super().interpret(payload), metadata={"progress": payload["progress"]})

    reads = 0

    def respond(request):
        nonlocal reads
        if request.method == "POST":
            return httpx.Response(200, json={"id": "known", "state": "waiting", "progress": 0})
        reads += 1
        return (
            httpx.Response(200, json={"id": "known", "state": "waiting", "progress": 50})
            if reads == 1
            else httpx.Response(400)
        )

    async def exercise():
        async with example_session(respond, ProgressProvider) as session:
            job = Job(app_id="example-image", parameters={"prompt": "Bird"})
            with pytest.raises(AcceptedInteractionError) as caught:
                if operation == "run":
                    await session.run(job)
                else:
                    await session.fetch_unit(
                        session.expand(job).units[0], InteractionReference("known")
                    )
            assert caught.value.result.metadata["progress"] == 50
            assert caught.value.request_id == "known"

    asyncio.run(exercise())
