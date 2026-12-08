"""Offline Messages client and SDK objects shared by adapter and WebSocket tests."""

from collections import deque
from collections.abc import Awaitable, Callable
from typing import Any, cast

import anthropic
import httpx2
from anthropic import types

MODEL = "claude-haiku-5-5"
THINKING = types.ThinkingBlock(type="thinking", thinking="", signature="signed-thinking")
ANSWER = types.TextBlock(type="text", text="Five.")
type Reply = types.Message | BaseException | Callable[[], Awaitable[types.Message]]


class StandIn:
    """Record exactly the keyword arguments passed to messages.create."""

    def __init__(self, *replies: Reply) -> None:
        self.messages = self
        self.calls: list[dict[str, Any]] = []
        self.replies: deque[Reply] = deque(replies)

    @property
    def client(self) -> anthropic.AsyncAnthropic:
        """Present the tested subset of the SDK interface at the injection boundary."""
        return cast(anthropic.AsyncAnthropic, self)

    async def create(self, **kwargs: Any) -> types.Message:
        """Return, raise, or wait for the next scripted outcome."""
        self.calls.append(kwargs)
        reply = self.replies.popleft()
        if isinstance(reply, BaseException):
            raise reply
        if isinstance(reply, types.Message):
            return reply
        return await reply()


def message(
    *content: types.ContentBlock,
    reason: types.StopReason = "end_turn",
    usage: types.Usage | None = None,
) -> types.Message:
    """Build an SDK message with measured usage."""
    return types.Message(
        id="m1",
        model=MODEL,
        role="assistant",
        type="message",
        content=list(content),
        stop_reason=reason,
        usage=usage or types.Usage(input_tokens=3, output_tokens=2),
    )


def tool(name: str, **arguments: object) -> types.ToolUseBlock:
    """Build an SDK tool use with a stable id."""
    return types.ToolUseBlock(type="tool_use", id="t1", name=name, input=arguments)


def errors() -> list[tuple[Exception, str]]:
    """Pair real SDK exceptions with the exact public error text."""
    request = httpx2.Request("POST", "https://example.invalid/v1/messages")
    cases: list[tuple[Exception, str]] = []
    for kind, status, expected in [
        (anthropic.RateLimitError, 429, "The model is busy. Try again in a moment."),
        (anthropic.OverloadedError, 529, "The model is busy. Try again in a moment."),
        (anthropic.AuthenticationError, 401, "The server's model key was not accepted."),
        (anthropic.PermissionDeniedError, 403, "The server's model key was not accepted."),
        (anthropic.BadRequestError, 400, "The model rejected the request."),
        (anthropic.APIStatusError, 418, "The model rejected the request."),
        (anthropic.InternalServerError, 503, "The model service had a problem."),
    ]:
        response = httpx2.Response(status, request=request)
        cases.append((kind("private error", response=response, body=None), expected))
    return [
        *cases,
        (anthropic.APITimeoutError(request), "The model took too long to answer."),
        (anthropic.APIConnectionError(request=request), "The model could not be reached."),
        (anthropic.AnthropicError("private error"), "The model service had a problem."),
    ]
