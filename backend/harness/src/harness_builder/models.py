"""Model adapter contracts and a deterministic scripted adapter."""

from collections.abc import Sequence
from typing import Protocol, Self

from pydantic import Field, TypeAdapter

from ._model import Model
from .messages import Message, ModelResponse, ToolResultBlock
from .tools import ToolSpec


class ModelRequest(Model):
    """Everything the model receives on one turn."""

    system: str
    messages: list[Message]
    tools: list[ToolSpec]
    max_output_tokens: int
    cache_prompt: bool = False


class ModelError(Exception):
    """A model adapter could not produce a response."""


class ModelAdapter(Protocol):
    """A provider-neutral source of assistant responses."""

    name: str

    async def complete(self, request: ModelRequest) -> ModelResponse:
        """Produce the next assistant response."""
        ...


class TextBranch(Model):
    """A response for when the last tool result contains the given words."""

    contains: str = Field(min_length=1, max_length=80)
    response: ModelResponse


class ScriptedTurn(Model):
    """A response with optional branches for what the last tool results said.

    A sub-agent that could not do its task still returns an ordinary result, so a
    script that must answer differently then branches on the words of the report.
    The words are checked first; any error result selects `on_tool_error` next.
    """

    response: ModelResponse
    on_tool_error: ModelResponse | None = None
    on_result_text: TextBranch | None = None


_SCRIPT = TypeAdapter(list[ScriptedTurn])


class ScriptedModel:
    """Play a script one call at a time and retain each request."""

    name = "scripted"

    def __init__(self, turns: Sequence[ScriptedTurn | ModelResponse]) -> None:
        self._turns = [
            turn if isinstance(turn, ScriptedTurn) else ScriptedTurn(response=turn)
            for turn in turns
        ]
        self.calls: list[ModelRequest] = []

    async def complete(self, request: ModelRequest) -> ModelResponse:
        """Choose the response for this call and the last user message."""
        index = len(self.calls)
        self.calls.append(request)
        if index >= len(self._turns):
            raise ModelError("The script has no more turns.")
        turn = self._turns[index]
        last = request.messages[-1] if request.messages else None
        results = (
            [block for block in last.content if isinstance(block, ToolResultBlock)]
            if last is not None and last.role == "user"
            else []
        )
        branch = turn.on_result_text
        if branch is not None and any(branch.contains in result.content for result in results):
            return branch.response
        if turn.on_tool_error is not None and any(result.is_error for result in results):
            return turn.on_tool_error
        return turn.response

    @classmethod
    def from_json(cls, data: str) -> Self:
        """Read a JSON array of scripted turns into a fresh adapter."""
        return cls(_SCRIPT.validate_json(data))

    def to_json(self) -> str:
        """Serialize the complete script, including its error branches."""
        return _SCRIPT.dump_json(self._turns).decode()
