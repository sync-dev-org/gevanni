"""Topaz Bit-Depth and Denoise Max validation, submission and results in core."""

import asyncio
import json
from email.parser import BytesParser
from email.policy import default

import httpx
import pytest
from task_support import artifact_bytes
from test_topaz import video_parameters

from gevanni.core import Job, JobValidationError, Media, Session, TopazConfig
from gevanni.core.providers.topaz import TopazProvider

BIT_DEPTH = "topaz/hyperion-3-bit-depth"
HDR = "topaz/hyperion-3-hdr"
DENOISE = "topaz/denoise-max"
CONFIG = TopazConfig("synthetic-key", "https://topaz.test")


@pytest.fixture
def source(tmp_path):
    path = tmp_path / "clip.mp4"
    path.write_bytes(b"source-video")
    return path


@pytest.mark.req("SP-GEVANNI-223")
@pytest.mark.req("SP-GEVANNI-98")
@pytest.mark.parametrize("suffix", ["", "/express"])
@pytest.mark.parametrize(
    ("encoding", "wire_format"),
    [
        ({}, {"videoEncoder": "H265", "container": "mp4"}),
        ({"video_encoder": "EXR"}, {"videoEncoder": "EXR"}),
        (
            {"video_encoder": "EXR", "video_profile": "ACEScg"},
            {"videoEncoder": "EXR", "videoProfile": "ACEScg"},
        ),
        (
            {"video_encoder": "EXR", "video_profile": "Rec2020"},
            {"videoEncoder": "EXR", "videoProfile": "Rec2020"},
        ),
        ({"video_encoder": "ProRes"}, {"videoEncoder": "ProRes", "container": "mov"}),
        (
            {"video_encoder": "ProRes", "video_profile": "4444 XQ"},
            {"videoEncoder": "ProRes", "videoProfile": "4444 XQ", "container": "mov"},
        ),
        (
            {"video_encoder": "H264", "video_profile": "High"},
            {"videoEncoder": "H264", "videoProfile": "High", "container": "mp4"},
        ),
        ({"video_encoder": "AV1"}, {"videoEncoder": "AV1", "container": "mp4"}),
        (
            {"video_encoder": "VP9", "video_bitrate": "1m"},
            {"videoEncoder": "VP9", "container": "mp4"},
        ),
    ],
)
def test_hyperion_bit_depth_translates_formats_and_filter_defaults(
    source, suffix, encoding, wire_format
):
    """Use the formats in Topaz's Bit-Depth and Video Request Parameters pages (2026-12-29)."""
    parameters = video_parameters(source, output_width=32, output_height=24, **encoding)
    model = TopazProvider.validate(Job(app_id=BIT_DEPTH + suffix, parameters=parameters))
    payload = (
        model.to_create_express_request_payload() if suffix else model.to_create_request_payload()
    )
    assert payload["filters"] == [
        {
            "model": "hbd-1",
            "quant_strength": 0.5,
            "noise_strength": 0.0,
            "compression_strength": 0.5,
            "max_value_increase": 0.0,
            "min_value_decrease": 0.0,
        }
    ]
    assert {key: payload["output"][key] for key in wire_format} == wire_format
    assert ("container" in payload["output"]) == (encoding.get("video_encoder") != "EXR")
    assert payload["output"]["resolution"] == {"width": 32, "height": 24}
    assert payload["source"]["frameCount"] == 24


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.req("SP-GEVANNI-223")
@pytest.mark.parametrize("app_id", [BIT_DEPTH, HDR])
@pytest.mark.parametrize("suffix", ["", "/express"])
@pytest.mark.parametrize(
    ("encoder", "profile", "container"),
    [
        ("H265", None, "mkv"),
        ("ProRes", "422 LT", "mov"),
        ("ProRes", "422 Proxy", "mov"),
        ("ProRes", "422", "mov"),
        ("ProRes", "422 Std", "mov"),
    ],
)
def test_hyperion_keeps_confirmed_10_bit_output_settings(
    source, app_id, suffix, encoder, profile, container
):
    """Topaz hbd-1 completed 640x360, 24 fps, two-second H.264 jobs on 2026-12-29.

    ffprobe reported hevc/Main 10/yuv420p10le for H.265 in MKV and
    prores/LT/yuv422p10le and prores/Proxy/yuv422p10le for the LT and Proxy MOVs.
    Both 422 and 422 Std in MOV yielded prores/Standard/apcn/yuv422p10le.
    """
    parameters = video_parameters(
        source,
        output_width=32,
        output_height=24,
        video_encoder=encoder,
        video_profile=profile,
        output_container=container,
    )
    model = TopazProvider.validate(Job(app_id=app_id + suffix, parameters=parameters))
    payload = (
        model.to_create_express_request_payload() if suffix else model.to_create_request_payload()
    )
    output = payload["output"]
    assert output["videoEncoder"] == encoder
    assert output.get("videoProfile") == profile
    assert output["container"] == container


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("updates", "locations", "fix"),
    [
        (
            {"video_encoder": "EXR", "output_container": "mp4"},
            {"output_container", "video_encoder"},
            "Leave output_container empty",
        ),
        (
            {"video_encoder": "EXR", "video_profile": "Main10"},
            {"video_profile", "video_encoder"},
            "Choose one of them for video_profile",
        ),
        (
            {"video_encoder": "H265", "video_profile": "Main"},
            {"video_profile", "video_encoder"},
            "Choose one of them for video_profile",
        ),
        (
            {"video_encoder": "ProRes", "output_container": "mp4"},
            {"output_container", "video_encoder"},
            "Choose one of them for output_container",
        ),
        (
            {"output_width": 64},
            {"output_width", "input_width"},
            "Set the output dimensions to the input size",
        ),
        (
            {"output_frame_rate": 25},
            {"output_frame_rate", "frame_rate"},
            "set it to match frame_rate",
        ),
    ],
)
def test_hyperion_bit_depth_rejects_incompatible_settings(source, updates, locations, fix):
    """The Topaz model and Video Request Parameters pages (2026-12-29) give these constraints."""
    parameters = video_parameters(source, output_width=32, output_height=24) | updates
    with pytest.raises(JobValidationError) as caught:
        Session("topaz").validate(Job(app_id=BIT_DEPTH, parameters=parameters))
    assert {issue.location for issue in caught.value.issues} == {(field,) for field in locations}
    assert len({issue.message for issue in caught.value.issues}) == 1
    assert fix in caught.value.issues[0].message


@pytest.mark.req("SP-GEVANNI-223")
@pytest.mark.req("SP-GEVANNI-49")
@pytest.mark.req("SP-GEVANNI-51")
@pytest.mark.parametrize("app_id", [BIT_DEPTH, HDR])
@pytest.mark.parametrize("suffix", ["", "/express"])
def test_hyperion_uploads_and_returns_the_exr_zip(source, app_id, suffix):
    """Topaz hbd-1 returned enhanced.zip with 48 EXR frames on 2026-12-29.

    The Topaz model pages describe ZIP archives for both Hyperion EXR outputs.
    """
    endpoint = "/video/express" if suffix else "/video/"
    paths = []

    def respond(request):
        path = request.url.path
        paths.append(path)
        if request.method == "POST":
            assert path == endpoint
            assert json.loads(request.content)["output"]["videoEncoder"] == "EXR"
            return httpx.Response(
                200, json={"requestId": "req-1", "uploadUrls": ["https://storage.test/upload"]}
            )
        if path.endswith("/accept"):
            return httpx.Response(200, json={"urls": ["https://storage.test/upload"]})
        if path == "/upload":
            assert request.content == b"source-video"
            return httpx.Response(200, headers={"ETag": "part"})
        if path.endswith("/complete-upload/"):
            return httpx.Response(200, json={})
        if path.endswith("/status"):
            return httpx.Response(
                200,
                json={
                    "status": "complete",
                    "download": {
                        "url": "https://storage.test/enhanced.zip",
                        "expiresAt": 4102444800000,
                    },
                },
            )
        if path == "/enhanced.zip":
            return httpx.Response(200, content=b"archive")
        pytest.fail(f"Unexpected request: {request.method} {path}")

    async def exercise():
        async with Session(
            "topaz", config=CONFIG, transport=httpx.MockTransport(respond), poll_interval=0
        ) as session:
            result = await session.run(
                Job(
                    app_id=app_id + suffix,
                    parameters=video_parameters(
                        source, output_width=32, output_height=24, video_encoder="EXR"
                    ),
                )
            )
            assert result.status == "completed"
            assert result.metadata["download_expires_at"] == 4102444800000
            (artifact,) = result.artifacts
            assert artifact.mime_type == "application/zip"
            archive = await artifact_bytes(artifact)
            assert archive == b"archive"
            media = Media(artifact.mime_type, data=archive, extension_hint=artifact.extension_hint)
            assert media.extension == ".zip"

    asyncio.run(exercise())
    assert "/upload" in paths
    assert any(path.endswith("/accept") for path in paths) == (not suffix)


@pytest.mark.req("SP-GEVANNI-223")
@pytest.mark.req("SP-GEVANNI-49")
def test_denoise_max_uploads_the_source_and_keeps_the_output(tmp_path):
    """Topaz's Denoise Max and Image Request Parameters pages (2026-12-29) define submission."""
    source = tmp_path / "source.png"
    source.write_bytes(b"\x89PNG\r\n\x1a\nsource")

    def respond(request):
        path = request.url.path
        if request.method == "POST":
            assert path == "/image/v1/denoise-gen/async"
            content = (
                f"Content-Type: {request.headers['content-type']}\r\n\r\n".encode()
                + request.content
            )
            parts = {
                part.get_param("name", header="content-disposition"): part.get_payload(decode=True)
                for part in BytesParser(policy=default).parsebytes(content).iter_parts()
            }
            assert parts == {
                "model": b"Denoise Max",
                "output_format": b"png",
                "strength": b"0.01",
                "image": source.read_bytes(),
            }
            return httpx.Response(200, json={"process_id": "req-1", "eta": 1})
        if path.endswith("/status/req-1"):
            return httpx.Response(
                200, json={"status": "Completed", "source_id": "source-1", "output_format": "png"}
            )
        if path.endswith("/download/req-1"):
            return httpx.Response(200, json={"download_url": "https://storage.test/output.png"})
        assert path == "/output.png"
        return httpx.Response(200, content=b"denoised")

    async def exercise():
        async with Session(
            "topaz", config=CONFIG, transport=httpx.MockTransport(respond), poll_interval=0
        ) as session:
            result = await session.run(
                Job(
                    app_id=DENOISE,
                    parameters={
                        "source_path": str(source),
                        "output_format": "png",
                        "strength": 0.01,
                    },
                )
            )
            assert result.status == "completed"
            assert result.metadata["source_id"] == "source-1"
            (artifact,) = result.artifacts
            assert artifact.mime_type == "image/png"
            assert await artifact_bytes(artifact) == b"denoised"

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-223")
def test_denoise_max_estimates_as_generative_denoising(tmp_path):
    """Topaz Estimate Generative (2026-12-29) takes category, model and input dimensions."""
    source = tmp_path / "source.ppm"
    source.write_bytes(b"P6\n2 1\n255\n" + bytes([0, 0, 0, 255, 255, 255]))

    def respond(request):
        assert request.method == "POST"
        assert request.url.path == "/image/v1/estimate-gen"
        content = (
            f"Content-Type: {request.headers['content-type']}\r\n\r\n".encode() + request.content
        )
        parts = {
            part.get_param("name", header="content-disposition"): part.get_payload(decode=True)
            for part in BytesParser(policy=default).parsebytes(content).iter_parts()
        }
        assert parts == {
            "category": b"Denoise",
            "model": b"Denoise Max",
            "input_width": b"2",
            "input_height": b"1",
            "output_format": b"jpeg",
        }
        return httpx.Response(200, json={"credits": 1})

    async def exercise():
        async with Session(
            "topaz", config=CONFIG, transport=httpx.MockTransport(respond)
        ) as session:
            estimate = await session.estimate(
                Job(app_id=DENOISE, parameters={"source_path": str(source)})
            )
            assert estimate == {"credits": 1}

    asyncio.run(exercise())
