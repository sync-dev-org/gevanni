from pathlib import Path

import pytest

from gevanni.core import JobValidationError, Session
from gevanni.core.providers.fal import FalProvider
from gevanni.server import Job

TEXT = "alibaba/qwen-image-3/text-to-image"
EDIT = "alibaba/qwen-image-3/edit"
VIDEO = "kling/v4/flash/reference-to-video"


@pytest.mark.req("SP-GEVANNI-2")
@pytest.mark.req("SP-GEVANNI-43")
def test_image_models_keep_their_defaults_and_seed_declaration():
    """Qwen models expose their image controls and declare automatic seeds only for images."""
    text = FalProvider.validate(Job(app_id=TEXT, parameters={"prompt": "A bird"}))
    assert text.model_dump() == {
        "prompt": "A bird",
        "negative_prompt": "",
        "image_size": "square_hd",
        "enable_prompt_expansion": True,
        "seed": None,
        "enable_safety_checker": True,
        "sync_mode": False,
        "num_images": 1,
        "output_format": "png",
    }
    edit = FalProvider.validate(
        Job(app_id=EDIT, parameters={"prompt": "Edit", "image_urls": ["https://input.test/a.png"]})
    )
    assert edit.image_size is None
    assert edit.image_urls == ["https://input.test/a.png"]
    assert FalProvider.model_for(TEXT).seed_field == "seed"
    assert FalProvider.model_for(EDIT).seed_field == "seed"
    assert "seed" not in FalProvider.model_for(VIDEO).model_fields


@pytest.mark.req("SP-GEVANNI-2")
@pytest.mark.parametrize(
    ("app_id", "parameters"),
    [
        (TEXT, {"prompt": ""}),
        (TEXT, {"prompt": "x" * 5001}),
        (TEXT, {"prompt": "Draw", "negative_prompt": "x" * 501}),
        (TEXT, {"prompt": "Draw", "seed": -1}),
        (TEXT, {"prompt": "Draw", "seed": 2147483648}),
        (TEXT, {"prompt": "Draw", "num_images": 7}),
        (TEXT, {"prompt": "Draw", "image_size": {"width": 0, "height": 512}}),
        (TEXT, {"prompt": "Draw", "image_size": {"width": 14143, "height": 512}}),
        (TEXT, {"prompt": "Draw", "output_format": "gif"}),
        (EDIT, {"prompt": "Edit"}),
        (EDIT, {"prompt": "Edit", "image_urls": ["missing.png"]}),
        (VIDEO, {"prompt": "Move", "duration": 2}),
        (VIDEO, {"prompt": "Move", "duration": 21}),
        (VIDEO, {"prompt": "Move", "resolution": "1080p"}),
        (VIDEO, {"prompt": "Move", "seed": 42}),
        (VIDEO, {"prompt": "Move", "voices": ["voice"]}),
        (VIDEO, {"prompt": "Move", "video_urls": ["https://input.test/v.mp4"] * 6}),
        (VIDEO, {"prompt": "Move", "elements": [{}] * 8}),
        (VIDEO, {"prompt": "Move", "elements": [{"video_url": "https://input.test/v"}] * 4}),
        (
            VIDEO,
            {
                "prompt": "Move",
                "image_urls": ["https://input.test/image"] * 10,
                "start_image_url": "https://input.test/start",
            },
        ),
    ],
)
def test_invalid_model_parameters_fail_before_authentication(monkeypatch, app_id, parameters):
    """Model field bounds and reference limits reject invalid jobs without an API key."""
    monkeypatch.delenv("FAL_KEY", raising=False)
    with pytest.raises(JobValidationError):
        Session("fal").validate(Job(app_id=app_id, parameters=parameters))


@pytest.mark.req("SP-GEVANNI-2")
def test_video_model_accepts_its_reference_controls():
    """Kling accepts image, video and element inputs within its combined reference limits."""
    model = FalProvider.validate(
        Job(
            app_id=VIDEO,
            parameters={
                "prompt": "@Image1 turns towards @Element1",
                "start_image_url": "https://input.test/start.png",
                "image_urls": ["https://input.test/ref.png"],
                "video_urls": ["https://input.test/ref.mp4"],
                "elements": [{"video_url": "https://input.test/element.mp4"}],
                "keep_audio": True,
                "aspect_ratio": "auto",
                "duration": 20,
            },
        )
    )
    assert model.duration == 20
    assert model.resolution == "720p"
    assert model.elements[0].video_url == "https://input.test/element.mp4"
    assert model.keep_audio is True


@pytest.mark.req("SP-GEVANNI-38")
def test_local_reference_inputs_resolve_from_the_job_directory(tmp_path, monkeypatch):
    """Lists and nested element paths use the job directory while public URLs stay intact."""
    (tmp_path / "image.png").write_bytes(b"PNG")
    (tmp_path / "video.mp4").write_bytes(b"MP4")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    job = Job.from_mapping(
        {
            "app_id": VIDEO,
            "parameters": {
                "prompt": "Move",
                "start_image_url": "image.png",
                "image_urls": ["https://input.test/image.png"],
                "elements": [
                    {"video_url": "video.mp4"},
                    {"frontal_image_url": "image.png", "reference_image_urls": ["image.png"]},
                ],
            },
        },
        base_dir=tmp_path,
    )
    parameters = FalProvider.validate(job)
    assert parameters.start_image_url == str(tmp_path / "image.png")
    assert parameters.image_urls == ["https://input.test/image.png"]
    assert parameters.elements[0].video_url == str(tmp_path / "video.mp4")
    assert parameters.elements[1].reference_image_urls == [str(tmp_path / "image.png")]
    assert Path(parameters.elements[1].frontal_image_url).is_file()


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.req("SP-GEVANNI-38")
@pytest.mark.parametrize("app_id", ["fal-ai/nano-banana-pro", "fal-ai/nano-banana-2"])
def test_native_conversation_local_media_resolve_from_the_job_directory(
    tmp_path, monkeypatch, app_id
):
    """Nested conversation media resolve locally while text and signatures stay unchanged."""
    image = tmp_path / "image.png"
    image.write_bytes(b"PNG")
    document = tmp_path / "reference.txt"
    document.write_text("A reference document", encoding="utf-8")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    job = Job.from_mapping(
        {
            "app_id": app_id,
            "parameters": {
                "prompt": "Replay the conversation.",
                "context": [
                    {"type": "image", "image_url": image.name},
                    {"type": "document", "file_url": document.name, "mime_type": "text/plain"},
                ],
                "history": [
                    {
                        "role": "model",
                        "parts": [
                            {"type": "image", "image_url": image.name},
                            {"type": "text", "text": image.name},
                            {"type": "signature", "thought_signature": "original-signature"},
                        ],
                    }
                ],
            },
        },
        base_dir=tmp_path,
    )
    parameters = FalProvider.validate(job).model_dump(exclude_none=True)
    assert parameters["context"][0]["image_url"] == str(image)
    assert parameters["context"][1]["file_url"] == str(document)
    assert parameters["history"][0]["parts"] == [
        {"type": "image", "image_url": str(image)},
        {"type": "text", "text": image.name},
        {"type": "signature", "thought_signature": "original-signature"},
    ]
    assert job.parameters["context"][0]["image_url"] == image.name
    image.unlink()
    with pytest.raises(JobValidationError):
        Session("fal").validate(job)
