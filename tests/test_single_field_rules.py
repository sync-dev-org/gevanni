"""Rules over one field report that field, or its entries, and say how to fix the job."""

from hashlib import sha256

import pytest
from pydantic import ValidationError

from gevanni.core import InputFile, Job, ValidationIssue, default_registry, validation_error

PROVIDERS = {provider.name: provider for provider in default_registry().all()}
URL = "https://example.com/media"


def _issues(provider: str, app_id: str, parameters: dict, tmp_path=None, borrowed_path=None):
    job = Job.from_mapping({"app_id": app_id, "parameters": parameters}, base_dir=tmp_path or ".")

    def resolve_input(descriptor):
        return InputFile(borrowed_path, descriptor["filename"], descriptor["mime_type"])

    resolver = resolve_input if borrowed_path is not None else None
    with pytest.raises(ValidationError) as caught:
        PROVIDERS[provider].validate(job, input_resolver=resolver)
    return validation_error(caught.value).issues


def _rule(issues: tuple[ValidationIssue, ...], *locations: tuple[str | int, ...]) -> str:
    """The rule reports each location once, with one message for all of them."""
    assert [issue.location for issue in issues] == list(locations)
    messages = {issue.message for issue in issues}
    assert len(messages) == 1, messages
    return messages.pop()


def _video_elements(count: int) -> list[dict]:
    return [{"video_url": f"{URL}/{index}.mp4"} for index in range(count)]


@pytest.mark.req("SP-GEVANNI-165")
def test_more_video_elements_than_kling_allows_are_reported_on_each_video():
    """Kling V4 takes at most 3 elements with a video; each element video is named."""
    message = _rule(
        _issues(
            "fal",
            "kling/v4/flash/reference-to-video",
            {"prompt": "Dance.", "elements": _video_elements(4)},
        ),
        *[("elements", index, "video_url") for index in range(4)],
    )
    assert "At most 3 elements may have a video" in message
    assert "elements[3].video_url" in message and "empty" in message


@pytest.mark.req("SP-GEVANNI-165")
def test_a_second_video_element_is_reported_on_both_videos():
    """Kling V3 takes one element with a video; both element videos are named."""
    message = _rule(
        _issues(
            "fal",
            "fal-ai/kling-video/v3/pro/image-to-video",
            {
                "prompt": "Dance.",
                "start_image_url": f"{URL}/start.png",
                "elements": _video_elements(2),
            },
        ),
        ("elements", 0, "video_url"),
        ("elements", 1, "video_url"),
    )
    assert "At most 1 element may have a video" in message
    assert "elements[0].video_url" in message and "empty" in message


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("provider", "app_id", "parameters", "locations", "repeated"),
    [
        (
            "fal",
            "google/gemini-3.8-flash-tts",
            {
                "speakers": [
                    {"speaker_id": "Ann", "voice": "Kore"},
                    {"speaker_id": "Ann", "voice": "Puck"},
                ],
                "turns": [{"speaker_id": "Ann", "text": "Hello."}],
            },
            [("speakers", 0, "speaker_id"), ("speakers", 1, "speaker_id")],
            '"Ann"',
        ),
        (
            "fal",
            "hyper3d/rigging",
            {"model_url": f"{URL}/model.glb", "animation_presets": ["walk", "run", "walk"]},
            [("animation_presets", 0), ("animation_presets", 2)],
            '"walk"',
        ),
        (
            "fal",
            "blackforestlabs/flux-3/keyframes-to-video",
            {
                "prompt": "A flower opens.",
                "duration": 5,
                "keyframes": [
                    {"image_url": f"{URL}/a.png", "frame_index": 0},
                    {"image_url": f"{URL}/b.png", "frame_index": 48},
                    {"image_url": f"{URL}/c.png", "frame_index": 48},
                ],
            },
            [("keyframes", 1, "frame_index"), ("keyframes", 2, "frame_index")],
            "48",
        ),
        (
            "fal",
            "luma/agent/ray/v3.2/image-to-video",
            {
                "prompt": "A flower opens.",
                "keyframes": [f"{URL}/a.png", f"{URL}/b.png"],
                "keyframe_indexes": [3, 3],
            },
            [("keyframe_indexes", 0), ("keyframe_indexes", 1)],
            "3",
        ),
        (
            "openai",
            "gpt-6-luna",
            {
                "input": "Which fruit?",
                "questions": [
                    {
                        "type": "choice",
                        "instructions": "Pick one.",
                        "choices": [{"value": "apple"}, {"value": "pear"}, {"value": "apple"}],
                    }
                ],
            },
            [("questions", 0, "choices", 0, "value"), ("questions", 0, "choices", 2, "value")],
            '"apple"',
        ),
    ],
)
def test_repeated_values_are_reported_on_both_entries(
    provider, app_id, parameters, locations, repeated
):
    """A value that may appear once is reported where it first appears and where it repeats.

    The message names both entries as the job JSON does, the repeated value, and the fix.
    """
    message = _rule(_issues(provider, app_id, parameters), *locations)
    assert f" are both {repeated}," in message
    assert ("Change" in message or "Remove" in message) and "another value" in message


@pytest.mark.req("SP-GEVANNI-165")
def test_luma_keyframe_indexes_declare_that_they_are_not_negative():
    """Luma's keyframe positions are declared non-negative, so each negative entry is named."""
    issues = _issues(
        "fal",
        "luma/agent/ray/v3.2/image-to-video",
        {
            "prompt": "A flower opens.",
            "keyframes": [f"{URL}/a.png", f"{URL}/b.png"],
            "keyframe_indexes": [-1, 4],
        },
    )
    assert issues == (
        ValidationIssue(("keyframe_indexes", 0), "Input should be greater than or equal to 0"),
    )
    schema = PROVIDERS["fal"].model_for("luma/agent/ray/v3.2/image-to-video").model_json_schema()
    items = next(
        option["items"]
        for option in schema["properties"]["keyframe_indexes"]["anyOf"]
        if option.get("type") == "array"
    )
    assert items["minimum"] == 0


@pytest.mark.req("SP-GEVANNI-165")
def test_hyper3d_bone_length_written_as_null_is_reported_on_that_bone():
    """A bone length written as null names the bone's length and says to leave it out."""
    message = _rule(
        _issues(
            "fal",
            "hyper3d/rigging",
            {
                "model_url": f"{URL}/model.glb",
                "bone_template": "custom",
                "hierarchy": [
                    {"name": "root", "parent": -1, "length": 1.0},
                    {"name": "spine", "parent": 0, "length": None},
                ],
            },
        ),
        ("hierarchy", 1, "length"),
    )
    assert message.startswith("length is null")
    assert "Leave length out" in message


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("app_id", "durations", "bound"),
    [
        ("fal-ai/kling-video/v3/turbo/standard/text-to-video", ["10", "10"], "at most 15"),
        ("kling/v4/text-to-video", [20, 20], "3 to 30"),
        ("kling/v4/text-to-video", [1, 1], "3 to 30"),
    ],
)
def test_shot_durations_out_of_their_total_are_reported_on_multi_prompt(app_id, durations, bound):
    """The shots' total duration is reported on multi_prompt with the total and the bound."""
    shots = [{"prompt": f"Shot {index}.", "duration": d} for index, d in enumerate(durations)]
    message = _rule(_issues("fal", app_id, {"multi_prompt": shots}), ("multi_prompt",))
    total = sum(int(duration) for duration in durations)
    assert message.startswith(f"The shot durations in multi_prompt add up to {total} seconds")
    assert bound in message and "multi_prompt" in message.split(".", 1)[1]


@pytest.mark.req("SP-GEVANNI-165")
def test_meshy_distinct_animation_clips_beyond_ten_are_reported_on_the_ids():
    """More than 10 distinct Meshy animation IDs are reported on animation_action_ids."""
    message = _rule(
        _issues(
            "fal",
            "meshy/rigging/multi-animation",
            {"model_url": f"{URL}/model.glb", "animation_action_ids": list(range(11))},
        ),
        ("animation_action_ids",),
    )
    assert message.startswith("animation_action_ids requests 11 distinct clips")
    assert "Remove IDs from animation_action_ids" in message


@pytest.mark.req("SP-GEVANNI-165")
def test_bria_expand_refuses_a_negative_prompt_on_that_field():
    """Bria's expansion has no negative prompt; a written one is reported with the fix."""
    message = _rule(
        _issues(
            "fal",
            "bria/fibo-edit-1.5/expand",
            {"image_url": f"{URL}/source.png", "negative_prompt": "blur"},
        ),
        ("negative_prompt",),
    )
    assert message == "negative_prompt is not supported by this model. Leave negative_prompt empty."


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("parameters", "field"),
    [
        ({"prompt": "Paint.", "images": [{"image_url": f"{URL}/a.png"}], "image": None}, "image"),
        ({"prompt": "Paint.", "image": "source.png", "images": None}, "images"),
    ],
)
def test_openai_edit_inputs_written_as_null_are_reported_on_that_field(tmp_path, parameters, field):
    """An edit input written as null is reported on that field, saying to fill or omit it."""
    (tmp_path / "source.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    message = _rule(
        _issues("openai", "gpt-image-2.5-sunburst/edit", parameters, tmp_path), (field,)
    )
    assert message.startswith(f"{field} is null")
    assert f"leave {field} out of the job" in message


@pytest.mark.req("SP-GEVANNI-165")
def test_openai_questions_written_as_null_are_reported_on_questions():
    """Decisions with questions written as null is reported on questions with the fix."""
    message = _rule(
        _issues("openai", "gpt-6-luna", {"input": "Which fruit?", "questions": None}),
        ("questions",),
    )
    assert message.startswith("questions is null")
    assert "leave questions out of the job" in message


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("field", ["prompt", "negative_prompt"])
def test_pixverse_prompts_over_2048_bytes_are_reported_on_that_prompt(field):
    """A PixVerse prompt longer than 2048 UTF-8 bytes names the prompt it concerns."""
    parameters = {"prompt": "A cat.", field: "猫" * 700}
    message = _rule(_issues("fal", "fal-ai/pixverse/v6/text-to-video", parameters), (field,))
    assert message == (
        f"{field} is 2100 bytes in UTF-8, but it may be at most 2048 bytes. Shorten {field}."
    )


@pytest.mark.req("SP-GEVANNI-165")
def test_muse_aspect_ratio_beyond_sixteen_to_one_is_reported_on_aspect_ratio():
    """A Muse aspect ratio outside 1:16 to 16:1 names aspect_ratio and the allowed range."""
    message = _rule(
        _issues(
            "fal", "meta/muse-image/text-to-image", {"prompt": "A cat.", "aspect_ratio": "17:1"}
        ),
        ("aspect_ratio",),
    )
    assert message.startswith('aspect_ratio is "17:1", but the ratio must be between 1:16 and 16:1')


@pytest.mark.req("SP-GEVANNI-165")
def test_veed_keyterm_with_more_than_five_words_is_reported_on_that_term():
    """A dubbing key term of more than 5 words is reported at its position in keyterms."""
    message = _rule(
        _issues(
            "fal",
            "veed/dubbing",
            {
                "video_url": f"{URL}/talk.mp4",
                "target_language": "ja",
                "keyterms": ["Gevanni", "one two three four five six"],
            },
        ),
        ("keyterms", 1),
    )
    assert message.startswith("keyterms[1] has 6 words, but each term may have at most 5")


@pytest.mark.req("SP-GEVANNI-165")
def test_vertex_image_seed_is_reported_on_seed_with_the_fix():
    """Vertex image models take no seed; a written seed is reported on seed."""
    message = _rule(
        _issues("vertex-ai", "gemini-nano-banana-2.1", {"prompt": "A cat.", "seed": 1}), ("seed",)
    )
    assert (
        message == "seed is not supported by gemini-nano-banana-2.1 on vertex-ai. Leave seed empty."
    )


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("provider", "app_id"),
    [("openai", "gpt-image-2.5-sunburst/edit"), ("litellm", "gemini-nano-banana-2.1/edit")],
)
@pytest.mark.parametrize(
    ("image", "location", "start"),
    [
        ("source.gif", ("image",), "image is not a PNG, JPEG or WebP file"),
        (["source.png", "source.gif"], ("image", 1), "image[1] is not a PNG, JPEG or WebP file"),
        (["source.png"] * 17, ("image",), "image holds 17 files, but it takes 1 to 16"),
        ([], ("image",), "image holds 0 files, but it takes 1 to 16"),
    ],
)
def test_local_edit_images_report_their_kind_and_number_on_image(
    tmp_path, provider, app_id, image, location, start
):
    """Local edit images name the image field, or the entry, that is not PNG, JPEG or WebP.

    A number of images outside 1 to 16 is reported on image.
    """
    (tmp_path / "source.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (tmp_path / "source.gif").write_bytes(b"GIF89a")
    message = _rule(
        _issues(provider, app_id, {"prompt": "Paint.", "image": image}, tmp_path), location
    )
    if provider == "litellm" and isinstance(image, list):
        start = {
            0: "List should have at least 1 item",
            17: "List should have at most 16 items",
        }.get(len(image), start)
    assert message.startswith(start)


@pytest.mark.req("SP-GEVANNI-165")
def test_transcription_file_that_is_not_audio_is_reported_on_file(tmp_path):
    """A transcription file without a supported audio extension is reported on file."""
    (tmp_path / "notes.txt").write_text("hello", encoding="utf-8")
    message = _rule(_issues("openai", "gpt-transcribe", {"file": "notes.txt"}, tmp_path), ("file",))
    assert message.startswith("file is not a supported audio file")
    assert ".wav" in message


@pytest.mark.req("SP-GEVANNI-165")
def test_topaz_stored_input_of_another_media_kind_is_reported_on_source_path(tmp_path):
    """A stored image given to a Topaz video model is reported on source_path."""
    path = tmp_path / "borrowed-image"
    path.write_bytes(b"\x89PNG\r\n\x1a\n")
    stored = {
        "digest": f"sha256:{sha256(path.read_bytes()).hexdigest()}",
        "filename": "a.png",
        "mime_type": "image/png",
    }
    message = _rule(
        _issues(
            "topaz",
            "topaz/proteus/express",
            {
                "source_path": stored,
                "source_container": "mp4",
                "output_width": 64,
                "output_height": 64,
            },
            tmp_path,
            path,
        ),
        ("source_path",),
    )
    assert message.startswith('source_path is a stored "image/png" file')
    assert "video" in message


@pytest.mark.req("SP-GEVANNI-165")
def test_topaz_video_bitrate_declares_its_form():
    """Topaz's video bitrate is declared as digits and k or m; another form is refused on it."""
    app_id = "topaz/proteus/express"
    issues = _issues(
        "topaz",
        app_id,
        {
            "source_external": {"presigned_url": f"{URL}/source.mp4"},
            "source_container": "mp4",
            "output_width": 64,
            "output_height": 64,
            "video_bitrate": "fast",
        },
    )
    assert [issue.location for issue in issues] == [("video_bitrate",)]
    schema = PROVIDERS["topaz"].model_for(app_id).model_json_schema()
    patterns = [option.get("pattern") for option in schema["properties"]["video_bitrate"]["anyOf"]]
    assert "^[0-9]+[km]$" in patterns


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("provider", ["gemini", "vertex-ai"])
def test_pro_image_search_tools_declare_web_search_as_their_only_kind(provider):
    """Gemini 3 Pro Image declares web search as its only search kind; image search is named."""
    issues = _issues(
        provider,
        "gemini-3-pro-image",
        {
            "prompt": "A cat.",
            "tools": [{"type": "google_search", "search_types": ["web_search", "image_search"]}],
        },
    )
    assert [issue.location for issue in issues] == [("tools", 0, "search_types", 1)]
    schema = PROVIDERS[provider].model_for("gemini-3-pro-image").model_json_schema()
    tool = schema["$defs"][schema["properties"]["tools"]["items"]["$ref"].split("/")[-1]]
    kinds = next(
        option["items"]
        for option in tool["properties"]["search_types"]["anyOf"]
        if "items" in option
    )
    assert kinds["const"] == "web_search"


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("provider", ["gemini", "vertex-ai"])
@pytest.mark.parametrize(
    ("field", "files", "location", "start"),
    [
        ("images", ["a.png", "notes.txt"], ("images", 1), "images[1] is not an image file"),
        ("videos", ["notes.txt"], ("videos", 0), "videos[0] is not a video file"),
        ("documents", ["a.png"], ("documents", 0), "documents[0] is not a PDF file"),
    ],
)
def test_gemini_local_inputs_of_another_kind_are_reported_on_their_entry(
    tmp_path, provider, field, files, location, start
):
    """A Gemini image, video or PDF input of another kind names its entry and the kind to use."""
    (tmp_path / "a.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (tmp_path / "notes.txt").write_text("notes", encoding="utf-8")
    parameters = {"prompt": "A cat.", field: files}
    message = _rule(_issues(provider, "gemini-nano-banana-2.1", parameters, tmp_path), location)
    assert message.startswith(start)
