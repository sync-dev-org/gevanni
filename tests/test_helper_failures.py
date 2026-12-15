"""Optional media helpers skip unsupported work and preserve independent JSON output."""

import json
import subprocess
import sys

import pytest
from test_helper_operations import image_bytes

from gevanni.helper import write_contact_sheet, write_result_json


@pytest.mark.req("SP-GEVANNI-54")
@pytest.mark.parametrize(
    "other_mime", [None, "video/mp4", "audio/mpeg"], ids=["one-image", "mixed-video", "mixed-audio"]
)
def test_contact_sheet_skips_one_image_or_mixed_audio_and_video(tmp_path, other_mime):
    """A single still, or a batch containing audio/video, produces no sheet or failure warning."""
    first = tmp_path / "first.png"
    first.write_bytes(image_bytes())
    paths, mimes = [first], ["image/png"]
    if other_mime:
        other = tmp_path / "other.bin"
        other.write_bytes(b"media")
        paths.append(other)
        mimes.append(other_mime)
    target = tmp_path / "contact.jpg"
    before = [p.read_bytes() for p in paths]
    report = write_contact_sheet(paths, path=target, mime_types=mimes)
    assert report.paths == () and report.warnings == ()
    assert not target.exists()
    assert [p.read_bytes() for p in paths] == before


@pytest.mark.req("SP-GEVANNI-54")
@pytest.mark.req("SP-GEVANNI-57")
def test_contact_sheet_decode_failure_returns_warning_without_publishing(tmp_path):
    """An undecodable still fails visibly without writing output or changing its source bytes."""
    paths = [tmp_path / "first.png", tmp_path / "second.png"]
    for p in paths:
        p.write_bytes(b"not a decodable image")
    target = tmp_path / "contact.jpg"
    report = write_contact_sheet(paths, path=target, mime_types=["image/png", "image/png"])
    assert report.paths == ()
    assert len(report.warnings) == 1
    assert report.warnings[0].file_path == target
    assert "contact sheet" in report.warnings[0].message
    assert not target.exists()
    assert all(p.read_bytes() == b"not a decodable image" for p in paths)


@pytest.mark.req("SP-GEVANNI-57")
def test_non_json_record_warns_without_replacing_existing_destination(tmp_path):
    """Non-JSON values are a reported helper failure and preserve an existing caller file."""
    target = tmp_path / "result.json"
    target.write_bytes(b"keep existing bytes")
    report = write_result_json({"unsupported": object()}, path=target)
    assert report.paths == () and len(report.warnings) == 1
    assert report.warnings[0].file_path == target
    assert "JSON" in report.warnings[0].message
    assert target.read_bytes() == b"keep existing bytes"


@pytest.mark.req("SP-GEVANNI-56")
@pytest.mark.req("SP-GEVANNI-57")
@pytest.mark.req("SP-GEVANNI-97")
@pytest.mark.parametrize("output", ["JSON", "PNG"])
@pytest.mark.parametrize("case", ["dict", "mapping", "updated_model", "shared", "nan"])
def test_nonfinite_parameters_warn_and_preserve_existing_output(
    tmp_path, output, case, topaz_express_job
):
    """A frame rate or nested number outside JSON leaves the caller's file or image intact."""
    from collections import UserDict

    from gevanni.core import Job, default_registry
    from gevanni.helper import embed_result_metadata

    provider = next(p for p in default_registry().all() if p.name == "topaz")
    app_id = topaz_express_job["app_id"]
    parameters = {**topaz_express_job["parameters"], "output_frame_rate": float("inf")}
    if case == "updated_model":
        # A caller can update a validated model without revalidating its values.
        validated = provider.validate(Job(**topaz_express_job))
        parameters = validated.model_copy(update={"output_frame_rate": float("inf")})
    elif case == "mapping":
        parameters = UserDict(parameters)
    elif case == "shared":
        shared = {"rate": parameters.pop("output_frame_rate")}
        parameters["values"] = [shared, shared]
    elif case == "nan":
        parameters["output_frame_rate"] = float("nan")
    record = {
        "app_id": app_id,
        "parameters": parameters,
        "generator": {"provider": provider.name, "model": app_id},
        "input_files": [],
        "results": [{}],
    }
    if output == "JSON":
        path = tmp_path / "result.json"
        path.write_bytes(b'{"keep":1}')
        report = write_result_json(record, path=path)
        assert report.paths == () and len(report.warnings) == 1
        assert report.warnings[0].file_path == path
        assert path.read_bytes() == b'{"keep":1}'
    else:
        original = image_bytes(output)
        embedded = embed_result_metadata(original, record)
        assert len(embedded.warnings) == 1 and embedded.data == original


@pytest.mark.req("SP-GEVANNI-54")
@pytest.mark.req("SP-GEVANNI-57")
def test_missing_media_extra_does_not_disable_result_json(tmp_path):
    """Preview warnings from missing media dependencies do not prevent independent JSON output."""
    first, second = tmp_path / "first.png", tmp_path / "second.png"
    first.write_bytes(image_bytes())
    second.write_bytes(image_bytes())
    script = """
import importlib.abc, json, sys
from pathlib import Path
class MissingMedia(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, *args):
        if fullname.split('.')[0] in {'cv2', 'numpy', 'PIL'}:
            raise ModuleNotFoundError(fullname, name=fullname)
sys.meta_path.insert(0, MissingMedia())
from gevanni.helper import write_contact_sheet, write_thumbnail, write_comparison, write_result_json
root = Path(sys.argv[1])
first, second = root / 'first.png', root / 'second.png'
reports = [write_contact_sheet([first, second], path=root / 'sheet.jpg'),
           write_thumbnail(first, path=root / 'thumb.jpg'),
           write_comparison(first, second, path=root / 'comparison.jpg')]
assert all(r.paths == () and len(r.warnings) == 1 for r in reports)
assert all('gevanni[media]' in r.warnings[0].message for r in reports)
record = write_result_json({'text': 'Bird'}, path=root / 'result.json')
assert record.warnings == () and record.paths == (root / 'result.json',)
assert json.loads(record.paths[0].read_text()) == {'text': 'Bird'}
assert not list(root.glob('*.jpg'))
"""
    result = subprocess.run(
        [sys.executable, "-c", script, str(tmp_path)], capture_output=True, text=True, timeout=10
    )
    assert result.returncode == 0, result.stderr
    assert json.loads((tmp_path / "result.json").read_text(encoding="utf-8")) == {"text": "Bird"}
    assert first.read_bytes() == second.read_bytes() == image_bytes()
