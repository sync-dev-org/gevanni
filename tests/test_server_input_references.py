"""Check a job's input references through the public server operations only."""

from pathlib import Path

import pytest

from gevanni.server import create_standard_app, input_reference_issues

TestClient = pytest.importorskip("fastapi.testclient").TestClient
pytest.importorskip("python_multipart")

HTTPS = "https://images.test/photo.png"
KLING = "kling/v4/flash/reference-to-video"
UPLOADED = {
    "cache_id": "uploaded",
    "digest": "sha256:" + "a" * 64,
    "filename": "photo.png",
    "mime_type": "image/png",
}


@pytest.mark.req("SP-GEVANNI-122")
@pytest.mark.req("SP-GEVANNI-229")
@pytest.mark.parametrize(
    "reference",
    [
        pytest.param("https://images.test:abc/photo.png", id="broken-url"),
        pytest.param(f" {HTTPS}", id="padded-url"),
        pytest.param("photo.png", id="local-path"),
    ],
)
def test_reference_issues_match_the_standard_validation_route(tmp_path, reference):
    """Direct, nested and matrix references get the standard server's locations and messages."""

    def elements(value):
        return [{"reference_image_urls": [HTTPS, value]}]

    job = {
        "app_id": KLING,
        "parameters": {
            "prompt": "Bird",
            "start_image_url": reference,
            "elements": elements(reference),
        },
        "matrix_axes": {
            "mode": "cartesian",
            "axes": [
                {"field": "elements", "values": [elements(HTTPS), elements(reference)]},
                {
                    "fields": ["prompt", "start_image_url"],
                    "value_set": [["Bird", HTTPS], ["Owl", reference]],
                },
            ],
        },
    }
    issues = input_reference_issues("fal", job)
    assert {issue.location for issue in issues} == {
        ("start_image_url",),
        ("elements", 0, "reference_image_urls", 1),
        ("matrix_axes", "axes", 0, "values", 1, 0, "reference_image_urls", 1),
        ("matrix_axes", "axes", 1, "value_set", 1, 1),
    }
    with TestClient(create_standard_app(tmp_path)) as client:
        response = client.post("/api/providers/fal/jobs/validate", json=job)
    assert response.status_code == 422, response.text
    assert response.json()["error"]["issues"] == [
        {"location": list(issue.location), "message": issue.message} for issue in issues
    ]


@pytest.mark.req("SP-GEVANNI-122")
@pytest.mark.req("SP-GEVANNI-229")
@pytest.mark.parametrize(
    "provider,app_id,field,reference",
    [
        pytest.param("fal", KLING, "start_image_url", HTTPS, id="url"),
        pytest.param("fal", KLING, "start_image_url", "data:image/png;base64,YQ==", id="data-uri"),
        pytest.param("fal", KLING, "start_image_url", UPLOADED, id="uploaded-input"),
        pytest.param(
            "runway",
            "image_to_video/gen4_turbo",
            "promptImage",
            "runway://supplied-reference",
            id="provider-reference",
        ),
    ],
)
def test_accepted_references_have_no_issues(provider, app_id, field, reference):
    """An accepted reference has no issue where a local path in the same field has one."""

    def issues(value):
        job = {
            "app_id": app_id,
            "parameters": {field: value},
            "matrix_axes": {"mode": "cartesian", "axes": [{"field": field, "values": [value]}]},
        }
        return input_reference_issues(provider, job)

    assert issues(reference) == ()
    assert [issue.location for issue in issues("photo.png")] == [
        (field,),
        ("matrix_axes", "axes", 0, "values", 0),
    ]


@pytest.mark.req("SP-GEVANNI-122")
@pytest.mark.req("SP-GEVANNI-229")
def test_a_local_path_is_reported_without_accessing_the_file(tmp_path, monkeypatch):
    """A missing file and an existing file get the same issue, and neither is accessed."""
    existing = tmp_path / "photo.png"
    existing.write_bytes(b"image")

    def no_access(*args, **kwargs):
        pytest.fail("Checking input references must not access local files")

    def issues(path):
        job = {"app_id": KLING, "parameters": {"start_image_url": str(path)}}
        return input_reference_issues("fal", job)

    with monkeypatch.context() as guard:
        for method in ("resolve", "stat", "lstat", "is_file", "exists", "open", "read_bytes"):
            guard.setattr(Path, method, no_access)
        missing = issues(tmp_path / "missing.png")
        assert missing == issues(existing)
    (issue,) = missing
    assert issue.location == ("start_image_url",)
