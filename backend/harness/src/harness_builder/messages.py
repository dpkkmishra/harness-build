"""Provider-neutral messages and model responses."""

from __future__ import annotations

from typing import Annotated, Literal, Self

from pydantic import Field, JsonValue, model_validator

from ._model import Model


class TextBlock(Model):
    """Plain conversation text."""

    type: Literal["text"] = "text"
    text: str


class ToolUseBlock(Model):
    """A model's request to call a named tool."""

    type: Literal["tool_use"] = "tool_use"
    id: str
    name: str
    input: dict[str, JsonValue]


class ToolResultBlock(Model):
    """The result of one tool use, linked by ID."""

    type: Literal["tool_result"] = "tool_result"
    tool_use_id: str
    content: str
    is_error: bool = False


class ProviderBlock(Model):
    """Opaque provider data carried through the conversation."""

    type: Literal["provider"] = "provider"
    provider: str
    data: dict[str, JsonValue]


type ContentBlock = Annotated[
    TextBlock | ToolUseBlock | ToolResultBlock | ProviderBlock, Field(discriminator="type")
]
type _ResponseBlock = Annotated[
    TextBlock | ToolUseBlock | ProviderBlock, Field(discriminator="type")
]


class Message(Model):
    """An ordered set of content blocks from one participant."""

    role: Literal["user", "assistant"]
    content: list[ContentBlock]

    @classmethod
    def user_text(cls, text: str) -> Self:
        """Build a user message containing one text block."""
        return cls(role="user", content=[TextBlock(text=text)])

    def without_provider_blocks(self) -> Self:
        """Keep the visible message when its original prompt prefix cannot be preserved."""
        visible = [b for b in self.content if not isinstance(b, ProviderBlock)]
        return self.model_copy(
            update={"content": visible or [TextBlock(text="(no visible reply)")]}
        )

    def text(self) -> str:
        """Join the message's text blocks in order."""
        return "".join(block.text for block in self.content if isinstance(block, TextBlock))


class Usage(Model):
    """Input, output and cache token counts for model calls."""

    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    cache_read_input_tokens: int = Field(default=0, ge=0)
    cache_creation_input_tokens: int = Field(default=0, ge=0)

    @property
    def total(self) -> int:
        """Return the input and output tokens used."""
        return self.input_tokens + self.output_tokens

    def __add__(self, other: Usage) -> Usage:
        """Sum each counter independently."""
        return Usage(
            input_tokens=self.input_tokens + other.input_tokens,
            output_tokens=self.output_tokens + other.output_tokens,
            cache_read_input_tokens=self.cache_read_input_tokens + other.cache_read_input_tokens,
            cache_creation_input_tokens=self.cache_creation_input_tokens
            + other.cache_creation_input_tokens,
        )


type StopReason = Literal["end_turn", "tool_use", "max_tokens", "refusal"]


class ModelResponse(Model):
    """Assistant content, the reason generation ended, and optional measured usage."""

    content: list[_ResponseBlock]
    stop_reason: StopReason
    usage: Usage | None = None

    @model_validator(mode="after")
    def _check_tool_use(self) -> Self:
        if (self.stop_reason == "tool_use") != bool(self.tool_uses()):
            raise ValueError("The tool_use stop reason requires and must accompany tool uses.")
        return self

    def tool_uses(self) -> list[ToolUseBlock]:
        """Return tool calls in the order requested."""
        return [block for block in self.content if isinstance(block, ToolUseBlock)]

    def text(self) -> str:
        """Join the response's text blocks in order."""
        return "".join(block.text for block in self.content if isinstance(block, TextBlock))
