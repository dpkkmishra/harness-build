"""Limit the tool result text included in the conversation."""

from typing import Literal


def truncate_result(
    content: str, max_chars: int, keep: Literal["head", "head_and_tail"] = "head"
) -> str | None:
    """Keep a prefix and report omitted characters when the result exceeds the limit."""
    total = len(content)
    if total <= max_chars:
        return None
    marker = f"[Truncated: {total - max_chars} of {total} characters omitted.]"
    if keep == "head_and_tail":
        head = 2 * max_chars // 3
        tail = max_chars - head
        return f"{content[:head]}\n{marker}\n{content[total - tail :]}"
    return f"{content[:max_chars]}\n{marker}"
