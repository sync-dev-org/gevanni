from pathlib import Path

import pytest
from pydantic import ValidationError


@pytest.mark.req("SP-GEVANNI-25")
def test_job_resolves_output_from_yaml_directory_and_defaults_version(tmp_path, monkeypatch):
    """A common job resolves its output against the job directory and defaults version to one."""
    from gevanni.jobs import load_job

    path = tmp_path / "jobs" / "job.yaml"
    path.parent.mkdir()
    path.write_text("app_id: sample\nparameters: {count: 2}\noutput_dir: ../output\nslug: sample\n")
    monkeypatch.chdir(tmp_path.parent)
    job = load_job(path)
    assert job.app_id == "sample"
    assert job.parameters == {"count": 2}
    assert job.output_dir == tmp_path / "output"
    assert job.base_dir == path.parent
    assert job.slug == "sample"
    assert job.version == 1
    assert path.read_text().endswith("slug: sample\n")
    assert not job.output_dir.exists()


@pytest.mark.req("SP-GEVANNI-25")
@pytest.mark.parametrize(
    "payload",
    [
        "[]",
        "app_id: sample\nparameters: {}\nslug: s",
        "app_id: sample\nparameters: {}\noutput_dir: out",
        "app_id: sample\nparameters: []\noutput_dir: out\nslug: s",
        "app_id: sample\nparameters: {}\noutput_dir: out\nslug: s\nversion: 0",
        "app_id: sample\nparameters: {}\noutput_dir: out\nslug: s\nrequest_id: old",
        "app_id: sample\nparameters: {}\noutput_dir: out\nslug: ../escape",
        "app_id: sample\nparameters: {}\noutput_dir: out\nslug: s\nversion: true",
    ],
)
def test_invalid_common_job_is_rejected_before_processing(tmp_path, payload):
    """Invalid common fields cannot be processed as a generation job."""
    from gevanni.jobs import load_job

    path = tmp_path / "job.yaml"
    path.write_text(payload)
    with pytest.raises((ValueError, ValidationError)):
        load_job(path)
    assert not (tmp_path / "out").exists()


@pytest.mark.req("SP-GEVANNI-5")
def test_take_continues_across_versions_and_saves_multiple_outputs(tmp_path):
    """Output paths use the job slug and increment the greatest take across versions."""
    from gevanni.jobs import load_job
    from gevanni.media import Media, next_take, save_media

    output = tmp_path / "output"
    output.mkdir()
    (output / "v1-2").mkdir()
    (output / "v8-7").mkdir()
    (output / "unrelated").mkdir()
    (output / "v1-99").write_text("not a directory")
    path = tmp_path / "job.yaml"
    path.write_text(
        "app_id: sample\nparameters: {}\noutput_dir: output\nslug: mascot\nversion: 3\n"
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
