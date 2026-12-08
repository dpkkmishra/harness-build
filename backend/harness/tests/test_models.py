"""Script indexing, JSON scripts and tool-error branching."""

import pytest

from harness_builder import (
    Message,
    ModelError,
    ScriptedModel,
    ScriptedTurn,
    ToolResultBlock,
)

from .conftest import answer, request


@pytest.mark.parametrize(
    ("messages", "expected"),
    [
        ([], "ok"),
        (
            [
                Message(
                    role="assistant",
                    content=[ToolResultBlock(tool_use_id="x", content="err", is_error=True)],
                )
            ],
            "ok",
        ),
        (
            [
                Message(
                    role="user",
                    content=[ToolResultBlock(tool_use_id="x", content="err", is_error=True)],
                ),
                Message.user_text("next"),
            ],
            "ok",
        ),
        (
            [Message(role="user", content=[ToolResultBlock(tool_use_id="x", content="success")])],
            "ok",
        ),
        (
            [
                Message(
                    role="user",
                    content=[
                        ToolResultBlock(tool_use_id="x", content="success"),
                        ToolResultBlock(tool_use_id="y", content="err", is_error=True),
                    ],
                )
            ],
            "error",
        ),
    ],
)
async def test_script_json_and_branch(messages: list[Message], expected: str) -> None:
    """A restored script branches on the last user message and records failed calls."""
    original = ScriptedModel(
        [ScriptedTurn(response=answer("ok"), on_tool_error=answer("error")), answer("last")]
    )
    model = ScriptedModel.from_json(original.to_json())
    call = request(*messages)
    assert await model.complete(call) == answer(expected)
    assert await model.complete(call) == answer("last")
    with pytest.raises(ModelError, match=r"^The script has no more turns\.$"):
        await model.complete(call)
    assert model.calls == [call] * 3
    assert model.to_json() == original.to_json()
