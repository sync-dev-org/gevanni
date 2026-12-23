"""Kling 4.5 Preview validation and generation through the public core interface."""

import asyncio
import json

import httpx
import pytest
from task_support import artifact_bytes, run_task

from gevanni.core import FalConfig, Job, JobValidationError, Session

PREFIX = "kling/v4.5-preview/"
TEXT = PREFIX + "text-to-video"
IMAGE = PREFIX + "image-to-video"
DRAFT = PREFIX + "draft-to-video"
START = "https://input.test/first.png"
END = "https://input.test/last.png"
INPUTS = {TEXT: {"prompt": "A bird flies."}, IMAGE: {"start_image_url": START}}


def validate(model, parameters):
    return Session("fal").validate(Job(app_id=model, parameters=parameters))


def reject(model, parameters, *locations):
    with pytest.raises(JobValidationError) as caught:
        validate(model, parameters)
    issues = caught.value.issues
    assert [issue.location for issue in issues] == [(location,) for location in locations]
    assert len({issue.message for issue in issues}) == 1
    return issues[0].message


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-225")
@pytest.mark.parametrize("parameters", [{}, {"end_image_url": END, "prompt": "A bird flies."}])
def test_image_to_video_requires_start_image(parameters):
    """On 2026-12-23 fal returned 422 'Provide start_image_url, end_image_url or both.'

    The seven end-only jobs with prompts also returned 422 'Invalid request parameters.'
    """
    message = reject(IMAGE, parameters, "start_image_url")
    assert "start_image_url" in message and "Write" in message


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-225")
@pytest.mark.parametrize("prompt", [{}, {"prompt": None}, {"prompt": ""}, {"prompt": " \t\n"}])
def test_image_to_video_end_image_requires_prompt(prompt):
    """fal returned 422 'Provide a prompt when end_image_url is set.' on 2026-12-23.

    An empty prompt also fails that documented condition.
    """
    message = reject(
        IMAGE, {"start_image_url": START, "end_image_url": END, **prompt}, "end_image_url", "prompt"
    )
    assert "end_image_url" in message and "prompt" in message and "Write" in message


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-225")
@pytest.mark.parametrize("prompt", [{}, {"prompt": ""}, {"prompt": None}])
def test_start_image_accepts_optional_prompt(prompt):
    """Start-only jobs with omitted or empty prompt completed at fal on 2026-12-23.

    The OpenAPI also accepts null for the prompt.
    """
    assert validate(IMAGE, {"start_image_url": START, **prompt}).app_id == IMAGE


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-225")
@pytest.mark.parametrize("prompt", ["", " \t\n"])
def test_text_to_video_requires_nonblank_prompt(prompt):
    """fal returned 422 'Invalid request parameters.' for blank text prompts on 2026-12-23."""
    message = reject(TEXT, {"prompt": prompt}, "prompt")
    assert "prompt" in message and "Write" in message


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-225")
@pytest.mark.parametrize("model", INPUTS)
@pytest.mark.parametrize(
    "prompt",
    [
        pytest.param("海" * 22_001, id="other-over-limit"),
        pytest.param("a1 !\n" * 5_200 + "é" * 11_001, id="mixed-over-limit"),
        pytest.param("😀" * 22_001, id="emoji-over-limit"),
    ],
)
def test_kling_preview_rejects_overweight_prompts(model, prompt):
    """fal returned 422 'English characters / 52000 + other characters / 22000 must not exceed 1'
    on 2026-12-23; ASCII counts as English and é and emoji as other characters.
    """
    message = reject(model, {**INPUTS[model], "prompt": prompt}, "prompt")
    assert "prompt" in message and "52000" in message and "22000" in message
    assert "Shorten" in message


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-225")
@pytest.mark.parametrize("model", INPUTS)
@pytest.mark.parametrize(
    "prompt",
    [
        pytest.param("a1 !\n" * 10_400, id="ascii-limit"),
        pytest.param("海" * 22_000, id="other-limit"),
        pytest.param("a1 !\n" * 5_200 + "é😀" * 5_500, id="mixed-limit"),
    ],
)
def test_kling_preview_accepts_prompt_at_weight_limit(model, prompt):
    """The 2026-12-23 fal 422 response says the weighted character count must not exceed 1."""
    assert validate(model, {**INPUTS[model], "prompt": prompt}).app_id == model


@pytest.mark.req("SP-GEVANNI-225")
@pytest.mark.parametrize("model", INPUTS)
@pytest.mark.parametrize("duration", [3, 45, None])
def test_kling_preview_accepts_duration_boundaries(model, duration):
    """Kling accepts the integer duration boundaries and null declared in its OpenAPI."""
    assert validate(model, {**INPUTS[model], "duration": duration}).app_id == model


@pytest.mark.req("SP-GEVANNI-225")
@pytest.mark.parametrize("model", INPUTS)
@pytest.mark.parametrize("duration", [2, 46, 3.5])
def test_kling_preview_rejects_invalid_duration(model, duration):
    """Duration outside the declared integer range or with a fractional value is rejected."""
    reject(model, {**INPUTS[model], "duration": duration}, "duration")


@pytest.mark.req("SP-GEVANNI-49")
@pytest.mark.req("SP-GEVANNI-225")
def test_kling_preview_uploads_both_frames_and_passes_draft_metadata(tmp_path):
    """Local frames become CDN URLs; the draft ID and expiry survive and the ID can finalize."""
    first = tmp_path / "first.png"
    last = tmp_path / "last.png"
    first.write_bytes(b"first-frame")
    last.write_bytes(b"last-frame")
    uploaded = []
    submissions = []
    draft_id = "draft-from-provider"
    draft_expires_at = 1_800_000_000_000

    def respond(request):
        if request.url.path == "/storage/auth/token":
            return httpx.Response(
                200,
                json={
                    "token": "test-token",
                    "token_type": "Bearer",
                    "base_url": "https://multipart.test",
                    "expires_at": "9999-01-01T00:00:00+00:00",
                },
            )
        if request.url.host == "v3.fal.media":
            uploaded.append(request.content)
            return httpx.Response(200, json={"access_url": f"https://cdn.test/{len(uploaded)}.png"})
        if request.method == "POST":
            submissions.append((request.url.path, json.loads(request.content)))
            return httpx.Response(
                200,
                json={
                    "request_id": str(len(submissions)),
                    "status": "COMPLETED",
                    "response_url": f"https://queue.test/result-{len(submissions)}",
                },
            )
        if request.url.path == "/result-1":
            return httpx.Response(
                200,
                json={
                    "video": {"url": "data:video/mp4,draft"},
                    "draft_id": draft_id,
                    "draft_expires_at": draft_expires_at,
                },
            )
        assert request.url.path == "/result-2"
        return httpx.Response(200, json={"video": {"url": "data:video/mp4,final"}})

    async def exercise():
        async with Session(
            "fal",
            config=FalConfig(api_key="test-key", base_url="https://queue.test"),
            transport=httpx.MockTransport(respond),
        ) as session:
            draft = await run_task(
                session,
                Job.from_mapping(
                    {
                        "app_id": IMAGE,
                        "parameters": {
                            "start_image_url": first.name,
                            "end_image_url": last.name,
                            "prompt": "A bird flies.",
                            "resolution": "480p",
                        },
                    },
                    base_dir=tmp_path,
                ),
            )
            assert await artifact_bytes(draft.artifacts[0]) == b"draft"
            assert draft.metadata["draft_id"] == draft_id
            assert draft.metadata["draft_expires_at"] == draft_expires_at
            final = await run_task(
                session, Job(app_id=DRAFT, parameters={"draft_id": draft.metadata["draft_id"]})
            )
            assert await artifact_bytes(final.artifacts[0]) == b"final"

    asyncio.run(exercise())
    assert uploaded == [first.read_bytes(), last.read_bytes()]
    assert submissions == [
        (
            "/" + IMAGE,
            {
                "start_image_url": "https://cdn.test/1.png",
                "end_image_url": "https://cdn.test/2.png",
                "prompt": "A bird flies.",
                "duration": 10,
                "resolution": "480p",
                "enable_safety_checker": True,
            },
        ),
        ("/" + DRAFT, {"draft_id": draft_id}),
    ]
