"""Collect fal's field importance and textarea fields for manual updates to the model Fields.

Run: uv run --frozen python scripts/collect_fal_ui_metadata.py > metadata.json
Optional positional model IDs limit collection to those registered fal models.
Only successful entries in ``models`` and ``textarea`` are candidates for updating
definitions; ``failures`` must keep their previous values. A successful all-false
mapping is valid. Review shared/inherited Fields and models needing author-selected
controls before copying true flags to json_schema_extra={"ui": {"important": True}}.
``textarea`` lists the fields fal marks with ``ui.field: "textarea"``: input fields by
name, and fields of the types the input refers to as ``Type.field`` with fal's type
names. fal.ai also writes ``prompt`` and names ending in it on several lines without
the mark; those come from the name rule, not from this list (SP-GEVANNI-162).

Source: fal.ai's public model pages (the HTML, the Flight inputTypeMetadata and
metadata.types, read on 2026-12-09). HTML is
parsed as data; JavaScript is never run. This developer tool is not called by the
product, tests or CI for live collection.
"""

from __future__ import annotations

import argparse
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from html.parser import HTMLParser

import httpx

from gevanni.core import default_registry


class FlightScripts(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_script = False
        self.fragments = []

    def handle_starttag(self, tag, attrs):
        self.in_script = tag == "script"

    def handle_endtag(self, tag):
        if tag == "script":
            self.in_script = False

    def handle_data(self, data):
        if self.in_script:
            self.fragments.append(data)


def flight_payload(html: str) -> str:
    """Join the Flight text the page's scripts push, which may split a JSON key across scripts."""
    scripts = FlightScripts()
    scripts.feed(html)
    decoder = json.JSONDecoder()
    chunks = []
    for script in scripts.fragments:
        for match in re.finditer(r"self\.__next_f\.push\(", script):
            try:
                entry, _ = decoder.raw_decode(script, match.end())
            except ValueError:
                continue
            if (
                isinstance(entry, list)
                and len(entry) == 2
                and entry[0] == 1
                and isinstance(entry[1], str)
            ):
                chunks.append(entry[1])
    return "".join(chunks)


def decoded_values(payload: str, key: str) -> list:
    """Every JSON value that follows the key in the payload."""
    decoder = json.JSONDecoder()
    values = []
    for match in re.finditer(rf'"{key}"\s*:\s*', payload):
        try:
            value, _ = decoder.raw_decode(payload, match.end())
        except ValueError:
            continue
        values.append(value)
    return values


def complete_properties(value) -> dict | None:
    """The properties of a type's metadata when every field carries a ``ui`` object or none."""
    if not isinstance(value, dict):
        return None
    properties = value.get("properties")
    if not isinstance(properties, dict) or not properties:
        return None
    if not all(
        isinstance(field, dict) and isinstance(field.get("ui", {}), dict)
        for field in properties.values()
    ):
        return None
    return properties


def input_properties(payload: str) -> dict:
    """The input fields' metadata, which every copy in the page must agree on."""
    candidates = [
        properties
        for value in decoded_values(payload, "inputTypeMetadata")
        if (properties := complete_properties(value)) is not None
    ]
    if not candidates:
        raise ValueError("Complete inputTypeMetadata.properties was not found")
    if any(candidate != candidates[0] for candidate in candidates[1:]):
        raise ValueError("Conflicting inputTypeMetadata.properties was found")
    return candidates[0]


def referred_types(value) -> set[str]:
    """The names of the types a field's type descriptor refers to, within lists and unions."""
    if isinstance(value, dict):
        names = {value["name"]} if value.get("kind") == "type" and "name" in value else set()
        return names.union(*(referred_types(item) for item in value.values()))
    if isinstance(value, list):
        return set().union(*(referred_types(item) for item in value))
    return set()


def nested_properties(payload: str, properties: dict) -> dict[str, dict]:
    """The metadata of every type the input refers to, directly or through other types."""
    names = set().union(*(referred_types(field.get("type")) for field in properties.values()))
    if not names:
        return {}
    candidates = [
        value
        for value in decoded_values(payload, "types")
        if isinstance(value, dict) and all(isinstance(item, dict) for item in value.values())
    ]
    if any(candidate != candidates[0] for candidate in candidates[1:]):
        raise ValueError("Conflicting metadata.types was found")
    types = candidates[0] if candidates else {}
    nested, pending = {}, sorted(names)
    while pending:
        name = pending.pop()
        if name in nested:
            continue
        fields = complete_properties(types.get(name))
        if fields is None:
            raise ValueError(f"Complete metadata.types.{name}.properties was not found")
        nested[name] = fields
        pending.extend(
            sorted(set().union(*(referred_types(field.get("type")) for field in fields.values())))
        )
    return nested


def extract_metadata(html: str) -> dict[str, bool]:
    """Read complete input field metadata, distinguishing absence from empty flags."""
    return {
        name: field.get("ui", {}).get("important") is True
        for name, field in input_properties(flight_payload(html)).items()
    }


def extract_textarea(html: str) -> list[str]:
    """The fields fal marks ``ui.field: "textarea"``: input fields, and nested ``Type.field``."""
    payload = flight_payload(html)
    properties = input_properties(payload)

    def textarea(field):
        return field.get("ui", {}).get("field") == "textarea"

    fields = [name for name, field in properties.items() if textarea(field)]
    for type_name, nested in nested_properties(payload, properties).items():
        fields.extend(f"{type_name}.{name}" for name, field in nested.items() if textarea(field))
    return sorted(fields)


def model_ids() -> list[str]:
    provider = next(provider for provider in default_registry().all() if provider.name == "fal")
    return sorted(provider.models)


def collect_metadata(ids, *, client, workers=6, attempts=3):
    """Return successful candidate updates separately from failures to preserve."""
    if not 1 <= workers <= 6 or attempts < 1:
        raise ValueError("Use 1 to 6 workers and at least one attempt")

    def fetch(model_id):
        reason = ""
        for _ in range(attempts):
            try:
                response = client.get(f"https://fal.ai/models/{model_id}")
                response.raise_for_status()
                metadata = extract_metadata(response.text), extract_textarea(response.text)
                return model_id, metadata, None
            except (httpx.HTTPError, ValueError) as error:
                reason = str(error)
        return model_id, None, reason

    models, textarea, failures = {}, {}, {}
    with ThreadPoolExecutor(max_workers=workers) as executor:
        for model_id, metadata, reason in executor.map(fetch, ids):
            if metadata is None:
                failures[model_id] = reason
            else:
                models[model_id], textarea[model_id] = metadata
    return {"models": models, "textarea": textarea, "failures": failures}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("models", nargs="*", help="Registered fal model IDs (default: all)")
    parser.add_argument("--workers", type=int, choices=range(1, 7), default=6)
    parser.add_argument("--attempts", type=int, default=3)
    args = parser.parse_args()
    registered = model_ids()
    if unknown := set(args.models) - set(registered):
        parser.error(f"Unregistered fal models: {', '.join(sorted(unknown))}")
    if args.attempts < 1:
        parser.error("--attempts must be at least 1")
    with httpx.Client(timeout=30, follow_redirects=True) as client:
        result = collect_metadata(
            args.models or registered, client=client, workers=args.workers, attempts=args.attempts
        )
    result["fetched_at"] = datetime.now(UTC).isoformat()
    result["source"] = "https://fal.ai/models/<model ID>"
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return bool(result["failures"])


if __name__ == "__main__":
    raise SystemExit(main())
