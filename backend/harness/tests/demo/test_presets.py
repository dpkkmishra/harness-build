"""Declarative settings and serialization of each showcase harness."""

import pytest

from harness_builder import (
    BlockHook,
    CompactionConfig,
    HarnessDefinition,
    LogHook,
    LoopConfig,
    PermissionRule,
    PermissionsConfig,
    RedactHook,
    TruncationConfig,
)
from harness_builder.demo import DEMO_TOOL_SPECS, PRESETS, get_preset


def test_preset_catalog() -> None:
    """The menu has eight distinct ids and every definition names registered tools."""
    assert [preset.id for preset in PRESETS] == [
        "everyday-assistant",
        "locked-down-reviewer",
        "long-run-researcher",
        "grounded-researcher",
        "voice-receptionist",
        "cached-helpdesk",
        "coding-agent",
        "lead-with-sub-agents",
    ]
    for preset in PRESETS:
        assert get_preset(preset.id) == preset
        assert HarnessDefinition.model_validate(preset.model_dump()) == preset
        assert HarnessDefinition.model_validate_json(preset.model_dump_json()) == preset
        assert set(preset.tools.enabled) <= {spec.name for spec in DEMO_TOOL_SPECS}
        assert preset.model.adapter == "scripted"
    with pytest.raises(KeyError):
        get_preset("missing")


def test_everyday_assistant() -> None:
    """The assistant logs every executed call and requests approval for both mutations."""
    preset = get_preset("everyday-assistant")
    assert preset.name == "Everyday assistant"
    assert preset.tools.enabled == [
        s.name
        for s in DEMO_TOOL_SPECS
        if s.kind == "function" and s.name not in {"delete_file", "run_tests"}
    ]
    assert preset.tools.on_unknown_tool == "error_result"
    assert preset.tools.hooks == [
        LogHook(when="before_tool", message="Tool call started"),
        LogHook(when="after_tool", message="Tool call finished"),
    ]
    assert preset.permissions == PermissionsConfig(
        default="allow",
        rules=[
            PermissionRule(tool="write_file", decision="ask"),
            PermissionRule(tool="add_note", decision="ask"),
        ],
    )
    assert not preset.context.compaction.enabled and not preset.context.truncation.enabled
    assert preset.loop == LoopConfig(max_turns=8, token_budget=None)


def test_locked_down_reviewer() -> None:
    """The reviewer uses an allow list, denies writes and blocks secret reads."""
    preset = get_preset("locked-down-reviewer")
    assert preset.name == "Locked-down reviewer"
    assert preset.tools.enabled == ["list_files", "read_file", "search_docs", "write_file"]
    assert preset.tools.on_unknown_tool == "stop"
    assert preset.tools.hooks == [
        BlockHook(
            tool="read_file",
            field="path",
            pattern="secrets/*",
            message="Secret files are off limits.",
        ),
        BlockHook(
            tool="read_file", field="path", pattern="*.env", message="Secret files are off limits."
        ),
        RedactHook(detect=["email", "secret_key"]),
    ]
    assert preset.permissions == PermissionsConfig(
        default="deny",
        rules=[
            PermissionRule(tool=name, decision="allow")
            for name in ("list_files", "read_file", "search_docs")
        ],
    )
    assert not preset.context.compaction.enabled and not preset.context.truncation.enabled
    assert preset.loop == LoopConfig(max_turns=6, token_budget=None)


def test_long_run_researcher() -> None:
    """Research requests bound both tool results and accumulated context."""
    preset = get_preset("long-run-researcher")
    assert preset.name == "Long-run researcher"
    assert preset.tools.enabled == [
        "list_files",
        "read_file",
        "search_docs",
        "calculator",
        "add_note",
        "list_notes",
    ]
    assert preset.tools.on_unknown_tool == "error_result" and preset.tools.hooks == []
    assert preset.permissions == PermissionsConfig(default="allow", rules=[])
    assert preset.context.compaction == CompactionConfig(
        enabled=True, trigger_tokens=1200, keep_last_messages=4, keep_question=True
    )
    assert preset.context.truncation == TruncationConfig(enabled=True, max_result_chars=1500)
    assert preset.loop == LoopConfig(max_turns=12, token_budget=20_000)
