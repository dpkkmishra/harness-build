"""Write the JSON Schema of every type the frontend shares with the backend.

Run from the `backend` folder: `uv run python scripts/export_schemas.py`.
"""

import json
from pathlib import Path

from pydantic import BaseModel
from pydantic.json_schema import models_json_schema

from harness_builder import Recording
from src.protocol import ClientMessage, ServerMessage
from src.schemas import (
    ApiError,
    Catalog,
    DefinitionCheck,
    ExportRequest,
    ExportResponse,
    Transcript,
)

OUTPUT = Path(__file__).resolve().parents[2] / "frontend" / "src" / "generated" / "schemas.json"


class ClientEnvelope(BaseModel):
    """Carries the union of messages a page may send over the session connection."""

    message: ClientMessage


class ServerEnvelope(BaseModel):
    """Carries the union of messages the server sends over the session connection."""

    message: ServerMessage


# What the server sends is described as serialised; what it receives, as validated,
# so fields with defaults are optional only in the request types.
MODELS = (
    (Recording, "serialization"),
    (Catalog, "serialization"),
    (ExportResponse, "serialization"),
    (Transcript, "serialization"),
    (ApiError, "serialization"),
    (DefinitionCheck, "serialization"),
    (ServerEnvelope, "serialization"),
    (ExportRequest, "validation"),
    (ClientEnvelope, "validation"),
)


def combined_schema() -> dict[str, object]:
    """Build one schema whose definitions hold every shared type exactly once."""
    references, definitions = models_json_schema(MODELS)
    properties = {model.__name__: references[(model, mode)] for model, mode in MODELS}
    return {
        "title": "SharedTypes",
        "type": "object",
        "additionalProperties": False,
        "properties": properties,
        "required": list(properties),
        "$defs": definitions["$defs"],
    }


def main() -> None:
    """Export the combined schema as one deterministic JSON file."""
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(combined_schema(), indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
