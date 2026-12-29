"""The REST models and schemas expose the Topaz release's documented inputs."""

import json
from pathlib import Path

import pytest
from input_schema import STORED_INPUT_SCHEMA
from server_fixtures import standard_app

TestClient = pytest.importorskip("fastapi.testclient").TestClient
pytest.importorskip("python_multipart")

FAL_OPENAPI = json.loads(
    (Path(__file__).parent / "fixtures/fal/topaz-video-openapi.json").read_text()
)["models"]
FAL_AUDIO_TOPAZ_OPENAPI = json.loads(
    (Path(__file__).parent / "fixtures/fal/audio-bit-depth-openapi.json").read_text()
)["models"]
KEYWORDS = ("type", "enum", "minimum", "maximum", "anyOf")
STRING = {"type": "string"}
BOOLEAN = {"type": "boolean"}
POSITIVE_INTEGER = {"type": "integer", "minimum": 1}
POSITIVE_NUMBER = {"type": "number", "exclusiveMinimum": 0}


def choices(*values):
    return {"type": "string", "enum": list(values)}


def nullable(*schemas, default=None):
    return {"anyOf": [*schemas, {"type": "null"}], "default": default}


def object_schema(properties, *required):
    schema = {"type": "object", "properties": properties, "additionalProperties": False}
    if required:
        schema["required"] = list(required)
    return schema


# Topaz Image and Video Request Parameters and the Create Video Request OpenAPI,
# retrieved on 2026-12-21. gevanni flattens source, output and notifications; it
# derives provider-required metadata from source_path and supplies required audio
# transfer when omitted. A null container/profile lets the selected encoder
# choose its defaults. Stored input objects follow SP-GEVANNI-106.
IMAGE_PROPERTIES = {
    "source_path": nullable(STRING, STORED_INPUT_SCHEMA),
    "source_url": nullable(STRING),
    "source_id": nullable(STRING),
    "output_height": nullable(POSITIVE_INTEGER | {"maximum": 32000}),
    "output_width": nullable(POSITIVE_INTEGER | {"maximum": 32000}),
    "crop_to_fill": BOOLEAN | {"default": False},
    "output_format": choices("jpeg", "jpg", "png", "tiff", "tif") | {"default": "jpeg"},
    "webhook_url": nullable(STRING),
}
AUDIO_TRANSFER = choices("Copy", "Convert", "None")
EXTERNAL_STORAGE = nullable({"$ref": "#/$defs/ExternalStorage"})
VIDEO_PROPERTIES = {
    "source_path": {"anyOf": [STRING, STORED_INPUT_SCHEMA]},
    "destination_external": EXTERNAL_STORAGE,
    "source_container": nullable(
        choices(
            "3gp",
            "avi",
            "dv",
            "flv",
            "m1v",
            "m2t",
            "m2ts",
            "m2v",
            "m4v",
            "mkv",
            "mov",
            "mp4",
            "mpeg",
            "mpg",
            "mts",
            "mxf",
            "ser",
            "ts",
            "vob",
            "webm",
            "wmv",
        )
    ),
    "source_size": nullable(POSITIVE_INTEGER | {"exclusiveMaximum": 100_000_000_000}),
    "duration": nullable(POSITIVE_NUMBER),
    "frame_count": nullable(POSITIVE_INTEGER),
    "frame_rate": nullable(POSITIVE_NUMBER),
    "input_width": nullable(POSITIVE_INTEGER),
    "input_height": nullable(POSITIVE_INTEGER),
    "output_width": POSITIVE_INTEGER,
    "output_height": POSITIVE_INTEGER,
    "output_container": nullable(choices("mp4", "mov", "mkv")),
    "audio_codec": choices("AAC", "AC3", "PCM") | {"default": "AAC"},
    "audio_transfer": AUDIO_TRANSFER | {"default": "Copy"},
    "audio_bitrate": nullable(STRING),
    "output_frame_rate": nullable(POSITIVE_NUMBER),
    "dynamic_compression_level": nullable(choices("Low", "Mid", "High"), default="High"),
    "video_bitrate": {"anyOf": [STRING | {"pattern": r"^[0-9]+[km]$"}, {"type": "null"}]},
    "video_encoder": nullable(choices("AV1", "H264", "H265", "ProRes", "VP9"), default="H265"),
    "video_profile": nullable(STRING),
    "crop_to_fit": nullable(BOOLEAN),
    "webhook_url": nullable(STRING),
}
VIDEO_DEFINITIONS = {
    "ExternalStorage": object_schema(
        {
            "provider": STRING | {"const": "s3", "default": "s3"},
            "presigned_url": nullable(STRING),
            "bucket_name": nullable(STRING),
            "key": nullable(STRING),
            "aws_credentials": nullable({"$ref": "#/$defs/S3Credentials"}),
        }
    ),
    "S3Credentials": object_schema(
        {
            "role_arn": STRING,
            "external_id": STRING,
            "duration": nullable(POSITIVE_INTEGER),
        },
        "role_arn",
        "external_id",
    ),
}
EXPRESS_PROPERTIES = {
    "source_path": nullable(STRING, STORED_INPUT_SCHEMA),
    "source_external": EXTERNAL_STORAGE,
    "source_size": nullable(POSITIVE_INTEGER),
    "audio_transfer": AUDIO_TRANSFER | {"default": "None"},
}
FRACTION = {"type": "number", "minimum": 0, "maximum": 1, "default": 0.5}
SHARPNESS = {"type": "integer", "minimum": 1, "maximum": 5, "default": 5}
TOPAZ_IMAGES = {
    "topaz/wonder-4": {},
    "topaz/standard-2": {
        **dict.fromkeys(("sharpen", "fix_compression", "denoise"), FRACTION),
        "subject_detection": choices("All", "Foreground", "Background") | {"default": "All"},
        "face_enhancement": BOOLEAN | {"default": True},
        "face_enhancement_strength": FRACTION | {"default": 0.8},
        "face_enhancement_creativity": FRACTION | {"default": 0},
    },
}
TOPAZ_VIDEOS = {
    "topaz/starlight-2.7": {
        "sharpness": SHARPNESS,
        "output_width": POSITIVE_INTEGER | {"maximum": 4096},
        "output_height": POSITIVE_INTEGER | {"maximum": 4096},
        "crop_to_fit": nullable(BOOLEAN | {"const": False}),
    },
    "topaz/starlight-fast-3": {},
    "topaz/hyperion-3-hdr": {
        "video_encoder": nullable(choices("H265", "ProRes", "EXR"), default="H265"),
    },
}


TOPAZ_BIT_DEPTH = json.loads(
    (Path(__file__).parent / "fixtures/topaz-bit-depth-denoise-max.json").read_text()
)


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    with TestClient(standard_app(tmp_path_factory.mktemp("topaz-model-schemas"))) as client:
        yield client


def schema_for(client, provider, app_id):
    result = client.get(f"/api/providers/{provider}/schema", params={"model": app_id})
    assert result.status_code == 200, result.json()
    return result.json()


def without_annotations(schema):
    if isinstance(schema, list):
        return [without_annotations(item) for item in schema]
    if isinstance(schema, dict):
        return {
            key: without_annotations(value)
            for key, value in schema.items()
            if key not in {"title", "description", "ui"}
        }
    return schema


@pytest.mark.req("SP-GEVANNI-222")
@pytest.mark.parametrize("app_id", FAL_OPENAPI)
def test_fal_topaz_schemas_match_the_openapi_fields_and_keep_existing_defaults(client, app_id):
    """The 2026-12-21 fal queue OpenAPI defines fields, types, enums, ranges and required inputs."""
    schema = schema_for(client, "fal", app_id)
    reference = FAL_OPENAPI[app_id]
    assert schema["required"] == reference["required"]
    assert schema["properties"].keys() == reference["properties"].keys()
    for field, expected in reference["properties"].items():
        actual = schema["properties"][field]
        if field == "video_url":
            assert actual["anyOf"] == [expected, STORED_INPUT_SCHEMA]
            continue
        assert {key: actual[key] for key in KEYWORDS if key in actual} == {
            key: expected[key] for key in KEYWORDS if key in expected
        }

    defaults = {
        "topaz/upscale/video/generative": {
            "enable_safety_checker": True,
            "model": "Starlight Precise 2.6",
            "upscale_factor": 2,
            "target_fps": None,
            "softness": None,
            "H264_output": False,
        },
        "topaz/sdr-to-hdr/video": {"enable_safety_checker": True, "output_format": "mp4"},
    }[app_id]
    for field, expected in reference["properties"].items():
        if field in defaults or "default" in expected:
            assert schema["properties"][field]["default"] == defaults.get(
                field, expected.get("default")
            )


@pytest.mark.req("SP-GEVANNI-222")
@pytest.mark.parametrize("app_id", FAL_AUDIO_TOPAZ_OPENAPI)
def test_fal_audio_and_bit_depth_rest_schemas_match_openapi(client, app_id):
    """The fal queue OpenAPI (2026-12-29) defines the six audio and Bit Depth job schemas."""
    reference = FAL_AUDIO_TOPAZ_OPENAPI[app_id]
    schema = schema_for(client, "fal", app_id)
    assert sorted(schema.get("required", [])) == sorted(reference["required"])
    assert schema["properties"].keys() == reference["properties"].keys()

    def contract(field):
        supported = set(KEYWORDS) | {"minLength", "maxLength", "minItems", "maxItems", "items"}
        return {
            key: [contract(member) for member in value]
            if key == "anyOf"
            else contract(value)
            if key == "items"
            else value
            for key, value in field.items()
            if key in supported
        }

    for name, expected in reference["properties"].items():
        actual = schema["properties"][name]
        if name == "video_url":
            assert actual["anyOf"] == [expected, STORED_INPUT_SCHEMA]
        else:
            assert contract(actual) == {
                key: value for key, value in expected.items() if key != "default"
            }
            # gevanni may expose null as the default for an omitted nullable field.
            assert actual.get("default") == expected.get("default")


@pytest.mark.req("SP-GEVANNI-223")
def test_denoise_max_rest_schema_uses_the_source_size(client):
    """The Topaz Denoise Max and Image Request Parameters pages (2026-12-29) define its inputs."""
    actual = schema_for(client, "topaz", "topaz/denoise-max")
    shared_fields = {
        name: value
        for name, value in IMAGE_PROPERTIES.items()
        if name not in {"output_height", "output_width", "crop_to_fill"}
    }
    properties = shared_fields | TOPAZ_BIT_DEPTH["models"]["topaz/denoise-max"]
    assert without_annotations(actual) == without_annotations(object_schema(properties))


@pytest.mark.req("SP-GEVANNI-223")
def test_topaz_lists_the_new_models_with_separate_express_ids(client):
    """The Topaz list includes the documented image models and both IDs for each video model."""
    response = client.get("/api/providers/topaz/models")
    assert response.status_code == 200
    assert set(response.json()["models"]) >= (
        TOPAZ_IMAGES.keys()
        | TOPAZ_VIDEOS.keys()
        | {f"{app}/express" for app in TOPAZ_VIDEOS}
        | TOPAZ_BIT_DEPTH["models"].keys()
        | {"topaz/hyperion-3-bit-depth/express"}
    )


@pytest.mark.req("SP-GEVANNI-223")
@pytest.mark.parametrize("app_id", TOPAZ_IMAGES)
def test_topaz_image_schemas_match_the_model_parameters(client, app_id):
    """Topaz's model docs define the shared and model-specific inputs.

    The Wonder 4 page was read on 2026-12-21 and the Standard 2 page on 2026-12-25.
    """
    actual = schema_for(client, "topaz", app_id)
    expected = object_schema(IMAGE_PROPERTIES | TOPAZ_IMAGES[app_id])
    assert without_annotations(actual) == without_annotations(expected)


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-223")
@pytest.mark.parametrize("app_id", TOPAZ_IMAGES)
def test_topaz_image_output_limit_uses_both_dimensions_when_supplied(client, app_id):
    """Wonder 4 and Standard 2 allow up to 256 MP or a single output dimension."""

    def validate(**dimensions):
        return client.post(
            "/api/providers/topaz/jobs/validate",
            json={"app_id": app_id, "parameters": {"source_id": "sample", **dimensions}},
        )

    assert validate(output_width=32000).status_code == 200
    assert validate(output_height=32000).status_code == 200
    assert validate(output_width=32000, output_height=7999).status_code == 200
    assert validate(output_width=32000, output_height=8000).status_code == 200
    response = validate(output_width=32000, output_height=8001)
    assert response.status_code == 422, response.json()
    issues = response.json()["error"]["issues"]
    assert [issue["location"] for issue in issues] == [["output_width"], ["output_height"]]
    (message,) = {issue["message"] for issue in issues}
    assert "output_width" in message and "output_height" in message
    assert "Lower" in message and "256 MP" in message


@pytest.mark.req("SP-GEVANNI-223")
@pytest.mark.parametrize("app_id", (*TOPAZ_VIDEOS, "topaz/hyperion-3-bit-depth"))
@pytest.mark.parametrize("express", (False, True))
def test_topaz_video_schemas_match_the_model_and_endpoint_parameters(client, app_id, express):
    """The video docs (2026-12-21 and 2026-12-29) define the shared and model-specific inputs."""
    actual = schema_for(client, "topaz", app_id + ("/express" if express else ""))
    model_properties = TOPAZ_VIDEOS.get(app_id, TOPAZ_BIT_DEPTH["models"].get(app_id))
    properties = VIDEO_PROPERTIES | model_properties
    required = ("output_width", "output_height")
    if express:
        properties |= EXPRESS_PROPERTIES
    else:
        required = ("source_path", *required)
    expected = object_schema(properties, *required) | {"$defs": VIDEO_DEFINITIONS}
    assert without_annotations(actual) == without_annotations(expected)


def upload_video(client, name, data):
    response = client.post("/api/uploads", files={"file": (name, data, "video/mp4")})
    assert response.status_code == 201
    return response.json()["input"]


@pytest.fixture(scope="module")
def video_input(client):
    return upload_video(client, "clip.mp4", b"video")


def validate_video_format(client, video_input, app_id, **encoding):
    return client.post(
        "/api/providers/topaz/jobs/validate",
        json={
            "app_id": app_id,
            "parameters": {
                "source_path": video_input,
                "source_container": "mp4",
                "source_size": 5,
                "duration": 1.5,
                "frame_count": 36,
                "frame_rate": 24,
                "input_width": 640,
                "input_height": 360,
                "output_width": 640,
                "output_height": 360,
                **encoding,
            },
        },
    )


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-223")
@pytest.mark.parametrize("app_id", TOPAZ_VIDEOS)
def test_topaz_normal_video_limits_declared_source_size(client, video_input, app_id):
    """The normal video request accepts 1 to 99,999,999,999 bytes in source_size."""
    for size in (1, 99_999_999_999):
        response = validate_video_format(client, video_input, app_id, source_size=size)
        assert response.status_code == 200, response.json()
    for size in (0, 100_000_000_000, 100_000_000_001):
        response = validate_video_format(client, video_input, app_id, source_size=size)
        assert response.status_code == 422, response.json()
        (issue,) = response.json()["error"]["issues"]
        assert issue["location"] == ["source_size"]


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("app_id", [*TOPAZ_VIDEOS, "topaz/proteus"])
@pytest.mark.parametrize("data", [b"video", b""], ids=["undecodable", "empty"])
def test_unreadable_topaz_video_points_to_the_uploaded_source(client, data, app_id):
    """When the server cannot decode a video, it explains how to replace the input."""
    pytest.importorskip("cv2")
    video_input = upload_video(client, "clip.mp4", data)
    response = client.post(
        "/api/providers/topaz/jobs/validate",
        json={
            "app_id": app_id,
            "parameters": {"source_path": video_input, "output_width": 640, "output_height": 360},
        },
    )
    assert response.status_code == 422, response.json()
    (issue,) = response.json()["error"]["issues"]
    assert issue["location"] == ["source_path"]
    assert "source_path" in issue["message"]
    assert "readable video" in issue["message"]
    assert "/" not in issue["message"] and "\\" not in issue["message"]
    assert video_input["digest"] not in issue["message"]


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("app_id", [*TOPAZ_VIDEOS, "topaz/proteus"])
@pytest.mark.parametrize("suffix", ("", "/express"))
def test_unknown_topaz_video_container_can_be_supplied_explicitly(client, app_id, suffix):
    """An unknown file extension prompts for source_container before decoding the upload."""
    source = upload_video(client, "clip.blob", b"video")
    response = validate_video_format(client, source, app_id + suffix, source_container=None)
    assert response.status_code == 422, response.json()
    (issue,) = response.json()["error"]["issues"]
    assert issue["location"] == ["source_path"]
    assert "source_path" in issue["message"]
    assert "source_container" in issue["message"]
    assert "/" not in issue["message"] and "\\" not in issue["message"]
    assert source["digest"] not in issue["message"]
    assert validate_video_format(client, source, app_id + suffix).status_code == 200


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-223")
@pytest.mark.parametrize("app_id", TOPAZ_VIDEOS)
@pytest.mark.parametrize("suffix", ("", "/express"))
def test_topaz_video_rejects_an_output_rate_that_would_be_ignored(
    client, video_input, app_id, suffix
):
    """On 2026-12-21 all six requests completed with the source frame rate.

    For a 1s 320x180 clip at 24 fps, output.frameRate=30 and unchanged size,
    ffprobe measured 24 frames at 24 fps in each 320x180 MP4.
    Topaz request IDs for /video/ and /video/express, respectively:
    sl-2.7  01a297fb-04a2-7520-b22d-cb0997b672a4  01a297fc-05dd-76a3-a34a-8d6c141c106a
    slf-3   01a297fb-07ef-7753-8950-443d787fef95  01a297fc-07a1-7075-9a5d-22f5298d4273
    hyp-3   01a297fb-0a0a-77ba-be47-ca6fcc417c42  01a297fc-05c7-772f-b1eb-65ebec981e20
    """
    response = validate_video_format(client, video_input, app_id + suffix, output_frame_rate=30)
    assert response.status_code == 422, response.json()
    issues = response.json()["error"]["issues"]
    assert [item["location"] for item in issues] == [["output_frame_rate"], ["frame_rate"]]
    assert issues[0]["message"] == issues[1]["message"]
    assert "Leave output_frame_rate empty" in issues[0]["message"]
    assert "match frame_rate" in issues[0]["message"]
    corrected = validate_video_format(client, video_input, app_id + suffix, output_frame_rate=24)
    assert corrected.status_code == 200, corrected.json()


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-223")
@pytest.mark.parametrize("suffix", ("", "/express"))
@pytest.mark.parametrize("width,height", [(1280, 360), (640, 720), (1280, 720)])
def test_hyperion_rejects_output_dimensions_that_would_be_ignored(
    client, video_input, suffix, width, height
):
    """On 2026-12-21 hyp-3 completed requests for 640x360 from 320x180 at 24 fps.

    For /video/ (01a297fb-4961-76df-bb9e-54218f3b7756) and /video/express
    (01a297fc-4a35-74fa-bc00-589a86b7d8a7), ffprobe measured 320x180,
    24 frames at 24 fps in each one-second MP4.
    """
    app_id = "topaz/hyperion-3-hdr" + suffix
    response = validate_video_format(
        client, video_input, app_id, output_width=width, output_height=height
    )
    assert response.status_code == 422, response.json()
    issues = response.json()["error"]["issues"]
    fields = set()
    if width != 640:
        fields.update(("output_width", "input_width"))
    if height != 360:
        fields.update(("output_height", "input_height"))
    assert {tuple(item["location"]) for item in issues} == {(name,) for name in fields}
    (message,) = {item["message"] for item in issues}
    assert all(name in message for name in fields)
    assert "Set" in message and "640x360" in message
    assert validate_video_format(client, video_input, app_id).status_code == 200


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-223")
@pytest.mark.parametrize("suffix", ("", "/express"))
@pytest.mark.parametrize(
    ("model", "encoder", "profile", "container"),
    [
        ("hyperion-3-hdr", "H265", None, "mkv"),
        ("hyperion-3-hdr", "ProRes", "422 Proxy", "mov"),
        ("hyperion-3-hdr", "ProRes", "422 LT", "mov"),
        ("starlight-2.7", "H265", "Main", "mp4"),
        ("starlight-2.7", "H265", None, "mkv"),
        ("starlight-2.7", "ProRes", "422 Proxy", "mov"),
        ("starlight-2.7", "ProRes", "422 LT", "mov"),
    ],
)
def test_topaz_video_validation_accepts_formats_confirmed_by_the_api(
    client, video_input, suffix, model, encoder, profile, container
):
    """On 2026-12-21 the video API completed these requests with 640x360, 1.5s input.

    Hyperion H265/MKV (profile omitted) delivered Matroska with Main 10 HEVC.
    Starlight H265/Main/MP4 delivered 8-bit Main HEVC; H265/MKV (profile omitted)
    delivered Matroska with Main 10 HEVC. Both models delivered the requested
    ProRes Proxy or LT in MOV. Hyperion outputs used PQ/BT.2020.
    """
    response = validate_video_format(
        client,
        video_input,
        f"topaz/{model}{suffix}",
        video_encoder=encoder,
        video_profile=profile,
        output_container=container,
    )
    assert response.status_code == 200, response.json()


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-223")
@pytest.mark.parametrize("suffix", ("", "/express"))
def test_hyperion_h265_requires_the_main10_profile(client, video_input, suffix):
    """On 2026-12-21 Hyperion returned HTTP 200 for H265/Main/MP4 at 640x360.

    The job completed with 10-bit HEVC Main 10 and PQ/BT.2020 when it was
    asked to produce 8-bit Main. The validator identifies the ignored profile.
    """
    response = validate_video_format(
        client,
        video_input,
        f"topaz/hyperion-3-hdr{suffix}",
        video_encoder="H265",
        video_profile="Main",
        output_container="mp4",
    )
    assert response.status_code == 422, response.json()
    issues = response.json()["error"]["issues"]
    assert [issue["location"] for issue in issues] == [["video_profile"], ["video_encoder"]]
    assert issues[0]["message"] == issues[1]["message"]
    assert "Main10" in issues[0]["message"]
    assert "Choose one of them for video_profile" in issues[0]["message"]
