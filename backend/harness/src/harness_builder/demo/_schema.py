"""Shared input schemas for the demo's string arguments."""

from pydantic import JsonValue


def string_inputs(*required: str, optional: tuple[str, ...] = ()) -> dict[str, JsonValue]:
    """Describe an object with the given required and optional string properties."""
    return {
        "type": "object",
        "properties": {key: {"type": "string"} for key in (*required, *optional)},
        "required": [*required],
        "additionalProperties": False,
    }
