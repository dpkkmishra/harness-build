"""Declarative tool hooks and their input and output transformations."""

import re
from typing import Annotated, Literal, Self

from pydantic import Field, field_validator, model_validator

from ._model import Model
from .patterns import glob_match
from .permissions import rule_target
from .tools import ToolCall


class LogHook(Model):
    """Emit a message before or after a matching tool runs."""

    type: Literal["log"] = "log"
    when: Literal["before_tool", "after_tool"]
    tool: str = Field(default="*", min_length=1, max_length=64)
    message: str = Field(default="", max_length=200)


class BlockHook(Model):
    """Prevent a tool call whose input matches the glob."""

    type: Literal["block"] = "block"
    tool: str = Field(default="*", min_length=1, max_length=64)
    field: str | None = Field(default=None, min_length=1, max_length=64)
    pattern: str = Field(min_length=1, max_length=200)
    message: str = Field(default="Blocked by a hook.", max_length=200)


type _Detector = Literal["email", "secret_key"]


class RedactHook(Model):
    """Replace literal terms and detected values in a tool result."""

    type: Literal["redact"] = "redact"
    tool: str = Field(default="*", min_length=1, max_length=64)
    terms: list[Annotated[str, Field(min_length=1, max_length=200)]] = Field(
        default_factory=list, max_length=50
    )
    detect: list[_Detector] = Field(default_factory=list)
    replacement: str = Field(default="[redacted]", max_length=50)

    @field_validator("detect")
    @classmethod
    def _unique_detectors(cls, names: list[_Detector]) -> list[_Detector]:
        if len(names) != len(set(names)):
            raise ValueError("Detectors must be unique.")
        return names

    @model_validator(mode="after")
    def _require_matches(self) -> Self:
        if not self.terms and not self.detect:
            raise ValueError("Redaction requires a term or detector.")
        return self


type Hook = Annotated[LogHook | BlockHook | RedactHook, Field(discriminator="type")]

_DETECTORS = {
    "email": re.compile(r"[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,255}\.[A-Za-z]{2,24}"),
    "secret_key": re.compile(
        r"(?:sk[-_]|pk_|rk_)[A-Za-z0-9_-]{16,200}|"
        r"(?:gh[pos]_|github_pat_)[A-Za-z0-9_]{20,255}|"
        r"AKIA[A-Z0-9]{16}|xox[bpa]-[A-Za-z0-9-]{10,200}"
    ),
}


def hook_applies(hook: Hook, call: ToolCall) -> bool:
    """Check whether the hook selects this tool."""
    return hook.tool in ("*", call.name)


def block_matches(hook: BlockHook, call: ToolCall) -> bool:
    """Match a blocking hook against the selected tool and input."""
    if not hook_applies(hook, call):
        return False
    target = rule_target(call, hook.field)
    return target is not None and glob_match(hook.pattern, target)


MAX_REDACTED_CHARS = 1_000_000

TOO_LARGE_MESSAGE = "The redacted result would be too large."


class RedactionTooLargeError(Exception):
    """Redacting would grow the text past the size limit."""


def redact(hook: RedactHook, text: str, *, max_chars: int = MAX_REDACTED_CHARS) -> tuple[str, int]:
    """Apply literal terms and then fixed detectors in declaration order.

    A replacement may be longer than what it replaces, and each term works on
    the output of the one before, so a handful of short terms could otherwise
    multiply a result many times over. Any step that would grow the text past
    `max_chars` raises `RedactionTooLargeError` instead. For literal terms the
    size is worked out before the new text is built.
    """
    replacements = 0
    for term in hook.terms:
        found = text.count(term)
        growth = found * (len(hook.replacement) - len(term))
        if growth > 0 and len(text) + growth > max_chars:
            raise RedactionTooLargeError
        text = text.replace(term, hook.replacement)
        replacements += found
    for name in hook.detect:
        redacted, found = _DETECTORS[name].subn(lambda _: hook.replacement, text)
        if len(redacted) > max(len(text), max_chars):
            raise RedactionTooLargeError
        text = redacted
        replacements += found
    return text, replacements
