"""Compare partial input inspection with the provider's normal resolution of a job."""

import asyncio
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from email.parser import BytesParser
from email.policy import default
from pathlib import Path
from typing import Annotated, Literal, TypedDict

import httpx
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

from gevanni.core import (
    APIError,
    FalConfig,
    GeminiConfig,
    HiggsfieldConfig,
    InputFile,
    Job,
    JobValidationError,
    LocalFile,
    Model,
    Provider,
    Session,
    TopazConfig,
    default_registry,
    models,
)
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
RUNWAY = "runway://supplied-reference"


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
            or (provider_name == "topaz" and needs_upload and value != source.name)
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
        assert model.inputs_requiring_upload({"source_path": value}) == (("source_path",),)
        job = Job(app_id=model.app_id, parameters=parameters)
        if value == HTTPS:
            validated = provider.validate(job)
            assert not provider.local_inputs(validated)
            assert validated.source_url == value
        else:
            with pytest.raises(JobValidationError) as caught:
                Session("topaz").validate(job)
            (issue,) = caught.value.issues
            assert issue.location == ("source_url",)
            assert "source_path" in issue.message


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
    remote = {"fal": (HTTPS, DATA), "higgs": (HTTPS,), "runway": (HTTPS, DATA, RUNWAY)}.get(
        provider.name, ()
    )
    for name, model in provider.models.items():
        schema = model.model_json_schema()
        locations = set(_upload_fields(schema, schema.get("$defs", {})))
        _check_reached(model, (_parameters(loc, source.name) for loc in locations))
        for value in (source.name, "missing.png", HTTPS, DATA, RUNWAY, upload):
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


_BAD_PATHS = [
    "loop.png",
    pytest.param("a" * 300 + ".png", id="overlong"),
    pytest.param("~gevanni-nonexistent-test-user-q24/ref.png", id="unknown-user"),
]
_BAD_URLS = [
    "https://images.example.test:abc/photo.png",
    "HTTPS://invalid host.example.test/photo.png",
]
_TOPAZ_BAD_URLS = [
    *_BAD_URLS,
    "",
    "https:/images.example.test/photo.png",
    "https://images.example.test/photo 1.png",
    "https://images.example.test/%ZZ.png",
    "https://images.example.test/photo.png?signature=%ZZ",
    "https://images.example.test/photo.png#broken fragment",
]
_FAL_EDIT = "alibaba/qwen-image-3/edit"
_HIGGS_EDIT = "xai/grok-imagine-image-2.0"
_FAL_KLING = "kling/v4/flash/reference-to-video"
_FAL_CONFIG = FalConfig(api_key="synthetic", base_url="https://provider.test")
_HIGGS_CONFIG = HiggsfieldConfig(api_key="synthetic:synthetic", base_url="https://provider.test")
_TOPAZ_CONFIG = TopazConfig(api_key="synthetic", base_url="https://provider.test")


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    "provider,model,config,location,missing_hint",
    [
        (
            "topaz",
            "topaz/bloom-creative",
            _TOPAZ_CONFIG,
            ("source_path",),
            "For a public URL, leave source_path empty and fill in source_url.",
        ),
        (
            "fal",
            _FAL_EDIT,
            _FAL_CONFIG,
            ("image_urls", 1),
            "no file exists at missing.png. Write a URL",
        ),
        (
            "gemini",
            "gemini-nano-banana-2.1",
            GeminiConfig(api_key="synthetic", base_url="https://provider.test"),
            ("images", 1),
            "images[1] does not resolve to an existing local file.",
        ),
        (
            "higgs",
            _HIGGS_EDIT,
            _HIGGS_CONFIG,
            ("image_urls", 1),
            "Write a valid public URL or correct the file path in image_urls[1].",
        ),
    ],
    ids=["topaz", "fal", "gemini", "higgs"],
)
def test_local_inputs_need_read_permission(
    tmp_path, provider, model, config, location, missing_hint, remove_read_permission
):
    """Readable paths pass and missing or unreadable paths identify the field before HTTP."""
    source = tmp_path / "source.png"
    source.write_bytes(b"source")
    first = tmp_path / "first.png"
    first.write_bytes(b"first")
    field = location[0]

    def job_with(reference):
        if len(location) == 2:
            parameters = {"prompt": "Bird", field: [first.name, reference]}
        else:
            parameters = {field: reference}
        return Job.from_mapping({"app_id": model, "parameters": parameters}, base_dir=tmp_path)

    session = Session(provider)
    job = job_with(source.name)
    session.validate(job)
    assert any(item.location == location and item.file == source for item in job.resolved_inputs)

    with pytest.raises(JobValidationError) as missing:
        session.validate(job_with("missing.png"))
    (missing_issue,) = missing.value.issues
    assert missing_issue.location == location
    assert missing_hint in missing_issue.message

    def respond(request):
        pytest.fail(f"Unexpected provider request: {request.method} {request.url}")

    async def run():
        async with Session(provider, config=config, transport=httpx.MockTransport(respond)) as live:
            with pytest.raises(JobValidationError) as caught:
                await live.run(job)
        return caught.value.issues

    remove_read_permission(source)
    with pytest.raises(JobValidationError) as unreadable:
        session.validate(job)
    (issue,) = unreadable.value.issues
    assert issue.location == location
    label = field if len(location) == 1 else f"{field}[{location[1]}]"
    assert label in issue.message
    assert "exists but cannot be read" in issue.message
    assert "read permission" in issue.message and "path to a readable file" in issue.message
    assert asyncio.run(run()) == (issue,)


@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.req("SP-GEVANNI-61")
@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("location", "reference"),
    [
        pytest.param(("source_path",), "loop.png", id="symlink-loop"),
        pytest.param(("source_path",), "a" * 300 + ".png", id="overlong"),
        pytest.param(
            ("source_path",), "~gevanni-nonexistent-test-user-q24/ref.png", id="unknown-user"
        ),
        pytest.param(("source_path",), "missing.png", id="missing"),
        *((("source_url",), url) for url in _TOPAZ_BAD_URLS),
        *((("source_external", "presigned_url"), url) for url in _TOPAZ_BAD_URLS),
    ],
)
def test_topaz_reports_the_unusable_source_before_http(tmp_path, location, reference):
    """Topaz validation and submission give the same correction at the supplied source field."""
    (tmp_path / "loop.png").symlink_to("loop.png")
    parameters = _parameters(location, reference)
    if location[0] == "source_external":
        app_id = "topaz/proteus/express"
        parameters.update(source_container="mp4", output_width=64, output_height=48)
    else:
        app_id = "topaz/bloom-2"
    job = Job.from_mapping({"app_id": app_id, "parameters": parameters}, base_dir=tmp_path)

    def respond(request):
        pytest.fail(f"Unexpected provider request: {request.method} {request.url}")

    async def run():
        async with Session(
            "topaz", config=_TOPAZ_CONFIG, transport=httpx.MockTransport(respond)
        ) as session:
            with pytest.raises(JobValidationError) as sent:
                await session.run(job)
        return sent.value.issues

    (issue,) = asyncio.run(run())
    assert issue.location == location
    assert ".".join(location) in issue.message
    assert not issue.message.startswith("Value error, ")
    if location == ("source_path",):
        assert "existing local file" in issue.message
        assert "Correct the file path" in issue.message
        assert "public URL" in issue.message and "source_url" in issue.message
    else:
        assert "HTTP" in issue.message and "URL" in issue.message
        assert "Write a valid" in issue.message
        if location == ("source_url",):
            assert "local file" in issue.message and "source_path" in issue.message
    with pytest.raises(JobValidationError) as validated:
        Session("topaz").validate(job)
    assert validated.value.issues == (issue,)


@pytest.mark.req("SP-GEVANNI-61")
@pytest.mark.parametrize(
    ("app_id", "model"),
    [
        ("topaz/bloom-2", "Bloom 2"),
        ("topaz/bloom-creative", "Bloom"),
        ("topaz/bloom-realism", "Bloom Realism"),
    ],
)
@pytest.mark.parametrize(
    ("source_field", "source_value"),
    [
        pytest.param(
            "source_url",
            "HTTPS://Images.test:443/%e5%9b%b3.png?signature=a%2B%2fb&name=x+y",
            marks=pytest.mark.req("SP-GEVANNI-200"),
            id="url",
        ),
        pytest.param("source_id", "existing-image", id="image-id"),
    ],
)
def test_bloom_sends_the_selected_source_as_a_multipart_text_field(
    app_id, model, source_field, source_value
):
    """Bloom sends the original URL or image ID as a multipart text part.

    On 2026-12-21, Topaz rejected a form-urlencoded Bloom 2 request for Bird.png
    with HTTP 400 "Request must be multipart/form-data" and no provider request ID.
    """
    job = Job(app_id=app_id, parameters={source_field: source_value, "output_width": 912})
    forms = []

    def respond(request):
        assert request.method == "POST"
        assert request.url.path == "/image/v1/enhance-gen/async"
        forms.append(
            BytesParser(policy=default).parsebytes(
                f"Content-Type: {request.headers['content-type']}\r\n\r\n".encode()
                + request.content
            )
        )
        return httpx.Response(400, json={"message": "Stop after capturing the submission"})

    async def run():
        async with Session(
            "topaz", config=_TOPAZ_CONFIG, transport=httpx.MockTransport(respond)
        ) as session:
            with pytest.raises(APIError):
                await session.run(job)

    asyncio.run(run())
    (submitted,) = forms
    assert submitted.get_content_type() == "multipart/form-data"
    parts = list(submitted.iter_parts())
    assert all(part.get_filename() is None for part in parts)
    fields = {
        part.get_param("name", header="content-disposition"): part.get_payload(decode=True)
        for part in parts
    }
    assert fields.keys() & {"image", "source_id", "source_url"} == {source_field}
    assert fields[source_field] == source_value.encode()
    assert fields["model"] == model.encode()
    assert fields["output_width"] == b"912"


@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("reference", _BAD_PATHS + _BAD_URLS)
@pytest.mark.parametrize("model", [_FAL_EDIT, _FAL_KLING])
def test_fal_reports_the_unusable_input_before_http(tmp_path, model, reference):
    """Validation and generation report the same image or nested video input position."""
    (tmp_path / "loop.png").symlink_to("loop.png")
    if model == _FAL_EDIT:
        parameters = {"prompt": "Bird", "image_urls": [HTTPS, reference]}
        location, name = ("image_urls", 1), "image_urls[1]"
    else:
        parameters = {"prompt": "Bird", "elements": [{"video_url": reference}]}
        location, name = ("elements", 0, "video_url"), "elements[0].video_url"
    job = Job.from_mapping({"app_id": model, "parameters": parameters}, base_dir=tmp_path)

    def respond(request):
        pytest.fail(f"Unexpected provider request: {request.method} {request.url}")

    async def run():
        async with Session(
            "fal", config=_FAL_CONFIG, transport=httpx.MockTransport(respond)
        ) as session:
            with pytest.raises(JobValidationError) as sent:
                await session.run(job)
        return sent.value.issues

    with pytest.raises(JobValidationError) as validated:
        Session("fal").validate(job)
    (issue,) = validated.value.issues
    assert issue.location == location
    assert name in issue.message
    if reference in _BAD_URLS:
        assert "valid" in issue.message and "URL" in issue.message
    else:
        assert "path" in issue.message and "file" in issue.message
    assert asyncio.run(run()) == (issue,)


@pytest.mark.req("SP-GEVANNI-165")
def test_fal_invalid_reference_keeps_the_prompt_type_error():
    """The malformed URL and the wrong prompt type each receive their own diagnostic."""
    job = Job(app_id=_FAL_EDIT, parameters={"prompt": 42, "image_urls": [_BAD_URLS[0]]})
    with pytest.raises(JobValidationError) as caught:
        Session("fal").validate(job)
    issues = {issue.location: issue.message for issue in caught.value.issues}
    assert "string" in issues[("prompt",)]
    assert "image_urls[0]" in issues[("image_urls", 0)]


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.req("SP-GEVANNI-209")
@pytest.mark.parametrize(
    "provider,model,config,references",
    [
        (
            "fal",
            _FAL_EDIT,
            _FAL_CONFIG,
            ["HTTPS://images.test/図.png?a=%2B&b=x+y", DATA],
        ),
        (
            "higgs",
            _HIGGS_EDIT,
            _HIGGS_CONFIG,
            ["HTTPS://images.test/%E5%9B%B3.png?a=%2B&b=x+y"],
        ),
    ],
)
def test_media_references_reach_the_provider_as_written(provider, model, config, references):
    """The provider receives the submitted URL spelling and supported data references."""
    job = Job(app_id=model, parameters={"prompt": "Bird", "image_urls": references})
    requests = []

    def respond(request):
        requests.append(json.loads(request.content))
        return httpx.Response(400, json={"message": "Stop after capturing the submission"})

    async def run():
        async with Session(
            provider, config=config, transport=httpx.MockTransport(respond)
        ) as session:
            session.validate(job)
            with pytest.raises(APIError):
                await session.run(job)

    asyncio.run(run())
    (submission,) = requests
    assert submission["image_urls"] == references


@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("reference", _BAD_PATHS)
@pytest.mark.parametrize(
    "provider,model,field,first",
    [
        ("gemini", "gemini-nano-banana-2.1", "images", "reference.png"),
        ("vertex-ai", "gemini-nano-banana-2.1", "images", "reference.png"),
        ("openai", "gpt-image-2/edit", "image", "reference.png"),
        ("litellm", "gemini-nano-banana-2.1/edit", "image", "reference.png"),
        ("gemini", "gemini-nano-banana-2.1", "videos", "reference.mp4"),
        ("vertex-ai", "gemini-nano-banana-2.1", "documents", "reference.pdf"),
        ("openai", "gpt-transcribe", "file", None),
    ],
)
def test_file_only_inputs_report_the_unusable_path(
    tmp_path, provider, model, field, first, reference
):
    """Local images, videos, PDFs and audio identify the exact path to correct."""
    (tmp_path / "loop.png").symlink_to("loop.png")
    if first is not None:
        (tmp_path / first).write_bytes(b"reference")
        parameters = {"prompt": "Bird", field: [first, reference]}
        location, name = (field, 1), f"{field}[1]"
    else:
        parameters = {field: reference}
        location, name = (field,), field
    job = Job.from_mapping({"app_id": model, "parameters": parameters}, base_dir=tmp_path)
    with pytest.raises(JobValidationError) as caught:
        Session(provider).validate(job)
    (issue,) = caught.value.issues
    assert issue.location == location
    assert name in issue.message
    assert "path" in issue.message and "file" in issue.message


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-187")
@pytest.mark.req("SP-GEVANNI-210")
def test_core_resolves_the_job_file_selected_by_the_written_path(local_path_job):
    """Core validates the selected file or names the field of an unknown home."""
    provider, payload, directory, location, label, expected = local_path_job
    job = Job.from_mapping(payload, base_dir=directory)
    if expected is None:
        with pytest.raises(JobValidationError) as caught:
            Session(provider).validate(job)
        (issue,) = caught.value.issues
        assert issue.location == location
        assert label in issue.message
        assert "path" in issue.message and "file" in issue.message
        return

    Session(provider).validate(job)
    entry = next(item for item in job.resolved_inputs if item.location == location)
    written = payload["parameters"]
    for part in location:
        written = written[part]
    assert entry.written == written
    assert entry.file == expected.resolve()


@pytest.mark.req("SP-GEVANNI-100")
def test_python_job_accepts_local_inputs_from_a_single_pass_iterable(tmp_path):
    """A Python job can supply the images through an iterable wrapping a one-shot iterator."""

    class SinglePass:
        def __init__(self, items):
            self.items = iter(items)

        def __iter__(self):
            return self.items

    source = tmp_path / "image.png"
    source.write_bytes(b"image")
    job = Job.from_mapping(
        {
            "app_id": "gemini-nano-banana-2.1",
            "parameters": {"prompt": "Bird", "images": SinglePass([source.name])},
        },
        base_dir=tmp_path,
    )

    Session("gemini").validate(job)
    (entry,) = job.resolved_inputs
    assert entry.file == source.resolve()
