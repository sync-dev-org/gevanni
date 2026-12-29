"""Validation issues carry gevanni's own words and the fields they concern."""

from typing import Self

import pytest
from pydantic import BaseModel, ValidationError, model_validator

from gevanni.core import (
    Job,
    JobValidationError,
    ValidationIssue,
    default_registry,
    validation_error,
)
from gevanni.core.errors import FieldRuleError

PROVIDERS = {provider.name: provider for provider in default_registry().all()}
FalProvider = PROVIDERS["fal"]


class _RuleModel(BaseModel):
    count: int
    kind: str = "value"

    @model_validator(mode="after")
    def reject_zero(self) -> Self:
        if self.count == 0:
            error = ValueError if self.kind == "value" else AssertionError
            raise error("count must not be 0")
        return self


class _PairModel(BaseModel):
    first: str | None = None
    second: str | None = None
    names: tuple[str, str] = ("first", "second")

    @model_validator(mode="after")
    def reject_both(self) -> Self:
        if self.first is not None and self.second is not None:
            raise FieldRuleError("{0} cannot be combined with {1}. Leave {1} empty.", *self.names)
        return self


class _ListModel(BaseModel):
    pairs: list[_PairModel]


def _issues(model: type[BaseModel], payload: dict) -> tuple[ValidationIssue, ...]:
    with pytest.raises(ValidationError) as caught:
        model.model_validate(payload)
    return validation_error(caught.value).issues


def _fal_issues(app_id: str, parameters: dict) -> tuple[ValidationIssue, ...]:
    with pytest.raises(ValidationError) as caught:
        FalProvider.validate(Job(app_id=app_id, parameters=parameters))
    return validation_error(caught.value).issues


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("kind", ["value", "assertion"])
def test_rule_failures_keep_only_the_rule_message_without_a_location(kind):
    """A model-level rule failure reads as the rule's own sentence and names no field.

    The validation library's "Value error, " and "Assertion failed, " prefixes are removed,
    and a failure that names no field has no location, as other location-free failures do.
    """
    assert _issues(_RuleModel, {"count": 0, "kind": kind}) == (
        ValidationIssue(None, "count must not be 0"),
    )


@pytest.mark.req("SP-GEVANNI-165")
def test_builtin_field_failures_keep_their_location_and_wording():
    """The library's own field failures keep their location and wording and have no rule kind."""
    (issue,) = _issues(_RuleModel, {})
    assert issue.location == ("count",)
    assert issue.message == "Field required"
    assert issue.rule_kind is None


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("factory", "rule_kind", "message"),
    [
        (
            FieldRuleError.conflict,
            "conflict",
            "first cannot be combined with second. Leave first or second empty.",
        ),
        (
            FieldRuleError.requires,
            "requires",
            "first requires second. Write a value in second, or leave first empty.",
        ),
        (
            FieldRuleError.one_of,
            "at_least_one_of",
            "first or second is required. Write a value in one of them.",
        ),
        (
            FieldRuleError.exactly_one_of,
            "exactly_one_of",
            "Exactly one of first and second must have a value. "
            "Write a value in one of them and leave the others empty.",
        ),
        (
            FieldRuleError.together,
            "all_or_none",
            "first and second must be given together. "
            "Write a value in each of them, or leave them all empty.",
        ),
    ],
    ids=["conflict", "requires", "at-least-one", "exactly-one", "all-or-none"],
)
def test_field_rules_report_the_same_kind_and_message_on_each_field(factory, rule_kind, message):
    """Each field named by a rule receives its kind and the original diagnostic."""

    class InvalidPair(BaseModel):
        @model_validator(mode="after")
        def reject_pair(self) -> Self:
            raise factory("first", "second")

    issues = _issues(InvalidPair, {})
    assert [(issue.location, issue.message) for issue in issues] == [
        (("first",), message),
        (("second",), message),
    ]
    assert [issue.rule_kind for issue in issues] == [rule_kind, rule_kind]


@pytest.mark.req("SP-GEVANNI-165")
def test_validation_can_normalize_a_reported_issue_without_losing_its_kind():
    """Converting a validation failure preserves its kind when normalizing an empty location."""
    issue = ValidationIssue((), "Write a value in the required field.", rule_kind="requires")
    (normalized,) = validation_error(JobValidationError((issue,))).issues
    assert normalized.location is None
    assert normalized.message == issue.message
    assert normalized.rule_kind == "requires"


@pytest.mark.req("SP-GEVANNI-165")
def test_validation_issue_accepts_location_and_message_as_positional_arguments():
    """Python callers can still construct an issue from just a location and a message."""
    issue = ValidationIssue(("count",), "Field required")
    assert (issue.location, issue.message) == (("count",), "Field required")


@pytest.mark.req("SP-GEVANNI-165")
def test_provider_rejects_an_infinite_output_frame_rate(topaz_express_job):
    """Topaz validation identifies an infinite output frame rate in a Python job."""
    topaz_express_job["parameters"]["output_frame_rate"] = float("inf")
    with pytest.raises(ValidationError) as caught:
        PROVIDERS["topaz"].validate(Job(**topaz_express_job))
    (issue,) = validation_error(caught.value).issues
    assert issue.location == ("output_frame_rate",)


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("app_id", "parameters", "location"),
    [
        (
            "sonilo/v1.1/video-to-sound-effects",
            {"video_url": "https://source.test/in.mp4", "segments": [{"end": "1e999"}]},
            ("segments", 0, "end"),
        ),
        (
            "hyper3d/rigging",
            {
                "model_url": "https://source.test/in.glb",
                "bone_template": "custom",
                "hierarchy": [{"name": "root", "parent": -1, "transform": [1, "-inf"]}],
            },
            ("hierarchy", 0, "transform", 1),
        ),
        (
            "minimax/h3-max/camera-controls",
            {
                "image_url": "https://source.test/in.png",
                "prompt_expansion_mode": "balanced",
                "camera_trajectory": [
                    {"time": 0, "azimuth": 0, "elevation": 0, "distance": 1},
                    {"time": 1, "azimuth": "NaN", "elevation": 0, "distance": 1},
                ],
            },
            ("camera_trajectory", 1, "azimuth"),
        ),
    ],
)
def test_nonfinite_nested_numbers_identify_the_exact_field(app_id, parameters, location):
    """A non-finite number in a fal parameter identifies its field and array indices."""
    (issue,) = _fal_issues(app_id, parameters)
    assert issue.location == location


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("names", [("first", "second"), ("left_url", "right_urls")])
def test_rule_names_each_field_once_for_its_locations_and_its_message(names):
    """A rule gives each field name once; every named field gets the same message.

    The message and the locations change together when the rule names other fields.
    """
    first, second = names
    message = f"{first} cannot be combined with {second}. Leave {second} empty."
    issues = _issues(_PairModel, {"first": "a", "second": "b", "names": names})
    assert issues == (
        ValidationIssue((first,), message),
        ValidationIssue((second,), message),
    )
    assert all(issue.rule_kind is None for issue in issues)


@pytest.mark.req("SP-GEVANNI-165")
def test_rule_inside_a_list_item_is_located_at_that_item():
    """A rule of a list item puts the item's position before the field names."""
    issues = _issues(_ListModel, {"pairs": [{}, {"first": "a", "second": "b"}]})
    assert [issue.location for issue in issues] == [
        ("pairs", 1, "first"),
        ("pairs", 1, "second"),
    ]


@pytest.mark.req("SP-GEVANNI-165")
def test_minimax_reference_audio_conflict_is_reported_on_both_fields_with_the_fix():
    """Target audio and reference audio together are rejected on each field, saying what to do."""
    issues = _fal_issues(
        "minimax/h3-max/reference-to-video",
        {
            "prompt": "Use Audio 1 as the voice.",
            "prompt_expansion_mode": "balanced",
            "target_audio_url": "https://example.com/target.wav",
            "reference_audio_urls": ["https://example.com/reference.wav"],
        },
    )
    assert [issue.location for issue in issues] == [
        ("target_audio_url",),
        ("reference_audio_urls",),
    ]
    assert len({issue.message for issue in issues}) == 1
    message = issues[0].message
    assert "target_audio_url" in message and "reference_audio_urls" in message
    assert "empty" in message


@pytest.mark.req("SP-GEVANNI-165")
def test_kling_element_rule_is_located_at_the_element():
    """A rule of one Kling element names the element's position and its conflicting fields."""
    issues = _fal_issues(
        "fal-ai/kling-video/v3/pro/image-to-video",
        {
            "prompt": "Animate @Element1 and @Element2.",
            "start_image_url": "https://example.com/start.png",
            "elements": [
                {"frontal_image_url": "https://example.com/front.png"},
                {
                    "frontal_image_url": "https://example.com/front.png",
                    "video_url": "https://example.com/element.mp4",
                },
            ],
        },
    )
    assert [issue.location for issue in issues] == [
        ("elements", 1, "frontal_image_url"),
        ("elements", 1, "video_url"),
    ]


@pytest.mark.req("SP-GEVANNI-165")
def test_kling_element_missing_media_reports_the_kind_at_the_list_item():
    """An empty Kling element reports the at-least-one rule at each of its media fields."""
    issues = _fal_issues(
        "fal-ai/kling-video/o3/pro/reference-to-video",
        {
            "prompt": "Animate @Element1 and @Element2.",
            "elements": [{"frontal_image_url": "https://example.com/front.png"}, {}],
        },
    )
    assert [issue.location for issue in issues] == [
        ("elements", 1, "frontal_image_url"),
        ("elements", 1, "reference_image_urls"),
        ("elements", 1, "video_url"),
    ]
    assert [issue.rule_kind for issue in issues] == ["at_least_one_of"] * 3


@pytest.mark.req("SP-GEVANNI-165")
def test_unresolvable_fal_input_is_located_at_its_list_item(tmp_path):
    """An input that is neither a URL nor an existing file is reported at its own position."""
    issues = _fal_issues(
        "minimax/h3-max/reference-to-video",
        {
            "prompt": "Use Image 1 and Image 2.",
            "prompt_expansion_mode": "balanced",
            "reference_image_urls": ["https://example.com/a.png", str(tmp_path / "missing.png")],
        },
    )
    assert [issue.location for issue in issues] == [("reference_image_urls", 1)]
    assert "reference_image_urls[1]" in issues[0].message


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("fields", "listed"),
    [
        (("image_urls", "video_urls"), "image_urls and video_urls / image_urls or video_urls"),
        (
            ("image_urls", "video_urls", "audio_urls"),
            "image_urls, video_urls, and audio_urls / image_urls, video_urls, or audio_urls",
        ),
        (
            (("elements", 0, "video_url"), "prompt"),
            "elements[0].video_url and prompt / elements[0].video_url or prompt",
        ),
    ],
)
def test_rule_lists_its_fields_in_order_as_the_job_json_names_them(fields, listed):
    """A rule that lists its fields names every one, in order, joined with "and" or "or".

    A field below a list item is named with its position, as the job JSON writes it.
    """
    error = FieldRuleError("{all_fields} / {any_field}", *fields)
    assert str(error) == listed
    assert error.fields == tuple(
        field if isinstance(field, tuple) else (field,) for field in fields
    )


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(("count", "holds"), [(0, "0 entries"), (1, "1 entry"), (2, "2 entries")])
def test_prompt_reference_counts_the_entries_in_singular_or_plural(count, holds):
    """A prompt that refers past the last element says how many entries the field holds.

    One entry is written in the singular; no entries and several are written in the plural.
    Kling O3 checks the tags also when a list is empty, as fal's backend did on 2026-12-10:
    HTTP 422 "Invalid reference index 1 for image. Only 0 images provided." (probe 59).
    """
    element = {"frontal_image_url": "https://example.com/front.png"}
    issues = _fal_issues(
        "fal-ai/kling-video/o3/pro/reference-to-video",
        {
            "prompt": f"Animate @Element{count + 1}.",
            "image_urls": ["https://example.com/reference.png"],
            "elements": [element] * count or None,
        },
    )
    assert [issue.location for issue in issues] == [("prompt",), ("elements",)]
    assert f"but elements holds {holds}, numbered from 1. " in issues[0].message


_SPEAKERS = [{"name": "Ann", "voice": "Kore"}, {"name": "Ben", "voice": "Puck"}]
_TURNS = [{"speaker": "Ann", "text": "Hello."}, {"speaker": "Ben", "text": "Hi."}]


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("provider", ["gemini", "vertex-ai"])
@pytest.mark.parametrize(
    ("parameters", "locations", "fix"),
    [
        (
            {"prompt": "Hello.", "speakers": _SPEAKERS, "turns": _TURNS},
            [("prompt",), ("speakers",), ("turns",)],
            "Leave prompt empty, or leave speakers and turns empty.",
        ),
        (
            {"prompt": "Hello.", "speakers": _SPEAKERS},
            [("prompt",), ("speakers",)],
            "Leave prompt or speakers empty.",
        ),
        ({}, [("prompt",), ("speakers",), ("turns",)], "Write a value in prompt"),
        ({"turns": _TURNS}, [("speakers",), ("turns",)], "Write a value in each of them"),
        (
            {"voice": "Kore", "speakers": _SPEAKERS, "turns": _TURNS},
            [("voice",), ("speakers",)],
            "Leave voice empty, and set each speaker's voice in speakers.",
        ),
        (
            {"style": "Calm.", "speakers": _SPEAKERS, "turns": _TURNS},
            [("style",), ("turns",)],
            "Leave style empty, and set each turn's style in turns.",
        ),
        (
            {"speakers": [_SPEAKERS[0], {**_SPEAKERS[1], "name": "Ann"}], "turns": _TURNS[:1]},
            [("speakers", 0, "name"), ("speakers", 1, "name")],
            "Change speakers[1].name to another value.",
        ),
        (
            {"speakers": _SPEAKERS, "turns": [*_TURNS, {"speaker": "Cy", "text": "Hey."}]},
            [("turns", 2, "speaker"), ("speakers",)],
            "Use a name from speakers in turns[2].speaker",
        ),
    ],
)
def test_gemini_speech_rules_are_reported_on_each_field_they_concern(
    provider, parameters, locations, fix
):
    """Gemini and Vertex speech jobs name every field a speech rule concerns, with the fix."""
    with pytest.raises(ValidationError) as caught:
        PROVIDERS[provider].validate(Job(app_id="gemini-3.8-flash-tts", parameters=parameters))
    issues = validation_error(caught.value).issues
    assert [issue.location for issue in issues] == locations
    assert len({issue.message for issue in issues}) == 1
    assert fix in issues[0].message
