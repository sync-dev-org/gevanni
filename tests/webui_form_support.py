"""Live REST schemas and validation for the WebUI's form integration test (server)."""

import json
import sys
from pathlib import Path

import httpx
from fastapi.testclient import TestClient
from server_fixtures import standard_app, upload_input
from test_provider_schema_defaults import required_value

# Conditional requirements do not appear in JSON Schema's required list. Each row supplies
# one minimal alternative and explains why it is needed; form defaults still come from rjsf.
INPUT_EXAMPLES = [
    (
        ("gemini", "vertex-ai"),
        ("gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts"),
        {"prompt": "A bird sings."},
        "Single-speaker speech needs a prompt instead of speakers and turns.",
    ),
    (
        ("fal",),
        (
            "google/gemini-3.8-flash-tts",
            "google/gemini-3.8-flash-lite-tts",
            "kling/v4/reference-to-video",
            "kling/v4/text-to-video",
            "fal-ai/kling-video/o3/4k/image-to-video",
            "fal-ai/kling-video/o3/4k/reference-to-video",
            "fal-ai/kling-video/o3/4k/text-to-video",
            "fal-ai/kling-video/o3/pro/image-to-video",
            "fal-ai/kling-video/o3/pro/reference-to-video",
            "fal-ai/kling-video/o3/pro/text-to-video",
            "fal-ai/kling-video/o3/standard/image-to-video",
            "fal-ai/kling-video/o3/standard/reference-to-video",
            "fal-ai/kling-video/o3/standard/text-to-video",
            "fal-ai/kling-video/v3/4k/image-to-video",
            "fal-ai/kling-video/v3/4k/text-to-video",
            "fal-ai/kling-video/v3/pro/image-to-video",
            "fal-ai/kling-video/v3/pro/text-to-video",
            "fal-ai/kling-video/v3/standard/image-to-video",
            "fal-ai/kling-video/v3/standard/text-to-video",
            "fal-ai/motion-to-code/glsl",
            "fal-ai/motion-to-code/gsap",
            "mureka/v8/generate/instrumental",
            "mureka/v8/generate/song",
            "mureka/v9/generate/instrumental",
            "mureka/v9/generate/song",
            "krea/v3/edit",
            "krea/v3/edit/lora",
        ),
        {"prompt": "A bird sings."},
        "The model needs a prompt when its alternative prompt/media/region inputs are absent.",
    ),
    (
        ("topaz",),
        ("topaz/bloom-2", "topaz/bloom-creative", "topaz/bloom-realism"),
        {"source_url": "https://input.test/media.png"},
        "Image enhancement needs exactly one source.",
    ),
    (
        ("topaz",),
        (
            "topaz/proteus",
            "topaz/astra-2",
            "topaz/starlight-precise-2.5",
            "topaz/starlight-precise-2.6",
            "topaz/starlight-fast-2",
            "topaz/starlight-hq",
            "topaz/starlight-mini",
            "topaz/starlight-sharp",
        ),
        {
            "source_path": "input.mp4",
            "source_container": "mp4",
            "source_size": 5,
            "duration": 1,
            "frame_count": 24,
            "frame_rate": 24,
            "input_width": 32,
            "input_height": 24,
        },
        "Regular video enhancement needs a local source and its metadata.",
    ),
    (
        ("topaz",),
        (
            "topaz/proteus/express",
            "topaz/astra-2/express",
            "topaz/starlight-precise-2.5/express",
            "topaz/starlight-precise-2.6/express",
            "topaz/starlight-fast-2/express",
            "topaz/starlight-hq/express",
            "topaz/starlight-mini/express",
            "topaz/starlight-sharp/express",
        ),
        {"source_path": "input.mp4"},
        "Express video enhancement needs a local video instead of pre-supplied video metadata.",
    ),
    (
        ("openai", "litellm"),
        (
            "gpt-image-2.6-sunburst/edit",
            "gpt-image-2.6-flare/edit",
            "gpt-image-2.5-sunburst/edit",
            "gpt-image-2.5-flare/edit",
            "gpt-image-2.5-sunburst-2026-09-08/edit",
            "gpt-image-2.5-flare-2026-09-08/edit",
            "gpt-image-2/edit",
            "gpt-image-2-2026-04-21/edit",
            "gemini-nano-banana-2.1/edit",
            "gemini-3-pro-image/edit",
            "gemini-3.1-flash-lite-image/edit",
        ),
        {"image": "input.png"},
        "An edit model needs one local input image (or, for GPT Image, URL references instead).",
    ),
    (
        ("fal",),
        (
            "google/nano-banana-2.1/edit",
            "fal-ai/nano-banana-2/edit",
            "fal-ai/gemini-3.1-flash-image-preview/edit",
        ),
        {"image_urls": ["https://input.test/media.png"]},
        "Editing needs at least one image, video, or PDF input.",
    ),
    (
        ("fal",),
        ("minimax/h3-max/reference-to-video",),
        {"reference_image_urls": ["https://input.test/media.png"]},
        "Reference-to-video needs a reference; fal's backend refused none with a 422 (2026-12-10).",
    ),
    (
        ("fal",),
        ("meshy/n1/retexture",),
        {"image_style_url": "https://input.test/media.png"},
        "Retexturing needs exactly one style image or multiview image list.",
    ),
    (
        ("fal",),
        ("meshy/v6-lite/retexture", "meshy/v6/retexture", "meshy/v7/retexture"),
        {"text_style_prompt": "Blue ceramic"},
        "Retexturing needs a text or image style.",
    ),
    (
        ("fal",),
        ("mureka/v8/song/extend", "mureka/v8/song/remix", "mureka/v8/generate/track"),
        {"song_id": "example-song"},
        "The model needs exactly one existing song or uploaded audio ID.",
    ),
    (
        ("fal",),
        ("mureka/v8/generate/soundtrack", "mureka/v9/generate/soundtrack"),
        {"image_id": "example-image"},
        "A soundtrack needs exactly one image or video ID.",
    ),
    (
        ("fal",),
        ("luma/agent/ray/v3.2/image-to-video",),
        {"image_url": "https://input.test/media.png"},
        "Image-to-video needs an image or a keyframe list.",
    ),
]


def no_provider_request(request):
    raise AssertionError(f"Form discovery/validation called a provider: {request.method}")


def export_cases(client, root):
    audio = root / "input.wav"
    audio.write_bytes(b"RIFF-audio")
    (root / "input.mp4").write_bytes(b"video")
    (root / "input.png").write_bytes(b"\x89PNG\r\n\x1a\nimage")
    uploads = {
        field: upload_input(client, root / name)
        for field, name in (
            ("source_path", "input.mp4"),
            ("image", "input.png"),
            ("file", "input.wav"),
        )
    }
    cases = []
    for provider in client.get("/api/providers").json()["providers"]:
        response = client.get(f"/api/providers/{provider}/models")
        response.raise_for_status()
        for model in response.json()["models"]:
            response = client.get(f"/api/providers/{provider}/schema", params={"model": model})
            response.raise_for_status()
            schema = response.json()
            inputs = required_value(schema, schema.get("$defs", {}), audio)
            for providers, models, values, _reason in INPUT_EXAMPLES:
                if provider in providers and model in models:
                    inputs.update(values)
            for name, descriptor in uploads.items():
                if name in inputs:
                    inputs[name] = descriptor
            cases.append({"provider": provider, "model": model, "schema": schema, "inputs": inputs})
    return cases


def validate_cases(client, rows):
    failures = []
    for row in rows:
        response = client.post(f"/api/providers/{row['provider']}/jobs/validate", json=row["job"])
        if response.status_code != 200:
            failures.append(
                {
                    "provider": row["provider"],
                    "model": row["job"]["app_id"],
                    "status": response.status_code,
                    "error": response.json(),
                }
            )
    return {"checked": len(rows), "failures": failures}


if __name__ == "__main__":
    mode, directory = sys.argv[1:]
    root = Path(directory)
    with TestClient(
        standard_app(root, transport=httpx.MockTransport(no_provider_request))
    ) as client:
        if mode == "export":
            result = export_cases(client, root)
        elif mode == "validate":
            result = validate_cases(client, json.loads((root / "form-jobs.json").read_text()))
        else:
            raise ValueError(f"Unknown mode: {mode}")
        print(json.dumps(result))
