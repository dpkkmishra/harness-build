"""Definition defaults, constraints and section boundaries."""

from collections.abc import Callable

import pytest
from pydantic import ValidationError

from harness_builder import (
    BlockHook,
    ContextConfig,
    HarnessDefinition,
    LogHook,
    LoopConfig,
    ModelConfig,
    PermissionsConfig,
    RedactHook,
    ToolsConfig,
)


def test_defaults_and_independent_tool_lists() -> None:
    """Minimal definitions expand into independent settings for every section."""
    definition = HarnessDefinition(id="a0-9", name="A")
    assert definition.model_dump(
        exclude={
            "context": {"compaction", "truncation"},
            "tools": {"hooks"},
            "permissions": {"rules"},
        }
    ) == {
        "schema_version": 1,
        "id": "a0-9",
        "name": "A",
        "description": "",
        "context": {"system_prompt": "", "instruction_files": []},
        "model": {"cache_prompt": False, "adapter": "scripted", "max_output_tokens": 1024},
        "tools": {"enabled": [], "reuse_results": False, "on_unknown_tool": "error_result"},
        "skills": {"enabled": []},
        "sub_agents": {"offered": [], "max_runs": 3},
        "plan": {"enabled": False, "max_steps": 12},
        "finish": {"require_plan_done": False, "require_tools": [], "max_send_backs": 2},
        "permissions": {"default": "allow"},
        "loop": {"max_turns": 8, "token_budget": None},
        "cache": {
            "enabled": False,
            "match": "exact",
            "min_similarity": 0.94,
            "guard_details": True,
            "ttl_seconds": 900,
            "store_tool_answers": False,
        },
        "retrieval": {
            "enabled": False,
            "mode": "hybrid",
            "rewrite": True,
            "top_k": 8,
            "rerank": True,
            "keep": 4,
            "min_score": 0.0,
            "require_citations": True,
            "on_ungrounded": "retry",
        },
        "voice": {
            "enabled": False,
            "min_confidence": 0.6,
            "max_spoken_chars": 400,
            "filler": "One moment while I check.",
        },
    }
    assert definition.tools.enabled is not HarnessDefinition(id="b", name="B").tools.enabled


@pytest.mark.parametrize(
    "changes",
    [
        {"schema_version": 2},
        {"id": ""},
        {"context": {"instruction_files": ["one"] * 6}},
        {"plan": {"max_steps": 0}},
        {"plan": {"max_steps": 31}},
        {"finish": {"require_tools": ["tool"] * 6}},
        {"finish": {"require_tools": ["t" * 65]}},
        {"finish": {"require_tools": ["bad/name"]}},
        {"finish": {"max_send_backs": -1}},
        {"finish": {"max_send_backs": 6}},
        {"context": {"truncation": {"keep": "tail"}}},
        {"id": "-a"},
        {"id": "A"},
        {"id": "a" * 64},
        {"name": ""},
        {"name": "n" * 81},
        {"model": {"max_output_tokens": 0}},
        {"model": {"max_output_tokens": 128_001}},
        {"model": {"adapter": "unknown"}},
        {"loop": {"max_turns": 0}},
        {"loop": {"max_turns": 101}},
        {"loop": {"token_budget": 0}},
        {"tools": {"enabled": ["add", "add"]}},
        {"tools": {"on_unknown_tool": "ignore"}},
        {"permissions": {"default": "ignore"}},
    ],
)
def test_invalid_definitions(changes: dict[str, object]) -> None:
    """Reject out-of-range values, malformed identifiers and unknown policies."""
    with pytest.raises(ValidationError):
        HarnessDefinition.model_validate({"id": "a", "name": "Test", **changes})


def test_valid_endpoints_and_section_types() -> None:
    """The inclusive endpoints survive serialization."""
    definition = HarnessDefinition(
        id="0" + "-" * 62,
        name="x" * 80,
        context=ContextConfig(system_prompt="hello"),
        model=ModelConfig(adapter="own_key", max_output_tokens=128_000),
        tools=ToolsConfig(enabled=["b", "a"]),
        permissions=PermissionsConfig(default="ask"),
        loop=LoopConfig(max_turns=100, token_budget=1),
    )
    assert HarnessDefinition.model_validate_json(definition.model_dump_json()) == definition
    assert (
        ModelConfig(max_output_tokens=1).max_output_tokens == LoopConfig(max_turns=1).max_turns == 1
    )


def test_slot_defaults() -> None:
    """Old definitions deserialize with every optional node disabled."""
    definition = HarnessDefinition.model_validate({"id": "a", "name": "A", "context": {}})
    assert definition.context.compaction.model_dump() == {
        "enabled": False,
        "trigger_tokens": 4000,
        "keep_last_messages": 4,
        "keep_question": True,
    }
    assert definition.context.truncation.model_dump() == {
        "enabled": False,
        "max_result_chars": 2000,
        "keep": "head",
    }
    assert definition.tools.hooks == [] and definition.permissions.rules == []


@pytest.mark.parametrize(
    "changes",
    [
        {"context": {"compaction": {"enabled": "maybe"}}},
        {"context": {"compaction": {"trigger_tokens": 0}}},
        {"context": {"compaction": {"keep_last_messages": 0}}},
        {"context": {"compaction": {"keep_last_messages": 101}}},
        {"context": {"compaction": {"keep_question": "maybe"}}},
        {"context": {"truncation": {"enabled": "maybe"}}},
        {"context": {"truncation": {"max_result_chars": 0}}},
        {"context": {"truncation": {"max_result_chars": 1_000_001}}},
        {"permissions": {"rules": [{"decision": "ask"}] * 51}},
        {"tools": {"hooks": [{"type": "log", "when": "before_tool"}] * 21}},
    ],
)
def test_invalid_slot_settings(changes: dict[str, object]) -> None:
    """Enforce context settings and list limits through the harness definition."""
    with pytest.raises(ValidationError):
        HarnessDefinition.model_validate({"id": "a", "name": "A", **changes})


@pytest.mark.parametrize(
    "hook",
    [
        {"type": "other"},
        {"when": "before_tool"},
        {"type": "log"},
        {"type": "log", "when": "later"},
        {"type": "log", "when": "after_tool", "message": "m" * 201},
        {"type": "block"},
        {"type": "block", "pattern": ""},
        {"type": "block", "pattern": "p" * 201},
        {"type": "block", "pattern": "*", "message": "m" * 201},
        {"type": "block", "pattern": "*", "field": 3},
        {"type": "redact"},
        {"type": "redact", "terms": [""]},
        {"type": "redact", "terms": ["t" * 201]},
        {"type": "redact", "terms": ["x"] * 51},
        {"type": "redact", "detect": ["other"]},
        {"type": "redact", "detect": ["email", "email"]},
        {"type": "redact", "terms": ["x"], "replacement": "r" * 51},
        {"type": "log", "when": "before_tool", "tool": None},
        {"type": "block", "pattern": "*", "tool": None},
        {"type": "redact", "detect": ["email"], "tool": None},
    ],
)
def test_invalid_hook_settings(hook: dict[str, object]) -> None:
    """Validate hook discriminators, required fields and bounded strings."""
    with pytest.raises(ValidationError):
        ToolsConfig.model_validate({"hooks": [hook]})


def test_slot_endpoints_round_trip() -> None:
    """Maximum list and string lengths and inclusive numeric limits serialize."""
    tool, field, pattern = "t" * 64, "f" * 64, "p" * 200
    hooks = [
        {"type": "log", "when": "before_tool", "tool": tool, "message": "m" * 200},
        {"type": "block", "tool": tool, "field": field, "pattern": pattern, "message": "m" * 200},
        {
            "type": "redact",
            "tool": tool,
            "terms": [pattern] * 50,
            "detect": ["secret_key", "email"],
            "replacement": "r" * 50,
        },
    ]
    for keep, limit in [(1, 1), (100, 1_000_000)]:
        definition = HarnessDefinition.model_validate(
            {
                "id": "a",
                "name": "A",
                "context": {
                    "compaction": {
                        "enabled": True,
                        "trigger_tokens": 1,
                        "keep_last_messages": keep,
                        "keep_question": False,
                    },
                    "truncation": {"enabled": True, "max_result_chars": limit},
                },
                "permissions": {
                    "rules": [{"tool": tool, "field": field, "pattern": pattern, "decision": "ask"}]
                    * 50
                },
                "tools": {"hooks": hooks + [hooks[0]] * 17},
            }
        )
        assert HarnessDefinition.model_validate_json(definition.model_dump_json()) == definition


@pytest.mark.parametrize(
    "build",
    [
        lambda: ContextConfig(system_prompt="x" * 20_001),
        lambda: HarnessDefinition(id="a", name="A", description="x" * 501),
        lambda: ToolsConfig(enabled=["has space"]),
        lambda: ToolsConfig(enabled=["x" * 65]),
        lambda: ToolsConfig(enabled=[""]),
        lambda: ToolsConfig(enabled=[f"tool_{index}" for index in range(51)]),
        lambda: LogHook(when="before_tool", tool="x" * 65),
        lambda: BlockHook(tool="", pattern="*"),
        lambda: BlockHook(field="x" * 65, pattern="*"),
        lambda: RedactHook(tool="x" * 65, terms=["a"]),
    ],
)
def test_free_text_and_lists_are_bounded(build: Callable[[], object]) -> None:
    """Definitions come from anonymous visitors, so every field has a size limit."""
    with pytest.raises(ValidationError):
        build()


def test_bounds_accept_their_largest_values() -> None:
    ContextConfig(system_prompt="x" * 20_000)
    HarnessDefinition(id="a", name="A", description="x" * 500)
    ToolsConfig(enabled=[f"tool-{index}" for index in range(50)])
    LogHook(when="before_tool", tool="x" * 64)
