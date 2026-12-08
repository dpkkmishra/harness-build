import json

import pytest
from pydantic import ValidationError

from src.protocol import CLIENT_ADAPTER, SERVER_ADAPTER, Permission

SCRIPTED = {"type": "run", "mode": "scripted", "definition": {"id": "demo", "name": "Demo"}}
LIVE = {**SCRIPTED, "mode": "live"}


@pytest.mark.parametrize(
    "message",
    [
        SCRIPTED,
        LIVE,
        {**SCRIPTED, "scenario_id": ""},
        {**SCRIPTED, "scenario_id": "x" * 65},
        {**SCRIPTED, "question": "q"},
        {**LIVE, "scenario_id": "s", "question": "q"},
        {**LIVE, "question": ""},
        {**LIVE, "question": "q" * 2001},
        {"type": "permission", "tool_use_id": "", "allow": True},
        {"type": "permission", "tool_use_id": "x" * 201, "allow": False},
        {"type": "permission", "tool_use_id": "id", "allow": "false"},
    ],
)
def test_invalid_client_fields(message):
    """Reject inconsistent modes, out-of-bounds strings and coerced decisions."""
    with pytest.raises(ValidationError):
        CLIENT_ADAPTER.validate_json(json.dumps(message))


@pytest.mark.parametrize(
    "message",
    [
        {**SCRIPTED, "scenario_id": "s" * 64},
        {**LIVE, "question": "q" * 2000},
        {"type": "permission", "tool_use_id": "x" * 200, "allow": True},
        {"type": "stop"},
    ],
)
def test_valid_client_fields(message):
    """Accept the inclusive upper bounds of the protocol."""
    assert CLIENT_ADAPTER.validate_json(json.dumps(message)).type == message["type"]


def test_messages_are_frozen_and_closed():
    """Both directions reject unknown fields, and parsed models are immutable."""
    assert Permission.model_config["frozen"]
    with pytest.raises(ValidationError):
        SERVER_ADAPTER.validate_python(
            {"type": "error", "code": "internal", "message": "Failed.", "fatal": False, "extra": 1}
        )
