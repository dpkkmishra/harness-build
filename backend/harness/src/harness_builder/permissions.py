"""The boundary between the permission gate and its decision maker."""

import json
from collections.abc import Sequence
from typing import Literal, Protocol, Self

from pydantic import Field, model_validator

from ._model import Model
from .patterns import glob_match
from .tools import ToolCall, ToolSpec


class PermissionRequest(Model):
    """The proposed call and the spec of the registered tool."""

    call: ToolCall
    spec: ToolSpec


class PermissionResolver(Protocol):
    """Answer a harness request for permission."""

    async def resolve(self, request: PermissionRequest) -> bool:
        """Return True to allow the proposed call."""
        ...


class PermissionRule(Model):
    """A decision for calls matching a tool and optional input pattern."""

    tool: str = Field(default="*", min_length=1, max_length=64)
    field: str | None = Field(default=None, min_length=1, max_length=64)
    pattern: str | None = Field(default=None, min_length=1, max_length=200)
    decision: Literal["allow", "ask", "deny"]

    @model_validator(mode="after")
    def _field_needs_pattern(self) -> Self:
        if self.field is not None and self.pattern is None:
            raise ValueError("A field requires a pattern.")
        return self


class PermissionVerdict(Model):
    """The winning decision and the index of the rule that supplied it."""

    decision: Literal["allow", "ask", "deny"]
    rule_index: int | None


def rule_target(call: ToolCall, field: str | None) -> str | None:
    """Select a string field verbatim or serialize the selected JSON value."""
    if field is None:
        value = call.input
    else:
        if field not in call.input:
            return None
        value = call.input[field]
        if isinstance(value, str):
            return value
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def rule_matches(rule: PermissionRule, call: ToolCall) -> bool:
    """Check the tool name and, when present, the glob against its target."""
    if not glob_match(rule.tool, call.name):
        return False
    if rule.pattern is None:
        return True
    target = rule_target(call, rule.field)
    return target is not None and glob_match(rule.pattern, target)


def evaluate_rules(
    rules: Sequence[PermissionRule], default: Literal["allow", "ask", "deny"], call: ToolCall
) -> PermissionVerdict:
    """Select the first most restrictive matching rule, falling back to the default."""
    rank = {"allow": 0, "ask": 1, "deny": 2}
    decision = default
    winner = None
    for index, rule in enumerate(rules):
        if rule_matches(rule, call) and (winner is None or rank[rule.decision] > rank[decision]):
            decision = rule.decision
            winner = index
            if decision == "deny":
                break
    return PermissionVerdict(decision=decision, rule_index=winner)
