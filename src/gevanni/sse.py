"""Common SSE framing for named events with JSON object data."""

import json
from collections.abc import AsyncIterator
from typing import Any

import httpx


async def json_events(
    response: httpx.Response, *, source: str = "Stream"
) -> AsyncIterator[dict[str, Any]]:
    """Decode SSE records while leaving content delta interpretation to the provider."""
    data: list[str] = []
    event_type = ""
    async for line in response.aiter_lines():
        if line:
            field, _, value = line.partition(":")
            if value.startswith(" "):
                value = value[1:]
            if field == "data":
                data.append(value)
            elif field == "event":
                event_type = value
            continue
        if data and data != ["[DONE]"]:
            try:
                payload = json.loads("\n".join(data))
            except ValueError:
                raise ValueError(f"{source} returned invalid SSE JSON data") from None
            if not isinstance(payload, dict):
                raise ValueError(f"{source} SSE data must be an event object")
            payload.setdefault("event_type", event_type)
            if not isinstance(payload["event_type"], str) or not payload["event_type"]:
                raise ValueError(f"{source} SSE data has no event type")
            yield payload
        data = []
        event_type = ""
    if data and data != ["[DONE]"]:
        raise ValueError(f"{source} SSE event was interrupted before its record ended")
