import asyncio
import base64
import json

import httpx
import pytest
from input_schema import STORED_INPUT_SCHEMA
from pydantic.json_schema import GenerateJsonSchema

from gevanni.core import (
    GeminiConfig,
    InputFile,
    Job,
    JobValidationError,
    Session,
    default_registry,
    input_mime,
)
from gevanni.core.inputs import INPUT_KIND
from gevanni.core.providers.fal import FalProvider
from gevanni.core.providers.gemini import GeminiProvider


@pytest.mark.req("SP-GEVANNI-187")
def test_core_validates_symlink_inputs_using_the_written_paths(symlink_input_job):
    """Core validates the written input name and reads from the written job directory."""
    job_file, expected = symlink_input_job
    job = Job.from_json(job_file)
    Session("gemini").validate(job)

    (entry,) = job.resolved_inputs
    assert input_mime(entry.file) == "image/png"
    assert entry.file.name == expected.name
    assert entry.file.read_bytes() == expected.read_bytes()
    assert job.base_dir == job_file.parent


@pytest.mark.req("SP-GEVANNI-106")
@pytest.mark.req("SP-GEVANNI-187")
@pytest.mark.parametrize("use_descriptor", [False, True])
def test_callers_supply_readable_inputs_without_a_storage_implementation(tmp_path, use_descriptor):
    """Core validates and reads the path while the caller owns its filename and MIME."""
    path = tmp_path / "internal-location"
    path.write_bytes(b"reference image")
    descriptor = {
        "digest": "sha256:" + "b" * 64,
        "filename": "original.png",
        "mime_type": "image/png",
    }
    source = InputFile(path, descriptor["filename"], descriptor["mime_type"])
    resolved = []

    def resolve(value):
        resolved.append(value)
        return source

    def respond(request):
        payload = json.loads(request.content)
        assert payload["input"][0]["content"][1] == {
            "type": "image",
            "mime_type": "image/png",
            "data": base64.b64encode(b"reference image").decode(),
        }
        return httpx.Response(200, json={"id": "i1", "status": "failed"})

    async def exercise():
        async with Session(
            "gemini",
            config=GeminiConfig(api_key="dummy", base_url="https://gemini.test"),
            input_resolver=resolve,
            transport=httpx.MockTransport(respond),
        ) as session:
            job = Job(
                app_id="gemini-nano-banana-2.1",
                parameters={
                    "prompt": "Draw",
                    "images": [descriptor if use_descriptor else source],
                },
            )
            assert (await session.run(job)).status == "failed"
            path.unlink()
            with pytest.raises(JobValidationError):
                session.validate(job)

    asyncio.run(exercise())
    assert resolved == ([descriptor, descriptor] if use_descriptor else [])


class _CheckFileURLInputs(GenerateJsonSchema):
    """Check each media declaration, including list items, independently of its field name."""

    def generate_inner(self, schema):
        result = super().generate_inner(schema)
        if schema.get("metadata", {}).get(INPUT_KIND) == "file_url":
            assert STORED_INPUT_SCHEMA in result.get("anyOf", ())
        return result


@pytest.mark.req("SP-GEVANNI-26")
@pytest.mark.req("SP-GEVANNI-106")
@pytest.mark.req("SP-GEVANNI-187")
@pytest.mark.req("SP-GEVANNI-64")
@pytest.mark.parametrize("provider", default_registry().all(), ids=lambda value: value.name)
def test_every_model_schema_offers_stored_inputs_alongside_local_paths(provider):
    """Every registered model advertises descriptors wherever it accepts a local file."""
    local_fields = {
        "gemini": {"images", "videos", "documents"},
        "vertex-ai": {"images", "videos", "documents"},
        "openai": {"image", "file"},
        "topaz": {"source_path"},
        "litellm": {"images", "videos", "documents", "image"},
    }
    missing = []

    def check_input(node, location):
        choices = node.get("anyOf", [node])
        if (
            any(choice.get("type") == "string" for choice in choices)
            and STORED_INPUT_SCHEMA not in choices
        ):
            missing.append(location)
        for choice in choices:
            if "items" in choice:
                check_input(choice["items"], location + "[]")

    def visit(node, location):
        if not isinstance(node, dict):
            return
        for name, field in node.get("properties", {}).items():
            if (
                name.lower().endswith(("url", "urls"))
                if provider.name == "fal"
                else name in local_fields[provider.name]
            ):
                check_input(field, location + "." + name)
        for value in node.values():
            for child in value if isinstance(value, list) else [value]:
                visit(child, location)

    for model in provider.models.values():
        if provider.name in {"higgs", "runway"}:
            model.model_json_schema(schema_generator=_CheckFileURLInputs)
        else:
            visit(model.model_json_schema(), f"{provider.name}/{model.app_id}")
    assert not missing, "\n".join(missing)


@pytest.mark.req("SP-GEVANNI-106")
@pytest.mark.req("SP-GEVANNI-64")
def test_fal_schema_allows_nested_descriptors_and_keeps_prompt_as_text():
    """Nested video inputs advertise descriptors while prompts remain ordinary text."""
    schema = FalProvider.model_for("kling/v4/flash/reference-to-video").model_json_schema()
    assert schema["properties"]["prompt"]["type"] == "string"
    assert "anyOf" not in schema["properties"]["prompt"]
    element = schema["$defs"]["KlingFlashElement"]
    assert any(
        option.get("properties", {}).get("digest")
        for option in element["properties"]["video_url"]["anyOf"]
    )


@pytest.mark.req("SP-GEVANNI-106")
@pytest.mark.req("SP-GEVANNI-165")
def test_lyria_schema_advertises_up_to_ten_optional_images():
    """Lyria 3.5 advertises up to ten reference images and keeps them optional."""
    schema = GeminiProvider.model_for("lyria-3.5").model_json_schema()
    assert schema["properties"]["images"]["maxItems"] == 10
    assert "images" not in schema["required"]


@pytest.mark.req("SP-GEVANNI-106")
@pytest.mark.req("SP-GEVANNI-187")
def test_resolver_receives_a_copy_of_the_callers_descriptor_type(tmp_path):
    """A resolver can distinguish two equal input descriptors by their caller's annotations."""
    source = tmp_path / "cache"
    source.write_bytes(b"image")
    descriptor = {
        "digest": "sha256:" + "b" * 64,
        "filename": "picture.png",
        "mime_type": "image/png",
    }

    class Reference(dict):
        def __init__(self, label):
            super().__init__(descriptor)
            self.label = label

    images = [Reference("first"), Reference("second")]
    seen = []

    def resolve(value):
        seen.append(value)
        return InputFile(source, value["filename"], value["mime_type"])

    job = Job(app_id="gemini-nano-banana-2.1", parameters={"prompt": "Bird", "images": images})
    parameters = GeminiProvider.validate(job, input_resolver=resolve)
    assert all(isinstance(item, Reference) for item in seen)
    assert [item.label for item in seen] == ["first", "second"]
    assert all(item is not original for item, original in zip(seen, images, strict=True))
    assert [item.descriptor for item in parameters.images] == [descriptor, descriptor]
    assert all(type(item.descriptor) is dict for item in parameters.images)


@pytest.mark.req("SP-GEVANNI-187")
@pytest.mark.req("SP-GEVANNI-191")
@pytest.mark.parametrize("provider", [GeminiProvider, FalProvider], ids=lambda p: p.name)
def test_resolved_inputs_retain_only_the_supplied_file_positions(provider, tmp_path):
    """A caption spelling an input's absolute path never becomes another local image."""
    source = tmp_path / "example.png"
    source.write_bytes(b"image")
    borrowed = InputFile(source, "borrowed.png", "image/png")
    model, field = (
        ("gemini-nano-banana-2.1", "images")
        if provider is GeminiProvider
        else ("alibaba/qwen-image-3/edit", "image_urls")
    )
    job = Job.from_mapping(
        {"app_id": model, "parameters": {"prompt": str(source), field: [source.name, borrowed]}},
        base_dir=tmp_path,
    )
    provider.validate(job)
    assert [entry.file for entry in job.resolved_inputs] == [source, borrowed]
    assert [entry.location for entry in job.resolved_inputs] == [(field, 0), (field, 1)]


@pytest.mark.req("SP-GEVANNI-61")
@pytest.mark.req("SP-GEVANNI-187")
def test_topaz_retains_a_path_supplied_as_a_python_object(tmp_path):
    """Topaz converts source_path to text but still records the caller's file position."""
    source = tmp_path / "source.png"
    source.write_bytes(b"image")
    provider = next(item for item in default_registry().all() if item.name == "topaz")
    job = Job(app_id="topaz/bloom-2", parameters={"source_path": source})
    validated = provider.validate(job)
    assert validated.source_path == str(source)
    (entry,) = job.resolved_inputs
    assert entry.location == ("source_path",)
    assert entry.file == source


@pytest.mark.req("SP-GEVANNI-187")
def test_topaz_video_uses_the_written_input_filename(tmp_path):
    """Topaz recognizes the container and MIME from the link name and keeps the linked bytes."""
    source = tmp_path / "video"
    source.write_bytes(b"video")
    link = tmp_path / "video.mp4"
    link.symlink_to(source.name)
    job = Job.from_mapping(
        {
            "app_id": "topaz/proteus",
            "parameters": {
                "source_path": link.name,
                "source_size": 1024,
                "duration": 1,
                "frame_count": 24,
                "frame_rate": 24,
                "input_width": 32,
                "input_height": 24,
                "output_width": 64,
                "output_height": 48,
            },
        },
        base_dir=tmp_path,
    )
    parameters = Session("topaz").provider_type.validate(job)

    (entry,) = job.resolved_inputs
    assert parameters.source_container == "mp4"
    assert input_mime(entry.file) == "video/mp4"
    assert entry.file.read_bytes() == source.read_bytes()
