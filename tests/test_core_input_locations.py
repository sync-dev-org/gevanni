"""Compare partial input inspection with the provider's normal resolution of a job."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal, TypedDict

import pytest
from input_schema import STORED_INPUT_SCHEMA
from pydantic import (
    AfterValidator,
    AliasChoices,
    AliasPath,
    AnyUrl,
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    Json,
    TypeAdapter,
    UrlConstraints,
    ValidationError,
    model_validator,
)

from gevanni.core import InputFile, Job, LocalFile, Model, Provider, default_registry, models
from gevanni.core.inputs import INPUT_KIND, FileURLFields
from gevanni.core.providers._fal_models import FalModel


class Remote(Model):
    app_id = "remote"
    reference: HttpUrl | InputFile


class PathFirst(Model):
    app_id = "path-first"
    reference: LocalFile | HttpUrl


class URLFirst(Model):
    app_id = "url-first"
    reference: HttpUrl | LocalFile


class Synthetic(Provider):
    name = "synthetic"
    models = {model.app_id: model for model in (Remote, PathFirst, URLFirst)}


PROVIDERS = {provider.name: provider for provider in (*default_registry().all(), Synthetic)}
HTTPS = "https://images.test/photo.png"
DATA = "data:image/png;base64,YQ=="


def _parameters(location, value):
    for part in reversed(location):
        value = [None] * part + [value] if isinstance(part, int) else {part: value}
    return value


@pytest.mark.req("SP-GEVANNI-26")
@pytest.mark.req("SP-GEVANNI-35")
@pytest.mark.req("SP-GEVANNI-38")
@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.req("SP-GEVANNI-61")
@pytest.mark.req("SP-GEVANNI-187")
@pytest.mark.parametrize(
    "provider_name,app_id,location,remote",
    [
        ("fal", "kling/v4/flash/reference-to-video", ("elements", 0, "video_url"), {HTTPS, DATA}),
        ("fal", "kling/v4/flash/reference-to-video", ("image_urls", 0), {HTTPS, DATA}),
        ("topaz", "topaz/bloom-2", ("source_path",), set()),
        ("gemini", "gemini-nano-banana-2.1", ("images", 0), set()),
        ("synthetic", Remote.app_id, ("reference",), {HTTPS}),
        ("synthetic", PathFirst.app_id, ("reference",), set()),
        ("synthetic", URLFirst.app_id, ("reference",), {HTTPS}),
    ],
)
def test_upload_locations_follow_input_resolution_without_opening_files(
    tmp_path, monkeypatch, provider_name, app_id, location, remote
):
    """Partial inputs identify paths and invalid strings before any file or upload is resolved."""
    provider = PROVIDERS[provider_name]
    model = provider.model_for(app_id)
    source = tmp_path / "image.png"
    source.write_bytes(b"a")
    upload = {
        "digest": "sha256:" + "a" * 64,
        "filename": source.name,
        "mime_type": "image/png",
    }
    resolved = []

    def resolve(descriptor):
        resolved.append(descriptor)
        return InputFile(source, source.name, "image/png")

    def no_access(*args, **kwargs):
        pytest.fail("Checking input locations must not inspect local files")

    for value in (HTTPS, DATA, source.name, "missing.png", upload):
        partial = _parameters(location, value)
        full = dict(partial)
        if provider_name in {"fal", "gemini"}:
            full["prompt"] = source.name
        job = Job.from_mapping({"app_id": app_id, "parameters": full}, base_dir=tmp_path)
        needs_upload = isinstance(value, str) and value not in remote
        expected = (location,) if needs_upload else ()
        with monkeypatch.context() as guard:
            for method in ("resolve", "stat", "lstat", "is_file", "exists", "open", "read_bytes"):
                guard.setattr(Path, method, no_access)
            assert model.inputs_requiring_upload(partial) == expected
            assert model.inputs_requiring_upload(full) == expected
        assert not resolved

        # A missing file may fail validation or remain a path until submission.
        if (
            (provider_name == "gemini" and needs_upload and value != source.name)
            or (provider_name == "fal" and value == "missing.png")
            or (model is Remote and needs_upload)
        ):
            with pytest.raises(ValidationError):
                provider.validate(job, input_resolver=resolve)
            continue
        parameters = provider.validate(job, input_resolver=resolve)
        files = provider.local_inputs(parameters)
        if value == upload:
            assert resolved == [upload]
            assert len(files) == 1 and files[0].path == source
        elif needs_upload:
            assert len(files) == 1 and isinstance(files[0], Path)
            assert (tmp_path / files[0]).resolve() == (tmp_path / value).resolve()
        else:
            assert not files


@pytest.mark.req("SP-GEVANNI-61")
@pytest.mark.req("SP-GEVANNI-187")
def test_topaz_source_url_is_separate_from_uploaded_source_paths():
    """Topaz sends source_url as text and treats the same URL in source_path as a file."""
    provider = PROVIDERS["topaz"]
    model = provider.model_for("topaz/bloom-2")
    for value in (HTTPS, DATA, "image.png", "missing.png"):
        parameters = {"source_url": value}
        assert model.inputs_requiring_upload(parameters) == ()
        validated = provider.validate(Job(app_id=model.app_id, parameters=parameters))
        assert not provider.local_inputs(validated)
        assert validated.source_url == value
        assert model.inputs_requiring_upload({"source_path": value}) == (("source_path",),)


@pytest.mark.req("SP-GEVANNI-26")
@pytest.mark.req("SP-GEVANNI-187")
def test_url_inputs_keep_declared_schemes_without_running_job_validators():
    """Only HTTPS is accepted in a field that restricts the available URL schemes."""
    calls = []

    def record(url):
        calls.append(url)
        return url

    class SecureReference(Model):
        app_id = "secure"
        image: (
            Annotated[AnyUrl, UrlConstraints(allowed_schemes=["https"]), AfterValidator(record)]
            | InputFile
        )

    http = {"image": "http://images.test/photo.png"}
    https = {"image": HTTPS}
    assert SecureReference.inputs_requiring_upload(http) == (("image",),)
    assert SecureReference.inputs_requiring_upload(https) == ()
    assert calls == []
    with pytest.raises(ValidationError):
        SecureReference.model_validate(http)
    assert calls == []
    assert SecureReference.model_validate(https).image == calls[0]


def _upload_fields(node, definitions, location=(), refs=frozenset()):
    if not isinstance(node, dict):
        return
    if "$ref" in node:
        ref = node["$ref"].rsplit("/", 1)[-1]
        if ref not in refs:
            yield from _upload_fields(definitions[ref], definitions, location, refs | {ref})
    if node.get("properties", {}).keys() == STORED_INPUT_SCHEMA["properties"].keys():
        yield location
        return
    for name, child in node.get("properties", {}).items():
        yield from _upload_fields(child, definitions, (*location, name), refs)
    prefix = node.get("prefixItems", ())
    for index, child in enumerate(prefix):
        yield from _upload_fields(child, definitions, (*location, index), refs)
    yield from _upload_fields(node.get("items"), definitions, (*location, len(prefix)), refs)
    yield from _upload_fields(
        node.get("additionalProperties"), definitions, (*location, "key"), refs
    )
    for keyword in ("anyOf", "oneOf", "allOf"):
        for child in node.get(keyword, ()):
            yield from _upload_fields(child, definitions, location, refs)


def _descriptors(node):
    """Find descriptor declarations independently of the enclosing schema keywords."""
    if isinstance(node, dict):
        if (
            node.get("type") == "typed-dict"
            and node["fields"].keys() == STORED_INPUT_SCHEMA["properties"].keys()
        ):
            yield id(node)
        # Provider.validate receives Python values. Sequence also generates
        # a separate copy of its item schema for validation of raw JSON text.
        for key, child in node.items():
            if key == "json_schema" and node.get("type") == "json-or-python":
                continue
            if key != "serialization" or not isinstance(node.get("type"), str):
                yield from _descriptors(child)
    elif isinstance(node, list | tuple):
        for child in node:
            yield from _descriptors(child)


def _check_reached(model, samples):
    schema = TypeAdapter(model).core_schema
    reached = set()
    for sample in samples:
        for _, _, branches in models._marked_parameter_paths(schema, sample, INPUT_KIND):
            for branch in branches:
                if branch.get("metadata", {}).get(INPUT_KIND):
                    reached.update(_descriptors(branch))
    assert reached == set(_descriptors(schema)), model.app_id


@pytest.mark.req("SP-GEVANNI-26")
@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.req("SP-GEVANNI-187")
@pytest.mark.req("SP-GEVANNI-209")
@pytest.mark.parametrize("provider", default_registry().all(), ids=lambda provider: provider.name)
def test_every_registered_file_field_distinguishes_paths_urls_and_uploads(
    provider, tmp_path, monkeypatch
):
    """Every registration identifies both present and missing files, preserving remote inputs."""
    monkeypatch.chdir(tmp_path)
    source = Path("input.png")
    source.write_bytes(b"image")
    upload = {"digest": "sha256:" + "a" * 64, "filename": source.name, "mime_type": "image/png"}
    remote = {"fal": (HTTPS, DATA), "higgs": (HTTPS,)}.get(provider.name, ())
    for name, model in provider.models.items():
        schema = model.model_json_schema()
        locations = set(_upload_fields(schema, schema.get("$defs", {})))
        _check_reached(model, (_parameters(loc, source.name) for loc in locations))
        for value in (source.name, "missing.png", HTTPS, DATA, upload):
            for location in locations:
                partial = _parameters(location, value)
                expected = () if value in remote or value == upload else (location,)
                assert model.inputs_requiring_upload(partial) == expected, (name, location, value)


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.req("SP-GEVANNI-187")
def test_fal_requires_an_http_host_before_passing_a_reference_through():
    """A scheme alone does not make a file reference an HTTP URL for fal."""
    provider = PROVIDERS["fal"]
    model = provider.model_for("alibaba/qwen-image-3/edit")
    parameters = {"prompt": "Bird", "image_urls": ["https:missing.png", HTTPS, DATA]}
    assert provider.local_inputs(model.model_construct(**parameters)) == (
        Path("https:missing.png"),
    )
    assert model.inputs_requiring_upload(parameters) == (("image_urls", 0),)
    with pytest.raises(ValidationError, match="no file exists"):
        provider.validate(Job(app_id=model.app_id, parameters=parameters))


type Files = Mapping[str, Sequence[LocalFile]]


class Entry(TypedDict):
    files: Files


@dataclass
class Record:
    source: LocalFile


@pytest.mark.req("SP-GEVANNI-26")
@pytest.mark.req("SP-GEVANNI-38")
@pytest.mark.req("SP-GEVANNI-187")
def test_declared_inputs_retain_json_names_keys_and_indices_before_validation(tmp_path):
    """Input locations match the files the provider receives, including nested collections."""
    calls = []

    class Item(BaseModel):
        image: LocalFile = Field(alias="source")

    class Declared(Model):
        app_id = "declared"
        image: LocalFile = Field(alias="source")
        choice: LocalFile = Field(validation_alias=AliasChoices("first", "second"))
        nested: LocalFile = Field(validation_alias=AliasPath("group", 1, "ref"))
        sequence: tuple[LocalFile, ...]
        pair: tuple[str, LocalFile]
        catalog: dict[str, LocalFile]
        items: list[dict[str, tuple[Item, ...]]]
        entries: tuple[Entry, Entry]
        unique: set[LocalFile]
        frozen: frozenset[LocalFile]
        record: Record
        caption: str

        @model_validator(mode="before")
        @classmethod
        def note_validation(cls, value):
            calls.append("validation")
            return value

    class Example(Provider):
        name = "example"
        models = {Declared.app_id: Declared}

    payload = {
        "source": "a.png",
        "second": "b.png",
        "group": [{"ref": "a.png"}, {"ref": "c.png"}],
        "sequence": ["d.png", "e.png"],
        "pair": ["f.png", "f.png"],
        "catalog": {"day": "g.png", "night": "h.png"},
        "items": [{"sample": [{"source": "i.png"}]}],
        "entries": [{"files": {"first": ["j.png"]}}, {"files": {"second": ["k.png"]}}],
        "unique": ["l.png"],
        "frozen": ["m.png"],
        "record": {"source": "n.png"},
        "caption": "a.png",
    }
    expected = (
        ("source",),
        ("second",),
        ("group", 1, "ref"),
        ("sequence", 0),
        ("sequence", 1),
        ("pair", 1),
        ("catalog", "day"),
        ("catalog", "night"),
        ("items", 0, "sample", 0, "source"),
        ("entries", 0, "files", "first", 0),
        ("entries", 1, "files", "second", 0),
        ("unique", 0),
        ("frozen", 0),
        ("record", "source"),
    )
    positions = Declared.inputs_requiring_upload(payload)
    assert calls == []
    job = Job.from_mapping({"app_id": Declared.app_id, "parameters": payload}, base_dir=tmp_path)
    result = Example.validate(job)
    assert calls == ["validation"]
    files = (
        result.image,
        result.choice,
        result.nested,
        *result.sequence,
        result.pair[1],
        *result.catalog.values(),
        result.items[0]["sample"][0].image,
        result.entries[0]["files"]["first"][0],
        result.entries[1]["files"]["second"][0],
    )
    assert files == tuple(Path(f"{letter}.png") for letter in "abcdefghijk")
    assert result.unique == {Path("l.png")}
    assert result.frozen == frozenset([Path("m.png")])
    assert result.record.source == Path("n.png")
    assert Example.local_inputs(result) == files
    assert positions == expected
    _check_reached(Declared, [payload])
    assert Declared.inputs_requiring_upload({"entries": payload["entries"]}) == (
        ("entries", 0, "files", "first", 0),
        ("entries", 1, "files", "second", 0),
    )


@pytest.mark.req("SP-GEVANNI-26")
@pytest.mark.req("SP-GEVANNI-187")
def test_alias_priority_and_discriminator_select_the_supplied_input():
    """Only the selected name and the selected kind of attachment identify files."""

    class Caption(BaseModel):
        kind: Literal["text"]
        value: str

    class Image(BaseModel):
        kind: Literal["image"]
        value: LocalFile

    class Selection(Model):
        model_config = ConfigDict(extra="ignore", populate_by_name=True)
        ref: LocalFile = Field(validation_alias=AliasChoices(AliasPath("nested", "key"), "other"))
        item: Caption | Image = Field(discriminator="kind")

    payload = {
        "nested": {"key": "first.png"},
        "other": "other.png",
        "ref": "name.png",
        "item": {"kind": "text", "value": "first.png"},
    }
    assert Selection.model_validate(payload).ref == Path("first.png")
    assert Selection.inputs_requiring_upload(payload) == (("nested", "key"),)
    payload["nested"] = {}
    payload["item"]["kind"] = "image"
    assert Selection.model_validate(payload).ref == Path("other.png")
    assert Selection.inputs_requiring_upload(payload) == (("other",), ("item", "value"))
    assert Selection.inputs_requiring_upload({"ref": "name.png"}) == (("ref",),)


@pytest.mark.req("SP-GEVANNI-26")
@pytest.mark.req("SP-GEVANNI-187")
def test_unhandled_input_declaration_cannot_return_incomplete_locations():
    """A file inside encoded JSON cannot be addressed as a field of the enclosing job."""

    class Encoded(Model):
        image: LocalFile
        packed: Json[LocalFile]

    class Text(Model):
        packed: Json[str]

    class Entry(BaseModel):
        metadata: LocalFile

    class Nested(Model):
        packed: Json[Entry]

    nested = {"packed": '{"metadata":"photo.png"}'}
    assert Nested.model_validate(nested).packed.metadata == Path("photo.png")
    with pytest.raises(RuntimeError, match="json"):
        Nested.inputs_requiring_upload(nested)

    payload = {"packed": '"photo.png"'}
    assert Text.inputs_requiring_upload(payload) == ()
    assert Encoded.model_validate({**payload, "image": "cover.png"}).packed == Path("photo.png")
    for values in (payload, {**payload, "image": "cover.png"}):
        with pytest.raises(RuntimeError, match="json"):
            Encoded.inputs_requiring_upload(values)


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.req("SP-GEVANNI-187")
def test_fal_resolves_only_declared_inputs_in_aliased_nested_fields(tmp_path):
    """Fal resolves an aliased file in a catalogue and leaves remote references untouched."""

    class Clip(FileURLFields):
        video_url: str = Field(alias="source")

    class Clips(FalModel):
        app_id = "clips"
        items: dict[str, Clip]
        labels: dict[str, str]

    source = tmp_path / "clip.mp4"
    source.write_bytes(b"clip")
    payload = {
        "items": {"first": {"source": source.name}, "next": {"source": HTTPS}},
        "labels": {"video_url": source.name},
    }
    assert Clips.inputs_requiring_upload(payload) == (("items", "first", "source"),)
    clips = Clips.model_validate(payload, context={"base_dir": tmp_path})
    assert clips.items["first"].video_url == str(source)
    assert clips.items["next"].video_url == HTTPS
    assert clips.labels == payload["labels"]
    assert payload["items"]["first"]["source"] == source.name


@pytest.mark.req("SP-GEVANNI-26")
@pytest.mark.req("SP-GEVANNI-187")
def test_additional_file_fields_keep_their_written_key():
    """Extra entries in a collection of files still need upload, except for named text fields."""

    class Catalog(Model):
        model_config = ConfigDict(extra="allow")
        __pydantic_extra__: dict[str, LocalFile] = Field(init=False)
        text: str = Field(alias="caption")

    payload = {"cover": "a.png", "caption": "a.png"}
    assert Catalog.model_validate(payload).cover == Path("a.png")
    assert Catalog.inputs_requiring_upload(payload) == (("cover",),)


@pytest.mark.req("SP-GEVANNI-26")
@pytest.mark.req("SP-GEVANNI-187")
def test_a_plain_string_alternative_keeps_its_priority_over_a_url_conversion():
    """A URL-shaped name still requires upload when the provider receives plain text."""

    class References(Model):
        reference: HttpUrl | str | InputFile
        ordered: HttpUrl | str | InputFile = Field(union_mode="left_to_right")

    payload = {"reference": HTTPS, "ordered": HTTPS}
    validated = References.model_validate(payload)
    assert isinstance(validated.reference, str)
    assert isinstance(validated.ordered, HttpUrl)
    assert References.inputs_requiring_upload(payload) == (("reference",),)


@pytest.mark.req("SP-GEVANNI-26")
@pytest.mark.req("SP-GEVANNI-187")
def test_a_strict_path_before_a_url_does_not_accept_strings():
    """Strict validation receives the URL when the path choice requires a Path object."""

    class Strict(Model):
        model_config = ConfigDict(strict=True)
        reference: LocalFile | HttpUrl

    payload = {"reference": HTTPS}
    assert isinstance(Strict.model_validate(payload).reference, HttpUrl)
    assert Strict.inputs_requiring_upload(payload) == ()
