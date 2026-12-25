"""Muse Image 2.0 and Muse Video 2.0 on Higgsfield."""

import asyncio
import json
from pathlib import Path

import httpx
import pytest

from gevanni.core import HiggsfieldConfig, Job, JobValidationError, Session
from gevanni.core.providers.higgsfield import HiggsfieldProvider

DOCUMENTED = json.loads(
    (Path(__file__).with_name("fixtures") / "higgs-muse-models.json").read_text()
)["models"]
IMAGE = "meta/muse-image-2.0"
VIDEO = "meta/muse-video-2.0"
PUBLIC = "https://media.example/reference"
SOURCES = {
    f"{IMAGE}/edit": {"image_urls": [f"{PUBLIC}.png"]},
    f"{VIDEO}/reference-to-video": {"image_urls": [f"{PUBLIC}.png"]},
    f"{VIDEO}/edit": {"video_url": f"{PUBLIC}.mp4"},
    f"{VIDEO}/extend": {"video_url": f"{PUBLIC}.mp4"},
}


def _job(app_id, **changes):
    parameters = {"prompt": "A paper lantern."} | SOURCES.get(app_id, {}) | changes
    return Job(app_id=app_id, parameters=parameters)


def _issues(job):
    with pytest.raises(JobValidationError) as caught:
        Session("higgs").validate(job)
    return caught.value.issues


def _published(field):
    """Reduce a field to the constraints that Higgsfield's schema states."""
    if "anyOf" in field:
        # gevanni also accepts a local file or a stored input where the API takes a URL.
        (field,) = (branch for branch in field["anyOf"] if branch.get("format") == "uri")
    field = {key: value for key, value in field.items() if key not in {"title", "description"}}
    field.pop("ui", None)
    if "const" in field:
        field["enum"] = [field.pop("const")]
    if "enum" in field:
        field["enum"] = set(field["enum"])
    if "items" in field:
        field["items"] = _published(field["items"])
    return field


@pytest.mark.req("SP-GEVANNI-207")
@pytest.mark.parametrize("app_id", sorted(DOCUMENTED))
def test_muse_fields_match_the_published_input_schema(app_id):
    """Fields, types, defaults, choices, bounds and required inputs match the model's API page."""
    documented = DOCUMENTED[app_id]["schema"]
    schema = HiggsfieldProvider.model_for(app_id).parameter_schema()
    assert set(schema["required"]) == set(documented["required"])
    assert schema["additionalProperties"] is documented["additionalProperties"]
    assert {name: _published(field) for name, field in schema["properties"].items()} == {
        name: _published(field) for name, field in documented["properties"].items()
    }


@pytest.mark.req("SP-GEVANNI-161")
@pytest.mark.req("SP-GEVANNI-162")
@pytest.mark.parametrize("app_id", sorted(DOCUMENTED))
def test_muse_schemas_highlight_the_prompt_and_source_media(app_id):
    """The prompt is a multiline main field, and so is each input that supplies source media."""
    fields = HiggsfieldProvider.model_for(app_id).parameter_schema()["properties"]
    assert fields["prompt"]["ui"] == {"important": True, "field": "textarea"}
    for name in SOURCES.get(app_id, {}):
        assert fields[name]["ui"]["important"] is True


@pytest.mark.req("SP-GEVANNI-226")
@pytest.mark.parametrize("app_id", sorted(DOCUMENTED))
def test_muse_models_state_what_they_make(app_id):
    """Muse Image models make images and Muse Video models make videos."""
    expected = ("image",) if app_id.startswith(IMAGE) else ("video",)
    assert HiggsfieldProvider.model_for(app_id).output_modalities == expected


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("app_id", "changes", "location"),
    [
        (f"{IMAGE}/text-to-image", {"prompt": ""}, ("prompt",)),
        (f"{IMAGE}/text-to-image", {"prompt": "x" * 600_001}, ("prompt",)),
        (f"{IMAGE}/text-to-image", {"resolution": "4k"}, ("resolution",)),
        (f"{IMAGE}/text-to-image", {"image_urls": [f"{PUBLIC}.png"]}, ("image_urls",)),
        (f"{IMAGE}/edit", {"image_urls": []}, ("image_urls",)),
        (f"{IMAGE}/edit", {"image_urls": [f"{PUBLIC}.png"] * 11}, ("image_urls",)),
        (f"{VIDEO}/text-to-video", {"prompt": "x" * 32_001}, ("prompt",)),
        (f"{VIDEO}/text-to-video", {"duration": 3}, ("duration",)),
        (f"{VIDEO}/text-to-video", {"duration": 31}, ("duration",)),
        (f"{VIDEO}/text-to-video", {"duration": 4.5}, ("duration",)),
        (f"{VIDEO}/text-to-video", {"resolution": "1080p"}, ("resolution",)),
        (f"{VIDEO}/text-to-video", {"aspect_ratio": "auto"}, ("aspect_ratio",)),
        (f"{VIDEO}/reference-to-video", {"video_urls": [f"{PUBLIC}.mp4"] * 6}, ("video_urls",)),
        (f"{VIDEO}/reference-to-video", {"audio_urls": [f"{PUBLIC}.wav"] * 6}, ("audio_urls",)),
        (f"{VIDEO}/edit", {"image_urls": [f"{PUBLIC}.png"] * 21}, ("image_urls",)),
        (f"{VIDEO}/edit", {"audio_urls": [f"{PUBLIC}.wav"]}, ("audio_urls",)),
        (f"{VIDEO}/extend", {"video_urls": [f"{PUBLIC}.mp4"] * 6}, ("video_urls",)),
    ],
)
def test_muse_jobs_outside_the_documented_limits_are_refused(app_id, changes, location):
    """A value outside the published limits is reported at its field before submission."""
    Session("higgs").validate(_job(app_id))
    assert [issue.location for issue in _issues(_job(app_id, **changes))] == [location]


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("empty", [{}, {"image_urls": [], "video_urls": [], "audio_urls": []}])
def test_muse_reference_video_needs_an_image_video_or_audio_reference(empty):
    """A job without references names the three fields that can fix it; any one is enough."""
    app_id = f"{VIDEO}/reference-to-video"
    prompt = {"prompt": "A paper lantern."}
    issues = _issues(Job(app_id=app_id, parameters=prompt | empty))
    names = ["image_urls", "video_urls", "audio_urls"]
    assert [issue.location for issue in issues] == [(name,) for name in names]
    (message,) = {issue.message for issue in issues}
    assert "Write a value" in message
    assert all(name in message for name in names)
    for name, extension in zip(names, ("png", "mp4", "wav"), strict=True):
        reference = {name: [f"{PUBLIC}.{extension}"]}
        Session("higgs").validate(Job(app_id=app_id, parameters=prompt | empty | reference))


@pytest.mark.req("SP-GEVANNI-207")
@pytest.mark.req("SP-GEVANNI-209")
@pytest.mark.parametrize("app_id", sorted(DOCUMENTED))
def test_muse_jobs_send_every_field_and_upload_local_media(app_id, tmp_path):
    """Each endpoint gets the job's fields unchanged, with local media replaced by its URL."""
    fields = DOCUMENTED[app_id]["schema"]["properties"]
    parameters = {name: field["default"] for name, field in fields.items() if "default" in field}
    parameters["prompt"] = "A paper lantern."
    expected = dict(parameters)
    uploaded = "https://upload.test/public"
    for name in fields:
        if not name.endswith(("_url", "_urls")):
            continue
        extension = {"image": "png", "video": "mp4", "audio": "wav"}[name.partition("_")[0]]
        (tmp_path / f"local.{extension}").write_bytes(b"media")
        remote = f"{PUBLIC}.{extension}"
        single = name.endswith("_url")
        parameters[name] = f"local.{extension}" if single else [remote, f"local.{extension}"]
        expected[name] = uploaded if single else [remote, uploaded]
    kind = "images" if app_id.startswith(IMAGE) else "video"
    output = {"url": f"https://output.test/{kind}"}
    sent = []

    def respond(request):
        if request.url.path == "/files/generate-upload-url":
            return httpx.Response(
                200,
                json={
                    "upload_url": "https://upload.test/put",
                    "upload_headers": {},
                    "public_url": uploaded,
                },
            )
        if request.method == "PUT":
            return httpx.Response(200)
        if request.method == "POST":
            sent.append((request.url.path, json.loads(request.content)))
            return httpx.Response(200, json={"request_id": "example", "status": "queued"})
        media = [output] if kind == "images" else output
        return httpx.Response(
            200, json={"request_id": "example", "status": "completed", kind: media}
        )

    async def exercise():
        config = HiggsfieldConfig(api_key="test:key", base_url="https://higgs.test")
        async with Session(
            "higgs", config=config, poll_interval=0, transport=httpx.MockTransport(respond)
        ) as session:
            job = Job.from_mapping({"app_id": app_id, "parameters": parameters}, base_dir=tmp_path)
            return await session.run(job)

    result = asyncio.run(exercise())
    assert result.status == "completed"
    assert sent == [(f"/{app_id}", expected)]
