"""Compact conversation prefixes at complete assistant turns."""

import json
from collections.abc import Sequence

from ._model import Model
from .messages import (
    ContentBlock,
    Message,
    ProviderBlock,
    TextBlock,
    ToolResultBlock,
    ToolUseBlock,
)

MARKER_PREFIX = "[Earlier conversation compacted:"
DIGEST_HEADING = "Tool calls already made, oldest first:"
PLAN_HEADING = "Your plan:"
_MAX_DIGEST_LINES = 12
_MAX_DIGEST_CHARS = 2000
_MAX_ARGUMENT_CHARS = 80
_MAX_RESULT_CHARS = 200


def _is_marker(block: ContentBlock) -> bool:
    return isinstance(block, TextBlock) and block.text.startswith(MARKER_PREFIX)


def _one_line(text: str, limit: int) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= limit else flat[: limit - 1] + "…"


def _digest(removed: Sequence[Message]) -> list[str]:
    """Describe each removed tool call in one line, so the model does not repeat its work.

    Lines written by an earlier compaction are carried forward, newest last,
    and the whole digest is bounded so it can never outgrow what it replaces.
    """
    results = {
        block.tool_use_id: block
        for message in removed
        for block in message.content
        if isinstance(block, ToolResultBlock)
    }
    lines: list[str] = []
    for message in removed:
        for block in message.content:
            if _is_marker(block) and isinstance(block, TextBlock):
                lines.extend(line for line in block.text.splitlines() if line.startswith("- "))
            elif isinstance(block, ToolUseBlock):
                arguments = json.dumps(block.input, separators=(",", ":"), ensure_ascii=False)
                result = results.get(block.id)
                if result is None:
                    outcome = "no result"
                else:
                    outcome = ("failed: " if result.is_error else "") + _one_line(
                        result.content, _MAX_RESULT_CHARS
                    )
                lines.append(
                    f"- {block.name} {_one_line(arguments, _MAX_ARGUMENT_CHARS)} -> {outcome}"
                )
    lines = lines[-_MAX_DIGEST_LINES:]
    while lines and sum(len(line) + 1 for line in lines) > _MAX_DIGEST_CHARS:
        lines.pop(0)
    return lines


class CompactionResult(Model):
    """A compacted conversation and the disposition of its prefix."""

    messages: list[Message]
    removed_messages: int
    kept_question: bool


def compact(
    messages: Sequence[Message],
    *,
    keep_last_messages: int,
    keep_question: bool,
    plan: Sequence[str] = (),
) -> CompactionResult | None:
    """Replace the oldest removable prefix with a single user message.

    A conversation compacted many times still holds exactly one note. The
    note lists the tool calls that were removed, one line each, because a
    model that cannot see what it already did will do it again. Rewriting the
    prefix invalidates signed provider blocks, so both the question and the
    retained tail omit them.
    """
    for cut in range(len(messages) - keep_last_messages, 0, -1):
        if messages[cut].role == "assistant":
            break
    else:
        return None

    question: list[ContentBlock] = []
    if keep_question:
        for message in reversed(messages[:cut]):
            if message.role != "user" or any(
                isinstance(block, ToolResultBlock) for block in message.content
            ):
                continue
            question = [
                block
                for block in message.content
                if not isinstance(block, ProviderBlock) and not _is_marker(block)
            ]
            if question:
                break
    note = f"{MARKER_PREFIX} {cut} messages removed.]"
    digest = _digest(messages[:cut])
    if digest:
        note = "\n".join([note, DIGEST_HEADING, *digest])
    if plan:
        # The plan's last update may be among the removed messages.
        note = "\n".join([note, PLAN_HEADING, *plan])
    marker = TextBlock(text=note)
    prefix = Message(role="user", content=[*question, marker])
    kept = [message.without_provider_blocks() for message in messages[cut:]]
    return CompactionResult(
        messages=[prefix, *kept], removed_messages=cut, kept_question=bool(question)
    )
