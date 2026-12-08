"""Shared base for every Harness Builder data model."""

from pydantic import BaseModel, ConfigDict


class Model(BaseModel):
    """Strict, immutable base model.

    Unknown fields are rejected and instances are frozen. JSON Schemas for
    serialised data mark every field as required, because every field is
    always written out; that keeps the generated TypeScript types exact.
    """

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        json_schema_serialization_defaults_required=True,
    )
