"""Generation records identify every validated input, whatever the provider calls its field."""

import hashlib
import json
from copy import deepcopy

import pytest
from test_core_input_locations import _upload_fields
from test_provider_schema_defaults import input_examples, required_value

from gevanni.core import InputFile, Job, Result, default_registry
from gevanni.helper import build_result_record

MIMES = {
    "png": "image/png",
    "mp4": "video/mp4",
    "wav": "audio/x-wav",
    "mp3": "audio/mpeg",
    "pdf": "application/pdf",
}
PROVIDERS = default_registry().all()


def _choices(node, definitions):
    if "$ref" in node:
        yield from _choices(definitions[node["$ref"].rsplit("/", 1)[-1]], definitions)
    elif alternatives := node.get("anyOf") or node.get("oneOf"):
        for alternative in alternatives:
            yield from _choices(alternative, definitions)
    else:
        yield node


def _values_with(value, node, definitions, location, audio_file):
    """Put the value at one schema position together with the fields required beside it."""
    if not location:
        yield value
        return
    part, rest = location[0], location[1:]
    for choice in _choices(node, definitions):
        if isinstance(part, int) and "items" in choice:
            count = max(1, choice.get("minItems", 1))
            for item in _values_with(value, choice["items"], definitions, rest, audio_file):
                yield [deepcopy(item) for _ in range(count)]
        elif part in (properties := choice.get("properties", {})):
            siblings = {
                name: required_value(properties[name], definitions, audio_file, name)
                for name in choice.get("required", ())
                if name != part
            }
            for item in _values_with(value, properties[part], definitions, rest, audio_file):
                yield siblings | {part: item}


def _validated_jobs(provider, app_id, schema, location, files, directory):
    """Validate a job with one file at the position, given as a local path and as an upload."""
    definitions = schema.get("$defs", {})
    audio_file = directory / "example.wav"

    def resolve(descriptor):
        source = directory / "folder" / descriptor["filename"]
        return InputFile(source, source.name, descriptor["mime_type"])

    def accepts(job):
        try:
            provider.validate(job, input_resolver=resolve)
        except ValueError:
            return False
        return True

    for branch in schema.get("oneOf") or schema.get("anyOf") or [schema]:
        (branch,) = _choices(branch, definitions)
        if location[0] not in branch["properties"]:
            continue
        examples = [*input_examples(provider, app_id, branch, definitions, audio_file), {}]
        if app_id == "sound_effect/seed_audio":
            examples = [{"promptText": "Rain follows @Audio1."}]
        for written, descriptor in files.items():
            for fields in _values_with(written, branch, definitions, location, audio_file):
                for example in examples:
                    parameters = json.dumps(fields | example | {location[0]: fields[location[0]]})
                    local = Job.from_mapping(
                        {"app_id": app_id, "parameters": json.loads(parameters)}, base_dir=directory
                    )
                    replaced = parameters.replace(json.dumps(written), json.dumps(descriptor))
                    uploaded = Job(app_id=app_id, parameters=json.loads(replaced))
                    if accepts(local) and accepts(uploaded):
                        return descriptor, local, uploaded
    return None


@pytest.mark.req("SP-GEVANNI-56")
@pytest.mark.req("SP-GEVANNI-97")
@pytest.mark.req("SP-GEVANNI-106")
@pytest.mark.parametrize("provider", PROVIDERS, ids=lambda provider: provider.name)
def test_records_of_every_model_identify_exactly_the_validated_inputs(provider, tmp_path):
    """Local and uploaded files appear by digest, filename and MIME, without a local path."""
    (tmp_path / "example.wav").write_bytes(b"RIFF-audio")
    (tmp_path / "folder").mkdir()
    files = {}
    for suffix, mime in MIMES.items():
        source = tmp_path / "folder" / f"input.{suffix}"
        source.write_bytes(f"{suffix} content".encode())
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        files[f"folder/{source.name}"] = {
            "digest": f"sha256:{digest}",
            "filename": source.name,
            "mime_type": mime,
        }

    result = Result("accepted", "completed")
    failures = []
    for app_id, model in provider.models.items():
        schema = model.parameter_schema()
        locations = dict.fromkeys(_upload_fields(schema, schema.get("$defs", {})))
        found = [
            (location, *example)
            for location in locations
            if (example := _validated_jobs(provider, app_id, schema, location, files, tmp_path))
        ]
        if locations and not found:
            failures.append((app_id, "Supply a valid job with a file input"))
        for location, descriptor, *jobs in found:
            expected = [
                {"input": descriptor, "sha256": descriptor["digest"].removeprefix("sha256:")}
            ]
            for job in jobs:
                assert {item.file.name for item in job.resolved_inputs} == {descriptor["filename"]}
                record = build_result_record(job, result, provider=provider.name)
                value = record["parameters"]
                for part in location:
                    value = value[part]
                if record["input_files"] != expected or value != descriptor:
                    failures.append((app_id, location, value, record["input_files"]))
                elif "folder/" in json.dumps(record):
                    failures.append((app_id, location, "The record contains the local path"))
    assert not failures, (len({failure[0] for failure in failures}), failures[:3])


@pytest.mark.req("SP-GEVANNI-56")
@pytest.mark.req("SP-GEVANNI-97")
@pytest.mark.req("SP-GEVANNI-106")
def test_record_identifies_files_in_typed_parameter_values(tmp_path):
    """A Python caller can reuse validated values without recording their resolved paths."""
    runway = next(provider for provider in PROVIDERS if provider.name == "runway")
    descriptors = []
    for name in ("first.png", "second.png"):
        source = tmp_path / name
        source.write_bytes(name.encode())
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        descriptors.append(
            {"digest": f"sha256:{digest}", "filename": name, "mime_type": "image/png"}
        )
    app_id = "text_to_image/gen4_image"
    remote = {"uri": "https://asset.test/third.png"}
    parameters = {
        "promptText": "A paper boat",
        "ratio": "1280:720",
        "referenceImages": [{"uri": "first.png"}, {"uri": "second.png"}, remote],
    }
    written = Job.from_mapping({"app_id": app_id, "parameters": parameters}, base_dir=tmp_path)
    images = runway.validate(written).referenceImages
    typed = Job(app_id=app_id, parameters={**parameters, "referenceImages": images})
    runway.validate(typed)

    for job in (written, typed):
        record = build_result_record(job, Result("accepted", "completed"), provider="runway")
        assert record["parameters"] == {
            **parameters,
            "referenceImages": [*({"uri": descriptor} for descriptor in descriptors), remote],
        }
        assert [entry["input"] for entry in record["input_files"]] == descriptors
