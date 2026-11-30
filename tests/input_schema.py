"""Expected stored input shape from SP-GEVANNI-106, independent of the model schemas."""

STORED_INPUT_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "digest": {"type": "string", "pattern": "^sha256:[0-9a-f]{64}$", "title": "Digest"},
        "filename": {"type": "string", "minLength": 1, "title": "Filename"},
        "mime_type": {
            "type": "string",
            "pattern": r"^[^\s/;]+/[^\s/;]+(?:;.*)?$",
            "title": "Mime Type",
        },
    },
    "required": ["digest", "filename", "mime_type"],
}
