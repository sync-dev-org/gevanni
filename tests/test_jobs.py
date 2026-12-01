import json
from pathlib import Path

import pytest
from pydantic import ValidationError


@pytest.mark.req("SP-GEVANNI-4")
@pytest.mark.req("SP-GEVANNI-38")
@pytest.mark.parametrize("suffix", [".yaml", ".yml"])
@pytest.mark.parametrize("content", [b"{}", b"\xff"])
def test_legacy_job_extensions_request_json_before_reading(tmp_path, suffix, content):
    """Legacy job files request JSON even when their contents cannot be decoded."""
    from gevanni.core import JobValidationError
    from gevanni.server.schema import load_job

    path = tmp_path / f"job{suffix}"
    path.write_bytes(content)
    with pytest.raises(JobValidationError) as caught:
        load_job(path)
    assert any("Use a JSON job file" in issue.message for issue in caught.value.issues)

    from typer.testing import CliRunner

    from gevanni.cli import create_app

    outcome = CliRunner().invoke(create_app(), ["gemini", "validate", "-c", str(path)])
    assert outcome.exit_code == 1
    assert "Use a JSON job file" in outcome.stderr


@pytest.mark.req("SP-GEVANNI-4")
@pytest.mark.req("SP-GEVANNI-25")
@pytest.mark.parametrize(
    "content",
    [
        "app_id: sample\nparameters: {}\noutput_dir: out\nslug: sample\n",
        '{"app_id": "sample", "parameters": {}, "output_dir": "out", "slug": "sample",}',
        *[
            '{"app_id": "sample", "parameters": {"number": '
            + literal
            + '}, "output_dir": "out", "slug": "sample"}'
            for literal in ("NaN", "Infinity", "-Infinity")
        ],
    ],
)
def test_non_json_syntax_is_rejected_before_processing(tmp_path, content):
    """A job with invalid JSON syntax cannot silently send different parameter values."""
    from gevanni.core import JobValidationError
    from gevanni.server.schema import load_job

    path = tmp_path / "job.json"
    path.write_text(content)
    with pytest.raises(JobValidationError):
        load_job(path)
    assert not (tmp_path / "out").exists()


@pytest.mark.req("SP-GEVANNI-25")
def test_job_resolves_output_from_json_directory_and_defaults_version(tmp_path, monkeypatch):
    """A common job resolves its output against the job directory and defaults version to one."""
    from gevanni.server.schema import load_job

    path = tmp_path / "jobs" / "job.json"
    path.parent.mkdir()
    path.write_text(
        json.dumps(
            {
                "app_id": "sample",
                "parameters": {"count": 2},
                "output_dir": "../output",
                "slug": "sample",
            }
        )
    )
    original_json = path.read_bytes()
    monkeypatch.chdir(tmp_path.parent)
    job = load_job(path)
    assert job.app_id == "sample"
    assert job.parameters == {"count": 2}
    assert job.output_dir == tmp_path / "output"
    assert job.base_dir == path.parent
    assert job.slug == "sample"
    assert job.version == 1
    assert path.read_bytes() == original_json
    assert not job.output_dir.exists()


@pytest.mark.req("SP-GEVANNI-25")
@pytest.mark.parametrize(
    "payload",
    [
        "[]",
        '{\n  "app_id": "sample",\n  "parameters": {},\n  "slug": "s"\n}\n',
        '{\n  "app_id": "sample",\n  "parameters": {},\n  "output_dir": "out"\n}\n',
        json.dumps({"app_id": "sample", "parameters": [], "output_dir": "out", "slug": "s"}),
        json.dumps(
            {"app_id": "sample", "parameters": {}, "output_dir": "out", "slug": "s", "version": 0}
        ),
        json.dumps(
            {
                "app_id": "sample",
                "parameters": {},
                "output_dir": "out",
                "slug": "s",
                "request_id": "old",
            }
        ),
        json.dumps(
            {"app_id": "sample", "parameters": {}, "output_dir": "out", "slug": "../escape"}
        ),
        json.dumps(
            {
                "app_id": "sample",
                "parameters": {},
                "output_dir": "out",
                "slug": "s",
                "version": True,
            }
        ),
    ],
)
def test_invalid_common_job_is_rejected_before_processing(tmp_path, payload):
    """Invalid common fields cannot be processed as a generation job."""
    from gevanni.server.schema import load_job

    path = tmp_path / "job.json"
    path.write_text(payload)
    with pytest.raises((ValueError, ValidationError)):
        load_job(path)
    assert not (tmp_path / "out").exists()


@pytest.mark.req("SP-GEVANNI-5")
def test_take_continues_across_versions_and_saves_multiple_outputs(tmp_path):
    """Output paths use the job slug and increment the greatest take across versions."""
    from gevanni.server.media import Media, next_take, save_media
    from gevanni.server.schema import load_job

    output = tmp_path / "output"
    output.mkdir()
    (output / "v1-2").mkdir()
    (output / "v8-7").mkdir()
    (output / "unrelated").mkdir()
    (output / "v1-99").write_text("not a directory")
    path = tmp_path / "job.json"
    path.write_text(
        json.dumps(
            {
                "app_id": "sample",
                "parameters": {},
                "output_dir": "output",
                "slug": "mascot",
                "version": 3,
            }
        )
    )
    job = load_job(path)
    assert next_take(output) == 8

    async def download(url):
        assert url == "https://cdn.test/video"
        return b"video bytes"

    import asyncio

    paths = asyncio.run(
        save_media(
            job,
            [
                Media(mime_type="image/png", data=b"image bytes"),
                Media(mime_type="video/mp4", url="https://cdn.test/video"),
            ],
            take=8,
            download=download,
        )
    )
    assert paths == [
        output / "v3-8" / "mascot_v3-8-1.png",
        output / "v3-8" / "mascot_v3-8-2.mp4",
    ]
    assert [p.read_bytes() for p in paths] == [b"image bytes", b"video bytes"]
    assert sorted(p.name for p in (output / "v3-8").iterdir()) == [p.name for p in paths]
    assert next_take(output) == 9
    assert path.is_file()
    assert Path(job.output_dir) == output
