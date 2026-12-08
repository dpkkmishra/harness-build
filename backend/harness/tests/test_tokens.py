"""Pin the independent estimates and their rounding boundaries."""

import pytest

from harness_builder import (
    ContextTokens,
    Message,
    ModelResponse,
    ProviderBlock,
    TextBlock,
    ToolResultBlock,
    estimate_message_tokens,
    estimate_response_tokens,
    estimate_text_tokens,
    estimate_tools_tokens,
)

from .conftest import ADD_SPEC, use


@pytest.mark.parametrize(("text", "expected"), [("", 0), ("a", 1), ("😀" * 4, 1), ("abcde", 2)])
def test_text_estimate(text: str, expected: int) -> None:
    """Count characters and round up at four-character boundaries."""
    assert estimate_text_tokens(text) == expected


def test_estimate_per_block_and_spec() -> None:
    """Text, tool calls, results and specs contribute independently to totals."""
    opaque = ProviderBlock(provider="model", data={"payload": "x" * 2000})
    blocks = [TextBlock(text="x"), use(), opaque, TextBlock(text="y")]
    response = ModelResponse(content=blocks, stop_reason="tool_use")
    message = Message(
        role="user", content=[*response.content, ToolResultBlock(tool_use_id="a", content="5")]
    )
    assert estimate_response_tokens(response) == 1 + 16 + 1
    assert estimate_message_tokens(message) == 1 + 16 + 1 + 18
    assert estimate_message_tokens(Message(role="assistant", content=[opaque])) == 0
    assert estimate_tools_tokens([]) == 0
    assert estimate_tools_tokens([ADD_SPEC, ADD_SPEC]) == 82
    assert ContextTokens(system=3, tools=41, history=2).total == 46
