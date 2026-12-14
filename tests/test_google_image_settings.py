"""Google image jobs share settings and map them to each generation API."""

import asyncio

import pytest

from gevanni.core import Session
from gevanni.server import Job

MODELS = [
    "gemini-nano-banana-2.1",
    "gemini-3-pro-image",
    "gemini-3.1-flash-image",
    "gemini-3.1-flash-lite-image",
    "gemini-2.5-flash-image",
]
THINKING_LEVELS = [
    (MODELS[0], ["minimal", "medium", "high"]),
    (MODELS[1], ["high"]),
    (MODELS[2], ["minimal", "high"]),
    (MODELS[3], ["minimal", "high"]),
    (MODELS[4], []),
]
SAFETY = [
    {"type": "harassment", "threshold": "block_low_and_above", "method": "severity"},
    {"type": "hate_speech", "threshold": "block_medium_and_above"},
    {"type": "sexually_explicit", "threshold": "block_only_high", "method": "probability"},
    {"type": "dangerous_content", "threshold": "off"},
    {"type": "jailbreak", "threshold": "block_only_high"},
]
VERTEX_SAFETY = [
    {
        "category": "HARM_CATEGORY_HARASSMENT",
        "threshold": "BLOCK_LOW_AND_ABOVE",
        "method": "SEVERITY",
    },
    {"category": "HARM_CATEGORY_HATE_SPEECH", "threshold": "BLOCK_MEDIUM_AND_ABOVE"},
    {
        "category": "HARM_CATEGORY_SEXUALLY_EXPLICIT",
        "threshold": "BLOCK_ONLY_HIGH",
        "method": "PROBABILITY",
    },
    {"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "OFF"},
    {"category": "HARM_CATEGORY_JAILBREAK", "threshold": "BLOCK_ONLY_HIGH"},
]


SEARCH_CASES = [
    (model, search_types, vertex_search)
    for model in (MODELS[0], MODELS[2])
    for search_types, vertex_search in (
        (None, {}),
        (["web_search"], {"searchTypes": {"webSearch": {}}}),
        (["image_search"], {"searchTypes": {"imageSearch": {}}}),
        (["web_search", "image_search"], {"searchTypes": {"webSearch": {}, "imageSearch": {}}}),
    )
] + [(MODELS[1], None, {}), (MODELS[1], ["web_search"], {"searchTypes": {"webSearch": {}}})]


INVALID = (
    [
        (model, {"thinking_level": level}, "thinking_level")
        for model, levels in THINKING_LEVELS
        for level in ("minimal", "low", "medium", "high", "xhigh", "HIGH")
        if level not in levels
    ]
    + [(model, {"tools": [{"type": "google_search"}]}, "tools") for model in (MODELS[3], MODELS[4])]
    + [
        (
            MODELS[1],
            {"tools": [{"type": "google_search", "search_types": ["image_search"]}]},
            "tools",
        ),
        (
            MODELS[0],
            {"tools": [{"type": "google_search", "search_types": ["videos"]}]},
            "search_types",
        ),
        (MODELS[0], {"tools": [{"type": "function"}]}, "type"),
        (MODELS[0], {"tools": [{"type": "google_search", "unknown": True}]}, "unknown"),
        (MODELS[0], {"safety_settings": [{"type": "harassment"}]}, "threshold"),
        (MODELS[0], {"safety_settings": [{"type": "unknown", "threshold": "off"}]}, "type"),
        (
            MODELS[0],
            {"safety_settings": [{"type": "harassment", "threshold": "invalid"}]},
            "threshold",
        ),
        (
            MODELS[0],
            {"safety_settings": [{"type": "harassment", "threshold": "off", "method": "invalid"}]},
            "method",
        ),
        (MODELS[0], {"system_instruction": ["not text"]}, "system_instruction"),
        (MODELS[0], {"documents": ["missing.pdf"]}, "documents"),
        (MODELS[0], {"documents": ["ref.png"]}, "documents"),
        (MODELS[0], {"documents": ["unknown.extension"]}, "documents"),
        (MODELS[0], {"documents": ["directory.pdf"]}, "documents"),
    ]
)


@pytest.mark.req("SP-GEVANNI-4")
@pytest.mark.req("SP-GEVANNI-60")
@pytest.mark.req("SP-GEVANNI-38")
@pytest.mark.parametrize("provider", ["gemini", "vertex-ai"])
def test_mapping_pdf_paths_use_the_callers_base_directory(tmp_path, monkeypatch, provider):
    """Mapping jobs resolve PDF inputs from the supplied directory, independently of cwd."""
    (tmp_path / "brief.pdf").write_bytes(b"%PDF brief")
    monkeypatch.chdir(tmp_path.parent)
    job = Job.from_mapping(
        {"app_id": MODELS[0], "parameters": {"prompt": "p", "documents": ["brief.pdf"]}},
        base_dir=tmp_path,
    )

    async def exercise():
        async with Session(provider) as session:
            assert session.validate(job).status == "valid"

    asyncio.run(exercise())
