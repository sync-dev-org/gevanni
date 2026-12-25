"""Validate Runway video constraints that depend on more than one request field."""

from collections import Counter
from fractions import Fraction

from gevanni.core.errors import FieldRuleError
from gevanni.core.inputs import input_mime

HAPPYWAN_4K_RATIOS = (
    "4410:1890",
    "3840:2160",
    "3336:2502",
    "2880:2880",
    "2502:3336",
    "2160:3840",
    "4096:2160",
    "auto_4k",
)

_JPEG_PNG = {"image/jpeg", "image/jpg", "image/png"}
_MP4_MOV = {"video/mp4", "video/quicktime"}
_MP3_WAV = {"audio/mpeg", "audio/mp3", "audio/wav", "audio/wave", "audio/x-wav"}
_MP3_M4A_WAV = _MP3_WAV | {"audio/mp4", "audio/x-m4a"}


def _check_format(value, location, allowed, expected):
    if isinstance(value, str):
        if not value.startswith("data:"):
            return
        mime = value[5:].partition(",")[0].partition(";")[0].lower()
    else:
        mime = input_mime(value)
    if mime not in allowed:
        raise FieldRuleError(
            "{0} uses {mime}. Supply a {expected} input.",
            location,
            mime=mime or "an unknown format",
            expected=expected,
        )


def reference_video_formats(model):
    for index, video in enumerate(model.referenceVideos or ()):
        _check_format(video.uri, ("referenceVideos", index, "uri"), _MP4_MOV, "MP4 or MOV")


def hailuo_edit_formats(model):
    _check_format(model.promptVideo, "promptVideo", _MP4_MOV, "MP4 or MOV")
    reference_video_formats(model)


def _reference_audio_formats(model, allowed, expected):
    for index, audio in enumerate(model.referenceAudio or ()):
        _check_format(audio.uri, ("referenceAudio", index, "uri"), allowed, expected)


def muse_audio_formats(model):
    _reference_audio_formats(model, _MP3_WAV, "MP3 or WAV")


def pixverse_text_formats(model):
    reference_video_formats(model)
    _reference_audio_formats(model, _MP3_M4A_WAV, "MP3, M4A or WAV")


def pixverse_edit_formats(model):
    _check_format(model.promptVideo, "promptVideo", _MP4_MOV, "MP4 or MOV")
    pixverse_text_formats(model)


def _frame_positions(value):
    if isinstance(value, list):
        return [frame.position for frame in value]
    return ["first"] if value is not None else []


def _check_positions(positions, field, *, require_first=False):
    counts = Counter(positions)
    repeated = {position for position in ("first", "last") if counts[position] > 1}
    if repeated:
        locations = [
            (field, i, "position") for i, position in enumerate(positions) if position in repeated
        ]
        raise FieldRuleError(
            "{all_fields} contain duplicate positions. Keep at most one first and one last frame.",
            *locations,
        )
    if require_first and counts["last"] and not counts["first"]:
        raise FieldRuleError(
            "{0} requires a first frame when using a last frame. Add a first frame.",
            field,
        )
    return counts


def _check_image_mode(value, field, *, max_references=None):
    positions = _frame_positions(value)
    counts = _check_positions(positions, field)
    has_frames = any(positions)
    if counts[None] and has_frames:
        raise FieldRuleError(
            "{0} mixes keyframes and reference images. Supply either positioned frames "
            "or unpositioned reference images.",
            field,
        )
    if max_references is not None and counts[None] > max_references:
        raise FieldRuleError(
            "{0} accepts at most {maximum} reference images. Remove the extra images.",
            field,
            maximum=max_references,
        )
    return has_frames


def first_and_last(model):
    _check_positions(_frame_positions(model.promptImage), "promptImage", require_first=True)


def distinct_image_modes(model, *, max_references=None):
    _check_image_mode(model.promptImage, "promptImage", max_references=max_references)


def keyframes_without_other_media(model):
    if _check_image_mode(model.promptImage, "promptImage"):
        for field in ("referenceVideos", "referenceAudio"):
            if getattr(model, field):
                raise FieldRuleError.conflict("promptImage", field)


def wan_keyframe_ratio(model):
    if (
        any(_frame_positions(model.promptImage))
        and model.ratio
        and not model.ratio.startswith("auto_")
    ):
        raise FieldRuleError(
            "{0} with keyframes requires an automatic {1}. Choose an auto_ ratio.",
            "promptImage",
            "ratio",
        )


def hailuo_audio_references(model):
    if model.endpoint != "image_to_video":
        if model.referenceAudio and not model.references:
            if (
                model.endpoint == "text_to_video"
                and not model.referenceVideos
                and model.ratio in {None, "adaptive"}
            ):
                raise FieldRuleError(
                    "{0} requires {1}. Add an image to {1}, "
                    "or leave {0} empty and choose a concrete {2} such as 16:9.",
                    "referenceAudio",
                    "references",
                    "ratio",
                )
            raise FieldRuleError.requires("referenceAudio", "references")
        return
    if _check_image_mode(model.promptImage, "promptImage") and model.referenceAudio:
        raise FieldRuleError(
            "{1} requires unpositioned reference images in {0}. "
            "Remove the frame positions or the audio references.",
            "promptImage",
            "referenceAudio",
        )


def kling_multishot(model):
    settings = model.providerSettings
    if settings is None:
        return
    if settings.shotType == "intelligence" and not model.promptText:
        raise FieldRuleError(
            '{0} set to "intelligence" requires {1}. Add a prompt or change {0}.',
            ("providerSettings", "shotType"),
            "promptText",
        )
    if settings.multiPrompt and not 3 <= sum(shot.duration for shot in settings.multiPrompt) <= 15:
        raise FieldRuleError(
            "{0} must total 3 to 15 seconds. Adjust the segment durations.",
            ("providerSettings", "multiPrompt"),
        )


def kling_o3_references(model):
    references = model.references
    _check_image_mode(references, "references")
    reference_count = len(_frame_positions(references))
    if model.endpoint == "image_to_video":
        if len(_frame_positions(model.promptImage)) + reference_count > 7:
            raise FieldRuleError(
                "{0} and {1} accept at most seven images in total. Remove the extra images.",
                "promptImage",
                "references",
            )
    elif reference_count > 4:
        raise FieldRuleError(
            "{0} accepts at most four images. Remove the extra images.",
            "references",
        )


def kling_o3_edit_settings(model):
    if model.providerSettings.multiPrompt is not None:
        raise FieldRuleError(
            "{0} is unavailable when editing a video. Remove {0}.",
            ("providerSettings", "multiPrompt"),
        )


def kling_o3_last_frame(model):
    settings = model.providerSettings
    if settings is None or not settings.multiPrompt:
        return
    for field in ("promptImage", "references"):
        positions = _frame_positions(getattr(model, field))
        if "last" in positions:
            raise FieldRuleError(
                "{0} cannot be a last frame with {1}. "
                "Remove the last frame or the multi-shot prompt.",
                (field, positions.index("last"), "position"),
                ("providerSettings", "multiPrompt"),
            )


def kling4_frames(model):
    positions = _frame_positions(model.promptImage)
    counts = _check_positions(positions, "promptImage")
    if model.endpoint == "image_to_video" and counts["first"] != 1:
        raise FieldRuleError(
            "{0} must contain one first frame. Set one frame's position to first.",
            "promptImage",
        )
    if counts["middle"] > 8:
        raise FieldRuleError(
            "{0} accepts at most eight middle frames. Remove the extra middle frames.",
            "promptImage",
        )
    if len(positions) + len(model.references or ()) > 10:
        raise FieldRuleError(
            "{0} and {1} accept at most ten images in total. Remove the extra images.",
            "promptImage",
            "references",
        )


def kling_flash_image_count(model):
    if len(model.references or ()) > 9:
        raise FieldRuleError(
            "{0} and {1} accept at most ten images in total. Remove the extra reference images.",
            "promptImage",
            "references",
        )


def kling_flash_video_count(model):
    if len(model.referenceVideos or ()) > 4:
        raise FieldRuleError(
            "{0} counts toward the five-video limit. Supply at most four clips in {1}.",
            "videoUri",
            "referenceVideos",
        )


def kling_image_prompt(model):
    if not model.promptText and model.references and model.referenceVideos:
        raise FieldRuleError(
            "{0} and {2} require {1}. Write a value in {1}, or leave both {0} and {2} empty.",
            "references",
            "promptText",
            "referenceVideos",
        )
    for field in ("references", "referenceVideos"):
        if getattr(model, field) and not model.promptText:
            raise FieldRuleError.requires(field, "promptText")


def kling_prompt_length(model):
    prompt = model.promptText
    maximum = 22000 if model.model_name == "kling_4_5" else 11000
    # The mixed-language weighting is unspecified. Count only non-ASCII
    # characters against the lower limit, even when the prompt also uses ASCII.
    if prompt and len(prompt) > maximum and sum(not c.isascii() for c in prompt) > maximum:
        raise FieldRuleError(
            "{0} is too long. Shorten {0} to at most {maximum} non-English characters.",
            "promptText",
            maximum=maximum,
        )


def kling_hdr(model):
    if not model.hdr:
        return
    if model.ratio not in {
        "1920:1080",
        "1080:1920",
        "1440:1440",
        "2200:940",
        "3840:2160",
        "2160:3840",
        "2880:2880",
        "4396:1884",
        "auto_1080p",
        "auto_4k",
    }:
        raise FieldRuleError(
            "{0} requires a 1080p or 4K {1}. Choose a supported resolution or turn HDR off.",
            "hdr",
            "ratio",
        )


def kling45_last_frame(model):
    positions = _frame_positions(model.promptImage)
    _check_positions(positions, "promptImage")
    if "last" in positions and not model.promptText:
        raise FieldRuleError(
            "{0} specifies a last frame. Add a prompt in {1} or remove the last frame.",
            ("promptImage", positions.index("last"), "position"),
            "promptText",
        )


def kling45_frame_formats(model):
    if isinstance(model.promptImage, list):
        for index, image in enumerate(model.promptImage):
            _check_format(image.uri, ("promptImage", index, "uri"), _JPEG_PNG, "JPEG or PNG")
    else:
        _check_format(model.promptImage, "promptImage", _JPEG_PNG, "JPEG or PNG")


def _draft_parameters(model, allowed):
    if model.draftTaskId:
        for field in sorted(model.model_fields_set - allowed):
            raise FieldRuleError.conflict("draftTaskId", field)


def kling45_draft(model):
    _draft_parameters(model, {"draftTaskId"})


def seedance_draft(model):
    allowed = {"draftTaskId", "enhanceResolution", "outputFormat"}
    _draft_parameters(model, allowed)
    if model.enhanceResolution and not model.draftTaskId:
        if model.model_fields_set - allowed:
            raise FieldRuleError(
                "{0} requires {1}. Submit a separate job with only {0} and {1}, "
                "or leave {0} empty.",
                "enhanceResolution",
                "draftTaskId",
            )
        raise FieldRuleError.requires("enhanceResolution", "draftTaskId")


def seedance_preview_format(model):
    if model.draft and model.outputFormat == "mov":
        raise FieldRuleError(
            "{0} previews require MP4. Set {1} to mp4 or turn off {0}.",
            "draft",
            "outputFormat",
        )


def _edit_auto_duration(model):
    if model.mode == "edit" and model.duration != "auto":
        raise FieldRuleError(
            '{0} requires {1} to be "auto" in edit mode. Set {1} to "auto".',
            "mode",
            "duration",
        )


def seedance_video_mode(model):
    if model.mode in {"extend", "edit"}:
        if not model.promptText:
            fields = ["mode", "promptText"]
            edits = ["Write a value in {1}"]
            if "ratio" in model.model_fields_set:
                fields.append("ratio")
                edits.append("omit {2}")
            if model.mode == "edit" and model.duration != "auto":
                edits.append(f'set {{{len(fields)}}} to "auto"')
                fields.append("duration")
            if len(fields) > 2:
                correction = " and ".join(edits)
                raise FieldRuleError(
                    '{0} "{mode}" requires {1}. ' + correction + ', or set {0} to "reference".',
                    *fields,
                    mode=model.mode,
                )
            raise FieldRuleError.requires("mode", "promptText")
        if "ratio" in model.model_fields_set:
            raise FieldRuleError.conflict("mode", "ratio")
    _edit_auto_duration(model)


def gemini_video_mode(model):
    if model.mode in {"extend", "edit"}:
        if "ratio" in model.model_fields_set:
            raise FieldRuleError(
                "{0} uses resolution in edit and extend mode. Remove {1}.", "mode", "ratio"
            )
    elif "resolution" in model.model_fields_set:
        raise FieldRuleError("{0} uses ratio in reference mode. Remove {1}.", "mode", "resolution")
    if model.mode == "extend" and model.references:
        raise FieldRuleError.conflict("mode", "references")
    _edit_auto_duration(model)


def grok_visual_references(model):
    if model.referenceAudio and not model.references:
        if model.resolution == "1080p":
            raise FieldRuleError(
                '{0} requires {1}. Add an image to {1} and set {2} to "480p" or "720p", '
                "or leave {0} empty.",
                "referenceAudio",
                "references",
                "resolution",
            )
        raise FieldRuleError.requires("referenceAudio", "references")
    if model.references and model.resolution == "1080p":
        raise FieldRuleError(
            "{0} limit {1} to 720p. Choose 480p or 720p, or remove the references.",
            "references",
            "resolution",
        )


def happywan_video_mode(model):
    if model.mode == "edit" and "duration" in model.model_fields_set:
        raise FieldRuleError.conflict("mode", "duration")
    if model.mode in {"extend", "edit"} and model.ratio and not model.ratio.startswith("auto_"):
        raise FieldRuleError(
            "{0} requires an automatic {1} in edit or extend mode. Choose an auto_ ratio.",
            "mode",
            "ratio",
        )
    if model.mode in {"extend", "edit"} and model.referenceVideos:
        raise FieldRuleError.conflict("mode", "referenceVideos")
    if model.mode == "extend":
        for field in ("references", "referenceAudio"):
            if getattr(model, field):
                raise FieldRuleError.conflict("mode", field)


def happywan_prime_hdr(model):
    if model.dynamicRange == "hdr" and model.ratio not in HAPPYWAN_4K_RATIOS:
        raise FieldRuleError(
            "{0} requires a 4K {1}. Choose a supported 4K resolution or use sdr.",
            "dynamicRange",
            "ratio",
        )


def happywan_prime_frame_ratio(model):
    if model.ratio in {"3840:2160", "4096:2160"} and any(_frame_positions(model.promptImage)):
        raise FieldRuleError(
            "{0} cannot use this 4K {1} with keyframes. Choose another ratio or supply "
            "unpositioned reference images.",
            "promptImage",
            "ratio",
        )


def hailuo_adaptive_ratio(model):
    if model.references or model.referenceVideos:
        return
    if model.ratio == "adaptive" or (model.model_name == "hailuo3" and model.ratio is None):
        raise FieldRuleError(
            "{0} cannot be {value} without visual references. Choose a concrete ratio such as "
            "16:9, add an image to {1}, or add a video to {2}.",
            "ratio",
            "references",
            "referenceVideos",
            value=model.ratio or "omitted",
        )


def pixverse_visual_references(model):
    if getattr(model, "promptVideo", None) or model.references or model.referenceVideos:
        return
    if model.ratio == "auto":
        raise FieldRuleError(
            "{0} cannot be auto without image or video references. Add {1} or {2}, or "
            "choose a concrete ratio.",
            "ratio",
            "references",
            "referenceVideos",
        )
    if model.referenceAudio:
        raise FieldRuleError(
            "{0} requires a visual reference. Add {1} or {2}, or remove the audio references.",
            "referenceAudio",
            "references",
            "referenceVideos",
        )


def pixverse_image_tags(model):
    tags = [image.tag for image in model.references or ()]
    counts = Counter(tags)
    duplicates = [
        ("references", i, "tag")
        for i, tag in enumerate(tags)
        if tag is not None and counts[tag] > 1
    ]
    if duplicates:
        raise FieldRuleError(
            "{all_fields} contain duplicate image tags. Use unique tags or omit them.",
            *duplicates,
        )


def _prompt_length(model, encoding, maximum, unit, *, bytes_per_unit=1):
    if model.promptText and len(model.promptText.encode(encoding)) > maximum * bytes_per_unit:
        raise FieldRuleError(
            "{0} exceeds the provider's length limit. Use at most {maximum} {unit}.",
            "promptText",
            maximum=maximum,
            unit=unit,
        )


def happyhorse_prompt_length(model):
    _prompt_length(model, "utf-16-le", 2500, "UTF-16 code units", bytes_per_unit=2)


def pixverse_prompt_length(model):
    _prompt_length(model, "utf-8", 2048, "UTF-8 bytes")


def aleph_keyframes(model):
    frames = model.keyframes or ()
    locations = tuple(("keyframes", index, "range") for index in range(len(frames)))
    if any(frame.range is not None for frame in frames) and any(
        frame.range is None for frame in frames
    ):
        raise FieldRuleError(
            "{all_fields} must all specify edit windows or all omit them. "
            "Add all the missing windows or remove the existing ones.",
            *locations,
        )
    if not frames or frames[0].range is None:
        return
    for index, frame in enumerate(frames):
        window = frame.range
        if window.end_seconds <= window.start_seconds:
            raise FieldRuleError(
                "{0} must be later than {1}. Set the end after the start.",
                (*locations[index], "end_seconds"),
                (*locations[index], "start_seconds"),
            )
        timestamp = getattr(frame, "seconds", None)
        if timestamp is not None and not window.start_seconds <= timestamp < window.end_seconds:
            raise FieldRuleError(
                "{0} is outside {1}. Set a timestamp inside the edit window, before its end.",
                ("keyframes", index, "seconds"),
                locations[index],
            )
    _check_aleph_duration(frames)


def _check_aleph_duration(frames):
    lower = {}
    upper = {}
    conflicts = set()
    for index, frame in enumerate(frames):
        if hasattr(frame, "seconds"):
            lower[index] = Fraction(str(frame.seconds))
            continue

        # Every frame uses the same 2–30 second input. For a relative frame,
        # start <= at * duration < end. Compare decimal fractions exactly so
        # two windows that just touch cannot admit a spurious duration.
        window = frame.range
        at = Fraction(str(frame.at))
        if window.start_seconds > 30 * at or window.end_seconds <= 2 * at:
            conflicts.add(index)
        elif at:
            lower[index] = window.start_seconds / at
            upper[index] = window.end_seconds / at

    for i, minimum in lower.items():
        for j, limit in upper.items():
            if minimum >= limit:
                conflicts.update((i, j))
    if conflicts:
        fields = []
        for index in sorted(conflicts):
            if hasattr(frames[index], "seconds"):
                fields.append(("keyframes", index, "seconds"))
            else:
                fields.extend((("keyframes", index, "at"), ("keyframes", index, "range")))
        raise FieldRuleError(
            "{all_fields} cannot fit one input duration of 2 to 30 seconds. "
            "Adjust the timestamps or edit windows so each timestamp falls inside its "
            "window, before the end.",
            *fields,
        )


def _prores_format(model, format_name):
    if model.proresProfile and model.outputFormat != format_name:
        raise FieldRuleError(
            "{0} requires {1} set to {format_name}. "
            "Change the output format or remove the profile.",
            "proresProfile",
            "outputFormat",
            format_name=format_name,
        )


def aleph_prores_format(model):
    _prores_format(model, "prores")


def ruby_prores_format(model):
    _prores_format(model, "hdr_prores")
