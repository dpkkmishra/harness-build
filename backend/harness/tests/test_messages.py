"""Conversation block, validation and accounting contracts."""

import pytest
from pydantic import ValidationError

from harness_builder import Message, ModelResponse, ProviderBlock, TextBlock, ToolResultBlock, Usage

from .conftest import use


def test_ordered_blocks_and_text_helpers() -> None:
    """Interleaved opaque blocks and tool uses survive a JSON round trip."""
    opaque = ProviderBlock(provider="example", data={"nested": [True, {"x": "untouched"}]})
    response = ModelResponse(
        content=[TextBlock(text="one"), use("1"), opaque, use("2"), TextBlock(text="two")],
        stop_reason="tool_use",
    )
    message = Message(role="assistant", content=[*response.content])
    assert response.text() == message.text() == "onetwo"
    assert response.tool_uses() == [use("1"), use("2")]
    assert Message.model_validate_json(message.model_dump_json()) == message
    assert Message.user_text("hello").content == [TextBlock(text="hello")]


@pytest.mark.parametrize("reason", ["end_turn", "refusal", "max_tokens", "tool_use"])
def test_tool_use_stop_reason_is_bidirectional(reason: str) -> None:
    """Check both inconsistent combinations of tool uses and stop reasons."""
    with pytest.raises(ValidationError, match="tool_use stop reason"):
        ModelResponse.model_validate(
            {"stop_reason": reason, "content": [] if reason == "tool_use" else [use()]}
        )


def test_assistant_response_rejects_tool_results() -> None:
    """A tool result belongs in the following user message."""
    with pytest.raises(ValidationError):
        ModelResponse.model_validate(
            {"stop_reason": "end_turn", "content": [ToolResultBlock(tool_use_id="a", content="5")]}
        )


def test_usage_sums_cache_counters_independently() -> None:
    """Cache counters survive addition without increasing the token budget charge."""
    a = Usage(input_tokens=2, output_tokens=3, cache_read_input_tokens=5)
    b = Usage(input_tokens=7, output_tokens=11, cache_creation_input_tokens=13)
    assert a + b == Usage(
        input_tokens=9, output_tokens=14, cache_read_input_tokens=5, cache_creation_input_tokens=13
    )
    assert (a + b).total == 23


@pytest.mark.parametrize("field", Usage.model_fields)
def test_usage_counters_are_nonnegative(field: str) -> None:
    """Every usage counter has the same lower bound."""
    with pytest.raises(ValidationError):
        Usage.model_validate({"input_tokens": 0, "output_tokens": 0, field: -1})
