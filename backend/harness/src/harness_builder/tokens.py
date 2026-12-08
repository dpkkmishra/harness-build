"""Deterministic token estimates for the visible parts of a request."""

import json
from collections.abc import Sequence
from typing import Literal

from pydantic import BaseModel

from ._model import Model
from .messages import ContentBlock, Message, ModelResponse, ProviderBlock, TextBlock
from .models import ModelRequest
from .tools import ToolSpec


def estimate_text_tokens(text: str) -> int:
    """Count one token for every four characters, rounding up."""
    return (len(text) + 3) // 4


def _structured_tokens(value: BaseModel, *, include: set[str] | None = None) -> int:
    text = json.dumps(
        value.model_dump(mode="json", include=include), sort_keys=True, separators=(",", ":")
    )
    return estimate_text_tokens(text)


def _content_tokens(blocks: Sequence[ContentBlock]) -> int:
    count = 0
    for block in blocks:
        if isinstance(block, TextBlock):
            count += estimate_text_tokens(block.text)
        elif not isinstance(block, ProviderBlock):
            count += _structured_tokens(block)
    return count


def estimate_message_tokens(message: Message) -> int:
    """Estimate the visible content of one history message."""
    return _content_tokens(message.content)


def estimate_tools_tokens(specs: Sequence[ToolSpec]) -> int:
    """Estimate only the tool fields serialized for the model."""
    return sum(
        _structured_tokens(spec, include={"name", "description", "input_schema"}) for spec in specs
    )


def estimate_response_tokens(response: ModelResponse) -> int:
    """Estimate generated assistant content."""
    return _content_tokens(response.content)


class ContextTokens(Model):
    """Token estimates for each part of a model request."""

    system: int
    tools: int
    history: int

    @property
    def total(self) -> int:
        """Return the estimated input tokens for this context."""
        return self.system + self.tools + self.history


class PrefixReport(Model):
    """Estimated model-visible tokens shared with the previous request in this run."""

    total_tokens: int = 0
    reused_tokens: int = 0
    broken_by: Literal["tools", "system", "history"] | None = None


def prefix_report(
    previous: ModelRequest | None, current: ModelRequest, *, tokens: ContextTokens | None = None
) -> PrefixReport:
    """Compare model-facing tools, instructions and leading messages in provider order."""
    if tokens is None:
        tokens = context_tokens(current.system, current.tools, current.messages)
    if previous is None:
        return PrefixReport(total_tokens=tokens.total)
    fields = {"name", "description", "input_schema"}
    if current.tools != previous.tools and (
        [tool.model_dump(include=fields) for tool in previous.tools]
        != [tool.model_dump(include=fields) for tool in current.tools]
    ):
        return PrefixReport(total_tokens=tokens.total, broken_by="tools")
    if current.system != previous.system:
        return PrefixReport(
            total_tokens=tokens.total, reused_tokens=tokens.tools, broken_by="system"
        )
    for index, message in enumerate(previous.messages):
        if index >= len(current.messages) or message != current.messages[index]:
            leading = sum(estimate_message_tokens(m) for m in current.messages[:index])
            return PrefixReport(
                total_tokens=tokens.total,
                reused_tokens=tokens.tools + tokens.system + leading,
                broken_by="history",
            )
    added = sum(estimate_message_tokens(m) for m in current.messages[len(previous.messages) :])
    return PrefixReport(total_tokens=tokens.total, reused_tokens=tokens.total - added)


def context_tokens(
    system: str, tools: Sequence[ToolSpec], messages: Sequence[Message]
) -> ContextTokens:
    return ContextTokens(
        system=estimate_text_tokens(system),
        tools=estimate_tools_tokens(tools),
        history=sum(estimate_message_tokens(message) for message in messages),
    )
