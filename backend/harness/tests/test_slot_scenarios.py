"""Golden off/on traces for each optional slot in the loop."""

import pytest

from harness_builder import (
    BlockHook,
    CompactionConfig,
    ContextBuilt,
    ContextCompacted,
    ContextTokens,
    FunctionTool,
    Harness,
    HookRan,
    LogHook,
    Message,
    NodeStarted,
    PermissionDecided,
    PermissionRule,
    RedactHook,
    RunResult,
    TextBlock,
    ToolFinished,
    ToolResultBlock,
    ToolResultTruncated,
    TruncationConfig,
)

from .conftest import (
    ADD_SPEC,
    QUESTION,
    FakeClock,
    answer,
    assert_trace,
    events_of,
    make_harness,
    script,
    tool_turn,
    use,
)

MODEL = "node_started context_built node_started model_called"
GATE = "node_started tool_routed node_started permission_decided"
EXECUTE = "node_started tool_finished"
CHECK = "node_started loop_checked"
HOOK = "node_started hook_ran"
COMPACT = "node_started context_compacted"
TRUNCATE = "node_started tool_result_truncated"
TOOL_TURN = f"{MODEL} {GATE} {EXECUTE} {CHECK}"
FINAL_TURN = f"{MODEL} {CHECK} run_finished"
NORMAL = f"run_started {TOOL_TURN} {FINAL_TURN}"


async def _trace(harness: Harness, expected: str) -> RunResult:
    run = await harness.run(QUESTION)
    assert isinstance(harness.clock, FakeClock)
    assert_trace(run, harness.clock, expected)
    for event in run.events:
        if isinstance(event, (ContextCompacted, HookRan, ToolResultTruncated)):
            start = run.events[event.seq - 1]
            assert isinstance(start, NodeStarted)
            assert start.turn == event.turn and event.duration_ms == 10
            if isinstance(event, ContextCompacted):
                assert (start.node, start.tool_use_id) == ("compaction", None)
            else:
                node = "hook" if isinstance(event, HookRan) else "truncate_result"
                assert (start.node, start.tool_use_id) == (node, event.tool_use_id)
                assert event.tool_name == "add"
    return run


@pytest.mark.parametrize("keep_question", [True, False])
async def test_compaction_trace(keep_question: bool) -> None:
    """At the trigger there is no cut; above it turn three receives one compacted prefix."""
    turns = [tool_turn(use()), tool_turn(use("b")), answer("done")]
    off = await _trace(make_harness(turns), f"run_started {TOOL_TURN} {TOOL_TURN} {FINAL_TURN}")
    config = CompactionConfig(
        enabled=True, trigger_tokens=80, keep_last_messages=2, keep_question=keep_question
    )
    on = await _trace(
        make_harness(turns, compaction=config),
        f"run_started {TOOL_TURN} {TOOL_TURN} {COMPACT} {FINAL_TURN}",
    )
    (cut,) = events_of(on, ContextCompacted)
    assert (cut.turn, cut.removed_messages, cut.kept_question) == (3, 3, keep_question)
    marker = TextBlock(
        text="[Earlier conversation compacted: 3 messages removed.]\n"
        "Tool calls already made, oldest first:\n"
        '- add {"b":3,"a":2} -> 5'
    )
    prefix = Message(
        role="user", content=[TextBlock(text=QUESTION), marker] if keep_question else [marker]
    )
    assert events_of(off, ContextBuilt)[1].tokens.total == config.trigger_tokens
    assert (
        cut.tokens_before
        == events_of(off, ContextBuilt)[2].tokens
        == ContextTokens(system=3, tools=41, history=70)
    )
    assert cut.tokens_after == ContextTokens(
        system=3, tools=41, history=66 if keep_question else 64
    )
    context = events_of(on, ContextBuilt)[2]
    assert context.seq == cut.seq + 2 and context.tokens == cut.tokens_after
    assert context.messages == [prefix, *off.messages[3:-1]] == on.messages[:-1]


async def test_truncation_trace() -> None:
    """The raw result is observable before the clipped result enters the next context."""
    raw = "0123456789" * 10
    tool = FunctionTool(ADD_SPEC, lambda _: raw)
    off = await _trace(make_harness(script(), tools=[tool]), NORMAL)
    on = await _trace(
        make_harness(
            script(), tools=[tool], truncation=TruncationConfig(enabled=True, max_result_chars=10)
        ),
        f"run_started {MODEL} {GATE} {EXECUTE} {TRUNCATE} {CHECK} {FINAL_TURN}",
    )
    original = ToolResultBlock(tool_use_id="a", content=raw)
    clipped = ToolResultBlock(
        tool_use_id="a", content="0123456789\n[Truncated: 90 of 100 characters omitted.]"
    )
    for run in (off, on):
        assert events_of(run, ToolFinished)[0].result == original
    (cut,) = events_of(on, ToolResultTruncated)
    assert (cut.original_chars, cut.kept_chars, cut.result) == (100, 10, clipped)
    assert events_of(off, ContextBuilt)[1].messages[-1].content == [original]
    assert events_of(on, ContextBuilt)[1].messages[-1].content == [clipped]


async def test_permission_rule_trace() -> None:
    """Only the matching call loses its execution node."""
    other = use("b").model_copy(update={"input": {"a": 1, "b": 4}})
    turns = [tool_turn(use(), other), answer("done")]
    await _trace(
        make_harness(turns),
        f"run_started {MODEL} {GATE} {EXECUTE} {GATE} {EXECUTE} {CHECK} {FINAL_TURN}",
    )
    rule = PermissionRule(tool="add", field="a", pattern="2*", decision="deny")
    on = await _trace(
        make_harness(turns, rules=[rule]),
        f"run_started {MODEL} {GATE} {GATE} {EXECUTE} {CHECK} {FINAL_TURN}",
    )
    assert [
        (e.tool_use_id, e.decision, e.source, e.rule_index)
        for e in events_of(on, PermissionDecided)
    ] == [("a", "deny", "rule", 0), ("b", "allow", "default", None)]
    assert [e.tool_use_id for e in events_of(on, NodeStarted) if e.node == "run_tool"] == ["b"]


async def test_block_hook_trace() -> None:
    """A blocking hook stops the call before either execution or later hooks."""
    truncation = TruncationConfig(enabled=True, max_result_chars=1)
    await _trace(make_harness(script(), truncation=truncation), NORMAL)
    on = await _trace(
        make_harness(
            script(),
            hooks=[
                BlockHook(field="a", pattern="?", message="restricted"),
                LogHook(when="before_tool"),
                LogHook(when="after_tool"),
            ],
            truncation=truncation,
        ),
        f"run_started {MODEL} {GATE} {HOOK} {CHECK} {FINAL_TURN}",
    )
    (hook,) = events_of(on, HookRan)
    assert (hook.hook_index, hook.hook_type, hook.when, hook.outcome, hook.message) == (
        0,
        "block",
        "before_tool",
        "blocked",
        "restricted",
    )
    assert all(e.node != "run_tool" for e in events_of(on, NodeStarted))
    assert on.messages[-2].content == [
        ToolResultBlock(tool_use_id="a", is_error=True, content="Blocked by hook: restricted")
    ]


async def test_redact_and_log_trace() -> None:
    """Logs keep their phase and list index around the raw and redacted results."""
    raw = "private owner@example.com"
    tool = FunctionTool(ADD_SPEC, lambda _: raw)
    await _trace(make_harness(script(), tools=[tool]), NORMAL)
    on = await _trace(
        make_harness(
            script(),
            tools=[tool],
            hooks=[
                LogHook(tool="other", when="before_tool"),
                LogHook(when="after_tool", message="raw"),
                RedactHook(terms=["private"], detect=["email"]),
                LogHook(when="before_tool", message="calling"),
                LogHook(when="after_tool", message="done"),
            ],
        ),
        f"run_started {MODEL} {GATE} {HOOK} {EXECUTE} {HOOK} {HOOK} {HOOK} {CHECK} {FINAL_TURN}",
    )
    hooks = events_of(on, HookRan)
    assert [(e.hook_index, e.when, e.outcome, e.message) for e in hooks] == [
        (3, "before_tool", "logged", "calling"),
        (1, "after_tool", "logged", "raw"),
        (2, "after_tool", "redacted", ""),
        (4, "after_tool", "logged", "done"),
    ]
    redacted = ToolResultBlock(tool_use_id="a", content="[redacted] [redacted]")
    assert hooks[2].replacements == 2 and hooks[2].result == redacted
    assert events_of(on, ToolFinished)[0].result.content == raw
    assert events_of(on, ContextBuilt)[1].messages[-1].content == [redacted]
