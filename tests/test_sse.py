import asyncio

import httpx
import pytest


@pytest.mark.req("SP-GEVANNI-24")
def test_json_events_decode_names_multiline_data_comments_and_done_records():
    """SSE supplies event names and JSON objects, ignoring keepalive and done records."""
    from gevanni.core.sse import json_events

    class Body(httpx.AsyncByteStream):
        async def __aiter__(self):
            for chunk in (
                b': keepalive\r\nevent: content.delta\r\ndata: {"index": 0,\r\n',
                b'data: "delta": {"text": "hi"}}\r\n\r\n',
                b'event: unused\ndata: {"event_type": "interaction.complete"}\n\n',
                b"data: [DONE]\n\n",
            ):
                yield chunk

    async def exercise():
        response = httpx.Response(200, stream=Body())
        try:
            return [event async for event in json_events(response)]
        finally:
            await response.aclose()

    assert asyncio.run(exercise()) == [
        {"event_type": "content.delta", "index": 0, "delta": {"text": "hi"}},
        {"event_type": "interaction.complete"},
    ]


@pytest.mark.req("SP-GEVANNI-24")
@pytest.mark.parametrize(
    "content,reason",
    [
        (b"event: data\ndata: {broken}\n\n", "invalid SSE JSON"),
        (b"event: data\ndata: []\n\n", "event object"),
        (b"data: {}\n\n", "event type"),
        (b"event: data\ndata: {}\n", "interrupted"),
    ],
)
def test_json_events_reject_malformed_or_unterminated_records(content, reason):
    """Malformed JSON, absent event names and incomplete SSE records remain processing failures."""
    from gevanni.core.sse import json_events

    async def exercise():
        response = httpx.Response(200, content=content)
        with pytest.raises(ValueError, match=reason):
            return [event async for event in json_events(response)]

    asyncio.run(exercise())
