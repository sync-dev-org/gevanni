import asyncio
import json

import httpx
import pytest
from task_support import artifact_bytes, run_iterations, run_task

from gevanni.core import FalConfig, Session
from gevanni.core.providers.fal import FalProvider
from gevanni.server import Job

APP_IDS = [
    endpoint + suffix
    for endpoint in (
        "fal-ai/nano-banana",
        "fal-ai/gemini-25-flash-image",
        "fal-ai/nano-banana-pro",
        "fal-ai/gemini-3-pro-image-preview",
        "fal-ai/nano-banana-2",
        "fal-ai/gemini-3.1-flash-image-preview",
        "google/nano-banana-2.1",
        "google/nano-banana-lite",
    )
    for suffix in ("", "/edit")
]


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.req("SP-GEVANNI-2")
@pytest.mark.parametrize("app_id", APP_IDS)
def test_registered_schemas_expose_image_controls(app_id):
    """All aliases advertise the supported image count and prompt length."""
    assert app_id in FalProvider.models
    schema = FalProvider.model_for(app_id).model_json_schema()
    assert schema["properties"]["num_images"] == {
        "title": "Num Images",
        "description": "The number of images to generate.",
        "type": "integer",
        "default": 1,
        "minimum": 1,
        "maximum": 4,
    }
    assert schema["properties"]["prompt"]["minLength"] == 3
    assert schema["properties"]["prompt"]["maxLength"] == 50000
    assert "app_id" not in schema["properties"]


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.req("SP-GEVANNI-43")
@pytest.mark.req("SP-GEVANNI-45")
@pytest.mark.parametrize("save", [False])
@pytest.mark.parametrize("seed", [None, 0, -42])
def test_image_batches_preserve_each_result_and_iteration_seed(tmp_path, seed, save):
    """Two requests each return two images, with one seed per request and distinct batch names."""
    submissions = []

    def respond(request):
        if request.method == "POST":
            assert request.url.path == "/google/nano-banana-2.1"
            submissions.append(json.loads(request.content))
            return httpx.Response(
                200, json={"request_id": str(len(submissions)), "status": "COMPLETED"}
            )
        index = int(request.url.path.rsplit("/", 1)[-1])
        return httpx.Response(
            200,
            json={
                "images": [
                    {"url": f"data:image/png,image-{index}-1"},
                    {"url": f"data:image/png,image-{index}-2"},
                ]
            },
        )

    async def exercise():
        parameters = {"prompt": "Draw a cat", "num_images": 2}
        if seed is not None:
            parameters["seed"] = seed
        async with Session(
            "fal",
            config=FalConfig(api_key="test-key", base_url="https://queue.test"),
            transport=httpx.MockTransport(respond),
        ) as session:
            results = await run_iterations(
                session, Job(app_id="google/nano-banana-2.1", iterations=2, parameters=parameters)
            )
            assert len(results) == len(submissions) == 2
            assert [item["num_images"] for item in submissions] == [2, 2]
            seeds = [item["seed"] for item in submissions]
            assert len(set(seeds)) == (2 if seed is None else 1)
            if seed is not None:
                assert seeds == [seed, seed]
            assert [result.metadata["seed"] for result in results] == seeds
            for take, result in enumerate(results, start=1):
                assert len(result.artifacts) == 2
                for batch, artifact in enumerate(result.artifacts, start=1):
                    expected = f"image-{take}-{batch}".encode()
                    assert await artifact_bytes(artifact) == expected

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.req("SP-GEVANNI-2")
@pytest.mark.parametrize(
    ("app_id", "extra"),
    [
        (
            "fal-ai/nano-banana-2/edit",
            {
                "image_urls": ["data:image/png;base64,AAAA"],
                "context": [{"type": "image", "image_url": "data:image/png;base64,AAAA"}],
                "history": [
                    {
                        "role": "model",
                        "parts": [
                            {"type": "signature", "thought_signature": "original-signature"},
                            {"type": "audio", "audio_url": "data:audio/mpeg,sound"},
                        ],
                    }
                ],
            },
        ),
        ("google/nano-banana-2.1/edit", {"pdf_url": "data:application/pdf,document"}),
    ],
)
def test_data_uris_and_native_signatures_reach_fal_without_uploads(app_id, extra):
    """Inline references retain their bytes and signatures and never trigger a file upload."""
    submissions = []

    def respond(request):
        assert request.url.host == "queue.test"
        if request.method == "POST":
            assert request.url.path == "/" + app_id
            submissions.append(json.loads(request.content))
            return httpx.Response(200, json={"request_id": "inline", "status": "COMPLETED"})
        return httpx.Response(200, json={"images": [{"url": "data:image/png,result"}]})

    async def exercise():
        async with Session(
            "fal",
            config=FalConfig(api_key="test-key", base_url="https://queue.test"),
            transport=httpx.MockTransport(respond),
        ) as session:
            result = await run_task(
                session, Job(app_id=app_id, parameters={"prompt": "Draw", **extra})
            )
            assert await artifact_bytes(result.artifacts[0]) == b"result"
        for name, value in extra.items():
            assert submissions[0][name] == value

    asyncio.run(exercise())
