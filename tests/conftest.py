import base64
import json
import mimetypes
import os
import stat
from pathlib import Path
from types import SimpleNamespace

import pytest
from cli_fixtures import create_cli as create_cli
from server_fixtures import cli_service as cli_service


@pytest.fixture(scope="session")
def empty_gcloud_config(tmp_path_factory):
    return tmp_path_factory.mktemp("gcloud")


@pytest.fixture(autouse=True)
def isolated_google_adc(empty_gcloud_config, monkeypatch):
    """Keep every test away from the Google credentials of whoever runs it."""
    monkeypatch.setenv("CLOUDSDK_CONFIG", str(empty_gcloud_config))
    monkeypatch.delenv("GOOGLE_APPLICATION_CREDENTIALS", raising=False)


@pytest.fixture
def remove_read_permission(request):
    """Remove a path's permissions for the test and restore its original mode afterward."""

    def remove(path):
        if os.name != "posix":
            pytest.skip("This test requires POSIX file permissions")
        original_mode = stat.S_IMODE(path.stat().st_mode)
        path.chmod(0o000)
        request.addfinalizer(lambda: path.chmod(original_mode))
        try:
            with path.open("rb"):
                pass
        except PermissionError:
            return
        except IsADirectoryError:
            pass
        pytest.skip("This process can open files with mode 000")

    return remove


@pytest.fixture
def topaz_express_job():
    """A video job that needs no local file or upload."""
    return {
        "app_id": "topaz/proteus/express",
        "parameters": {
            "source_container": "mp4",
            "source_external": {"presigned_url": "https://source.test/in?signature=sample"},
            "output_width": 64,
            "output_height": 48,
            "output_frame_rate": 24,
        },
    }


@pytest.fixture
def renamed_topaz_provider():
    """Provide the Topaz declarations under a separate name for test scenarios."""
    from gevanni.core import default_registry

    topaz = next(provider for provider in default_registry().all() if provider.name == "topaz")

    class RegisteredProvider(topaz):
        name = "registered-video"

    return RegisteredProvider


@pytest.fixture(params=["builtin", "overridden"])
def host_mime_types(request, monkeypatch):
    """Supply host MIME tables without WebP or with conflicting file associations."""
    database = mimetypes.MimeTypes()
    if request.param == "overridden":
        for extension in (".png", ".webp", ".mp3"):
            database.add_type("application/x-host", extension)
        database.types_map_inv[True]["image/webp"] = [".host-webp"]
        database.types_map_inv[True]["audio/mpeg"] = [".host-audio"]
    monkeypatch.setattr(mimetypes, "_db", database)
    return database


@pytest.fixture
def raw_response():
    def load(name):
        return json.loads(
            (Path(__file__).parent / "fixtures" / f"{name}.json").read_text(encoding="utf-8")
        )

    return load


@pytest.fixture
def write_job(tmp_path):
    def write(app_id="gemini-nano-banana-2.1", parameters=None, **overrides):
        path = tmp_path / "job.json"
        payload = {
            "app_id": app_id,
            "parameters": {"prompt": "A friendly robot"} if parameters is None else parameters,
        }
        payload.update(overrides)
        with path.open("w", encoding="utf-8") as file:
            json.dump(payload, file, indent=2)
        return path

    return write


@pytest.fixture(params=["input-link", "job-link"])
def symlink_input_job(request, tmp_path):
    """Supply a Gemini job path and the image selected by its written paths."""
    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGNgYGAAAAAEAAH2FzhVAAAAAElFTkSuQmCC"
    )
    directory = tmp_path / "real"
    directory.mkdir()
    real_job = job_file = directory / "job.json"
    if request.param == "input-link":
        source = directory / "image"
        source.write_bytes(png)
        expected = directory / "link.png"
        expected.symlink_to(source.name)
        reference = expected.name
    else:
        reference = "./~literal/x.png"
        other = directory / reference
        other.parent.mkdir()
        other.write_bytes(b"different file")
        alias = tmp_path / "alias"
        expected = alias / reference
        expected.parent.mkdir(parents=True)
        expected.write_bytes(png)
        job_file = alias / real_job.name
        job_file.symlink_to(real_job)

    real_job.write_text(
        json.dumps(
            {
                "app_id": "gemini-nano-banana-2.1",
                "parameters": {"prompt": "Bird", "images": [reference]},
            }
        ),
        encoding="utf-8",
    )
    return job_file, expected


@pytest.fixture(
    params=[
        pytest.param(("~/x", "home/x"), id="home"),
        pytest.param(("~gevanni-test-user/x", "gevanni-test-user/x"), id="named-home"),
        pytest.param(("~gevanni-missing-user/x", None), id="unknown-user"),
        pytest.param(("./~gevanni-literal/x", "job/~gevanni-literal/x"), id="explicit-relative"),
        pytest.param(("dir/~gevanni-literal", "job/dir/~gevanni-literal"), id="nested-tilde"),
        pytest.param(("~gevanni-literal/x", None), id="unknown-user-with-relative-file"),
    ]
)
def local_path_case(request, tmp_path, monkeypatch):
    """Create distinct files with the same relative and home spellings."""
    reference, relative = request.param
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    if os.name == "nt":
        monkeypatch.setenv("USERPROFILE", str(home))
        monkeypatch.setenv("USERNAME", "home" if relative == "gevanni-test-user/x" else "current")
    else:
        import pwd

        def getpwnam(user):
            if user != "gevanni-test-user":
                raise KeyError(user)
            return SimpleNamespace(pw_dir=str(tmp_path / user))

        monkeypatch.setattr(pwd, "getpwnam", getpwnam)

    def create(suffix=".png"):
        for file in (
            "home/x",
            "gevanni-test-user/x",
            "job/~gevanni-literal/x",
            "job/dir/~gevanni-literal",
        ):
            path = tmp_path / f"{file}{suffix}"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(file.encode())
        expected = tmp_path / f"{relative}{suffix}" if relative else None
        return reference + suffix, expected, tmp_path / "job"

    return create


@pytest.fixture(
    params=[
        ("gemini", "gemini-nano-banana-2.1", ("images", 1), ".png"),
        ("vertex-ai", "gemini-nano-banana-2.1", ("images", 1), ".png"),
        ("gemini", "lyria-3-pro-preview", ("images", 1), ".png"),
        ("vertex-ai", "lyria-3-pro-preview", ("images", 1), ".png"),
        ("openai", "gpt-image-2/edit", ("image",), ".png"),
        ("openai", "gpt-image-2/edit", ("image", 1), ".png"),
        ("litellm", "gemini-nano-banana-2.1/edit", ("image",), ".png"),
        ("litellm", "gemini-nano-banana-2.1/edit", ("image", 1), ".png"),
        ("fal", "alibaba/qwen-image-3/edit", ("image_urls", 1), ".png"),
        ("fal", "kling/v4/flash/reference-to-video", ("elements", 0, "frontal_image_url"), ".png"),
        ("higgs", "xai/grok-imagine-image-2.0", ("image_urls", 1), ".png"),
        ("topaz", "topaz/bloom-2", ("source_path",), ".png"),
        ("topaz", "topaz/proteus", ("source_path",), ".mp4"),
        ("topaz", "topaz/proteus/express", ("source_path",), ".mp4"),
        ("gemini", "gemini-nano-banana-2.1", ("videos", 1), ".mp4"),
        ("vertex-ai", "gemini-nano-banana-2.1", ("documents", 1), ".pdf"),
        ("openai", "gpt-transcribe", ("file",), ".mp3"),
    ],
    ids=lambda case: f"{case[0]}-{case[1]}-{'.'.join(map(str, case[2]))}",
)
def local_path_job(request, local_path_case):
    """Put the same path cases into the job fields that declare local inputs."""
    provider, app_id, location, suffix = request.param
    reference, expected, directory = local_path_case(suffix)
    field = location[0]
    if len(location) == 3:
        assert location[1] == 0
        parameters = {field: [{location[2]: reference}]}
    elif len(location) == 2:
        assert location[1] == 1
        first = directory / f"first{suffix}"
        first.write_bytes(b"first")
        parameters = {field: [first.name, reference]}
    else:
        parameters = {field: reference}
    if field not in {"source_path", "file"}:
        parameters["prompt"] = "Bird"
    if field == "source_path" and suffix == ".mp4":
        parameters.update(
            source_container="mp4",
            source_size=1024,
            duration=1,
            frame_count=24,
            frame_rate=24,
            input_width=32,
            input_height=24,
            output_width=64,
            output_height=48,
        )
    label = "".join(
        f"[{part}]" if isinstance(part, int) else f".{part}" for part in location
    ).removeprefix(".")
    return (
        provider,
        {"app_id": app_id, "parameters": parameters},
        directory,
        location,
        label,
        expected,
    )
