"""Publish the data contracts used by harness editors and event consumers."""

from .definition import HarnessDefinition
from .events import EVENT_ADAPTER
from .recording import Recording


def export_schemas() -> dict[str, dict[str, object]]:
    """Return serialization schemas for a harness definition, event and recording."""
    return {
        "harness_definition": HarnessDefinition.model_json_schema(mode="serialization"),
        "event": EVENT_ADAPTER.json_schema(mode="serialization"),
        "recording": Recording.model_json_schema(mode="serialization"),
    }
