"""Stable task values and JSON input spelling, independent of saved folders."""

import json

import pytest
from test_task_queue import TaskProvider, job

from gevanni.core import JobValidationError
from gevanni.server import GenerationUnit, Job, Session


@pytest.mark.req("SP-GEVANNI-102")
@pytest.mark.req("SP-GEVANNI-74")
def test_task_json_can_restore_explicit_execution_context_without_persisting_secret(tmp_path):
    """The caller may supply a missing secret; serialization never makes it persistent."""
    unit = Session(TaskProvider).expand(Job.from_mapping(job(), base_dir=tmp_path)).units[0]
    content = unit.to_json(secrets={"Bird"})
    with pytest.raises(JobValidationError):
        GenerationUnit.from_json(content, base_dir=tmp_path)
    restored = GenerationUnit.from_json(
        content, base_dir=tmp_path, context={"parameters": {"prompt": "Bird"}}
    )
    assert restored.job.parameters == unit.job.parameters
    assert restored.number == 1
    assert "Bird" not in restored.to_json()


@pytest.mark.req("SP-GEVANNI-102")
@pytest.mark.req("SP-GEVANNI-43")
def test_json_round_trip_reuses_fixed_parameters_and_seeds(tmp_path):
    """Restoring a task never expands it or draws a new automatic seed."""
    units = (
        Session(TaskProvider).expand(Job.from_mapping(job(iterations=3), base_dir=tmp_path)).units
    )
    restored = [GenerationUnit.from_json(u.to_json(), base_dir=tmp_path) for u in units]
    assert [u.job.parameters for u in restored] == [u.job.parameters for u in units]
    assert [u.number for u in restored] == [1, 2, 3]
    assert len({u.job.parameters["seed"] for u in restored}) == 3
    assert all("output" not in json.loads(u.to_json()) for u in restored)
