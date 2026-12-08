"""Node boundaries, stop precedence and failures of external components."""

import asyncio
from typing import Literal

import pytest

from harness_builder import (
    MAX_REDACTED_CHARS,
    BlockHook,
    CompactionConfig,
    ContextBuilt,
    ContextCompacted,
    FunctionTool,
    HookRan,
    LogHook,
    LoopChecked,
    Message,
    ModelCalled,
    ModelFailed,
    ModelRequest,
    ModelResponse,
    NodeStarted,
    PermissionDecided,
    PermissionRequest,
    PermissionRequested,
    PermissionRule,
    ProviderBlock,
    RedactHook,
    RunFinished,
    ScriptedModel,
    TextBlock,
    ToolCall,
    ToolError,
    ToolFinished,
    ToolResultBlock,
    ToolResultTruncated,
    ToolRouted,
    TruncationConfig,
    Usage,
)

from .conftest import (
    ADD_SPEC,
    QUESTION,
    FakeClock,
    Resolver,
    answer,
    events_of,
    failing_tool,
    make_harness,
    script,
    tool_turn,
    use,
)


class BrokenModel:
    """Raise the supplied exception on every call."""

    name = "broken"

    def __init__(self, error: BaseException) -> None:
        self.error = error

    async def complete(self, request: ModelRequest) -> ModelResponse:
        """Fail the attempted call."""
        raise self.error


@pytest.mark.parametrize("question", ["", " \t\n"])
async def test_blank_question_before_any_event_or_clock_read(question: str) -> None:
    """Reject empty input before starting the run."""
    clock = FakeClock()
    stream = make_harness(clock=clock).stream(question)
    with pytest.raises(ValueError, match="question"):
        await anext(stream)
    assert clock.calls == 0


async def test_stream_exposes_node_before_model_is_called() -> None:
    """A consumer can observe the call boundary before allowing it to proceed."""
    model = ScriptedModel([answer("ok")])
    clock = FakeClock()
    stream = make_harness(model=model, clock=clock).stream("hey")
    assert [(await anext(stream)).type for _ in range(4)] == [
        "run_started",
        "node_started",
        "context_built",
        "node_started",
    ]
    assert model.calls == [] and clock.calls == 4
    assert (await anext(stream)).type == "model_called"
    assert len(model.calls) == 1 and clock.calls == 5
    assert [event.type async for event in stream] == [
        "node_started",
        "loop_checked",
        "run_finished",
    ]
    assert clock.calls == 7


@pytest.mark.parametrize(("enabled", "registered"), [(False, True), (True, False)])
async def test_unknown_tool_error_result(enabled: bool, registered: bool) -> None:
    """A tool must be both registered and enabled to reach the permission gate."""
    run = await make_harness(
        script(), enabled=["add"] if enabled else [], tools=None if registered else []
    ).run(QUESTION)
    assert run.status == "completed" and run.answer == "Denied."
    assert run.messages[-2] == Message(
        role="user",
        content=[ToolResultBlock(tool_use_id="a", content="Unknown tool: add", is_error=True)],
    )
    assert [(e.tool_name, e.known) for e in run.events if isinstance(e, ToolRouted)] == [
        ("add", False)
    ]
    assert not any(isinstance(e, (PermissionDecided, ToolFinished)) for e in run.events)


async def test_unknown_stop_keeps_prior_and_fills_remaining_results() -> None:
    """Stopping midway still pairs every requested call with a result."""
    run = await make_harness(
        [tool_turn(use("1"), use("2", "missing"), use("3"))], unknown="stop", budget=1, max_turns=1
    ).run(QUESTION)
    assert run.status == "unknown_tool"
    assert len(run.messages) == 3
    assert run.messages[-1] == Message(
        role="user",
        content=[
            ToolResultBlock(tool_use_id="1", content="5"),
            ToolResultBlock(tool_use_id="2", content="Not run: the run stopped.", is_error=True),
            ToolResultBlock(tool_use_id="3", content="Not run: the run stopped.", is_error=True),
        ],
    )
    assert [(e.tool_use_id, e.known) for e in run.events if isinstance(e, ToolRouted)] == [
        ("1", True),
        ("2", False),
    ]
    assert [e.tool_use_id for e in run.events if isinstance(e, PermissionDecided)] == ["1"]


async def test_two_calls_append_one_user_message_in_order() -> None:
    """The following request sees one ordered batch of tool results."""
    model = ScriptedModel([tool_turn(use("z"), use("a")), answer("done")])
    run = await make_harness(model=model).run(QUESTION)
    results = Message(
        role="user", content=[ToolResultBlock(tool_use_id=i, content="5") for i in ("z", "a")]
    )
    assert len(run.messages) == 4 and run.messages[-2] == results
    assert model.calls[1].messages == run.messages[:3]
    assert [e.tool_use_id for e in run.events if isinstance(e, ToolFinished)] == ["z", "a"]


@pytest.mark.parametrize(
    ("error", "content"),
    [
        (ToolError("bad input"), "bad input"),
        (RuntimeError("private details"), "Tool failed: RuntimeError"),
    ],
)
async def test_tool_errors(error: Exception, content: str) -> None:
    """Expected errors expose their message and unexpected errors expose their class."""
    run = await make_harness(script(), tools=[failing_tool(error)]).run(QUESTION)
    result = ToolResultBlock(tool_use_id="a", content=content, is_error=True)
    assert [e.result for e in run.events if isinstance(e, ToolFinished)] == [result]
    assert run.messages[-2] == Message(role="user", content=[result])
    assert run.answer == "Denied."


@pytest.mark.parametrize(
    ("outcome", "decision", "source"),
    [
        (True, "allow", "user"),
        (False, "deny", "user"),
        (RuntimeError(), "deny", "user"),
        (None, "deny", "no_resolver"),
    ],
)
async def test_ask_gate(outcome: bool | Exception | None, decision: str, source: str) -> None:
    """Pin the request, decision source, timestamps and result for each resolver outcome."""
    resolver = Resolver(outcome) if outcome is not None else None
    clock = FakeClock()
    run = await make_harness(script(), policy="ask", resolver=resolver, clock=clock).run(QUESTION)
    (decided,) = [e for e in run.events if isinstance(e, PermissionDecided)]
    assert (
        decided.turn,
        decided.tool_use_id,
        decided.tool_name,
        decided.decision,
        decided.source,
        decided.duration_ms,
    ) == (1, "a", "add", decision, source, 10)
    requests = [e for e in run.events if isinstance(e, PermissionRequested)]
    if resolver is not None:
        assert resolver.requests == [
            PermissionRequest(
                call=ToolCall(id="a", name="add", input={"a": 2, "b": 3}, turn=1), spec=ADD_SPEC
            )
        ]
        (request,) = requests
        assert (request.turn, request.tool_use_id, request.tool_name, request.input) == (
            1,
            "a",
            "add",
            {"a": 2, "b": 3},
        )
        assert request.seq + 1 == decided.seq and request.elapsed_ms + 10 == decided.elapsed_ms
        started = run.events[request.seq - 1]
        assert isinstance(started, NodeStarted) and started.node == "permission_gate"
        assert started.elapsed_ms == request.elapsed_ms
    else:
        assert requests == []
    assert clock.calls == 1 + 2 * sum(isinstance(e, NodeStarted) for e in run.events)
    assert run.answer == ("Five." if decision == "allow" else "Denied.")


async def test_token_budget_at_threshold_precedes_turn_limit() -> None:
    """Hitting both limits selects the token budget after processing tools."""
    run = await make_harness(script(), budget=62, max_turns=1).run(QUESTION)
    assert run.status == "token_budget" and run.turns == 1
    (check,) = [e for e in run.events if isinstance(e, LoopChecked)]
    assert (check.decision, check.reason, check.total_tokens) == ("stop", "token_budget", 62)
    assert run.messages[-1].role == "user"


@pytest.mark.parametrize(
    ("reason", "status"),
    [("end_turn", "completed"), ("refusal", "refused"), ("max_tokens", "max_output_tokens")],
)
async def test_terminal_response_precedes_limits(
    reason: Literal["end_turn", "refusal", "max_tokens"], status: str
) -> None:
    """The final response reason takes priority over both run limits."""
    response = ModelResponse(content=[TextBlock(text="part")], stop_reason=reason)
    run = await make_harness([response], budget=1, max_turns=1).run(QUESTION)
    assert (run.status, run.turns, run.answer) == (status, 1, "part")


async def test_history_opaque_blocks_and_reported_usage() -> None:
    """Carry prior history and opaque data through a mix of measured and estimated calls."""
    provider = ProviderBlock(
        provider="test", data={"thinking": {"signature": "keep this", "nested": [1, None]}}
    )
    prior = [
        Message.user_text("previous"),
        Message(role="assistant", content=[TextBlock(text="previous answer"), provider]),
    ]
    reported = Usage(
        input_tokens=100, output_tokens=7, cache_read_input_tokens=30, cache_creation_input_tokens=2
    )
    response = ModelResponse(content=[provider, use()], stop_reason="tool_use", usage=reported)
    model = ScriptedModel([response, answer("done")])
    run = await make_harness(model=model).run("  question  ", history=prior)
    assert len(prior) == 2
    assert run.messages[:3] == [*prior, Message.user_text("  question  ")]
    assert (
        model.calls[0].messages == run.messages[:3] and model.calls[1].messages == run.messages[:5]
    )
    assert model.calls[1].messages[3].content == [provider, use()]
    assert model.calls[0].max_output_tokens == 1024
    assert run.recording().history == prior
    contexts = [e for e in run.events if isinstance(e, ContextBuilt)]
    first, second = [e for e in run.events if isinstance(e, ModelCalled)]
    assert first.usage == reported and not first.usage_estimated
    assert second.usage_estimated and second.usage == Usage(
        input_tokens=contexts[1].tokens.total, output_tokens=1
    )
    assert run.usage == reported + second.usage


async def test_exhausted_script_counts_attempt_and_skips_loop_check() -> None:
    """An exhausted script ends immediately with the last assistant text."""
    first = ModelResponse(content=[TextBlock(text="working"), use()], stop_reason="tool_use")
    run = await make_harness([first]).run(QUESTION)
    assert (run.status, run.turns, run.answer, run.error) == (
        "model_error",
        2,
        "working",
        "The script has no more turns.",
    )
    failure, last = run.events[-2:]
    assert isinstance(failure, ModelFailed) and isinstance(last, RunFinished)
    assert (failure.model, failure.turn, failure.error, failure.duration_ms) == (
        "scripted",
        2,
        run.error,
        10,
    )
    assert last.elapsed_ms == failure.elapsed_ms and last.error == failure.error
    assert run.usage == next(e.usage for e in run.events if isinstance(e, ModelCalled))


@pytest.mark.parametrize(
    ("error", "text"), [(LookupError(), "LookupError"), (ValueError("unavailable"), "unavailable")]
)
async def test_unexpected_model_error_and_history_answer(error: Exception, text: str) -> None:
    """Adapter exceptions retain the attempted turn count and prior assistant answer."""
    history = [Message(role="assistant", content=[TextBlock(text="older answer")])]
    run = await make_harness(model=BrokenModel(error)).run(QUESTION, history=history)
    assert (run.status, run.error, run.answer, run.turns, run.usage.total) == (
        "model_error",
        text,
        "older answer",
        1,
        0,
    )
    assert [e.type for e in run.events] == [
        "run_started",
        "node_started",
        "context_built",
        "node_started",
        "model_failed",
        "run_finished",
    ]
    assert run.messages == [*history, Message.user_text(QUESTION)]


@pytest.mark.parametrize("component", ["model", "resolver", "tool"])
async def test_cancellation_propagates_without_finish(component: str) -> None:
    """Cancellation escapes each awaited component with its original identity."""
    cancel = asyncio.CancelledError("cancel")
    harness = make_harness(
        script(),
        model=BrokenModel(cancel) if component == "model" else None,
        policy="ask",
        resolver=Resolver(cancel if component == "resolver" else True),
        tools=[failing_tool(cancel)],
    )
    events = []
    with pytest.raises(asyncio.CancelledError) as caught:
        async for event in harness.stream(QUESTION):
            events.append(event)
    assert caught.value is cancel
    assert events[-1].type == (
        "permission_requested" if component == "resolver" else "node_started"
    )
    assert not any(isinstance(e, RunFinished) for e in events)


async def test_fractional_clock_rounds_elapsed_and_duration_independently() -> None:
    """Round a node's duration from its own clock interval."""
    run = await make_harness([answer("ok")], clock=FakeClock(step=0.0006)).run(QUESTION)
    assert [e.elapsed_ms for e in run.events] == [0, 1, 1, 2, 2, 3, 4, 4]
    context = run.events[2]
    assert isinstance(context, ContextBuilt) and context.duration_ms == 1


@pytest.mark.parametrize(
    ("choice", "decision", "source"),
    [
        (True, "allow", "user"),
        (False, "deny", "user"),
        (None, "deny", "no_resolver"),
    ],
)
async def test_ask_rule(choice: bool | None, decision: str, source: str) -> None:
    """Resolver decisions retain the index of the matching ask rule."""
    resolver = None if choice is None else Resolver(choice)
    run = await make_harness(
        script(),
        rules=[
            PermissionRule(tool="other", decision="deny"),
            PermissionRule(field="a", pattern="2", decision="ask"),
        ],
        resolver=resolver,
    ).run(QUESTION)
    (event,) = events_of(run, PermissionDecided)
    assert (event.decision, event.source, event.rule_index) == (decision, source, 1)
    assert len(events_of(run, PermissionRequested)) == int(resolver is not None)
    assert bool(events_of(run, ToolFinished)) is (choice is True)


async def test_unknown_and_denied_calls_bypass_slots() -> None:
    """Synthetic routing and permission errors bypass hooks and truncation."""
    run = await make_harness(
        [tool_turn(use("x", "other"), use()), answer("done")],
        policy="deny",
        hooks=[LogHook(when="before_tool"), BlockHook(pattern="*"), RedactHook(terms=["tool"])],
        truncation=TruncationConfig(enabled=True, max_result_chars=1),
    ).run(QUESTION)
    assert events_of(run, HookRan) == [] and events_of(run, ToolResultTruncated) == []
    assert run.messages[-2].content == [
        ToolResultBlock(tool_use_id="x", content="Unknown tool: other", is_error=True),
        ToolResultBlock(tool_use_id="a", content="Permission denied for tool: add", is_error=True),
    ]


async def test_error_result_redacted_then_truncated() -> None:
    """Each transformation operates on the preceding result and preserves its error flag."""
    run = await make_harness(
        script(),
        tools=[failing_tool(ToolError("private info!"))],
        hooks=[
            BlockHook(field="missing", pattern="*"),
            RedactHook(terms=["private"], replacement="MASK"),
            RedactHook(terms=["MASK"], replacement="X"),
            RedactHook(terms=["missing"]),
        ],
        truncation=TruncationConfig(enabled=True, max_result_chars=2),
    ).run(QUESTION)
    passed, first, second, unchanged = events_of(run, HookRan)
    assert passed.outcome == "passed" and passed.message == ""
    assert (unchanged.outcome, unchanged.replacements, unchanged.result) == ("unchanged", 0, None)
    assert events_of(run, ToolFinished)[0].result.content == "private info!"
    assert first.result == ToolResultBlock(tool_use_id="a", content="MASK info!", is_error=True)
    assert second.result == ToolResultBlock(tool_use_id="a", content="X info!", is_error=True)
    (cut,) = events_of(run, ToolResultTruncated)
    assert (cut.original_chars, cut.kept_chars) == (7, 2)
    assert cut.result == ToolResultBlock(
        tool_use_id="a", content="X \n[Truncated: 5 of 7 characters omitted.]", is_error=True
    )
    assert run.messages[-2].content == [cut.result]


async def test_enabled_slots_with_no_work_take_no_clock_readings() -> None:
    """An unavailable cut and a result exactly at its limit leave the whole trace intact."""
    ordinary = await make_harness(script()).run(QUESTION)
    clock = FakeClock()
    run = await make_harness(
        script(),
        clock=clock,
        compaction=CompactionConfig(enabled=True, trigger_tokens=1, keep_last_messages=4),
        truncation=TruncationConfig(enabled=True, max_result_chars=1),
        hooks=[BlockHook(tool="other", pattern="*"), RedactHook(tool="other", terms=["5"])],
    ).run(QUESTION)
    assert run.events == ordinary.events and run.messages == ordinary.messages
    assert clock.calls == len(ordinary.events) - 1


async def test_compaction_is_skipped_when_it_would_not_shrink_the_context() -> None:
    """Swapping the question for the question plus a note adds tokens, so nothing happens."""
    run = await make_harness(
        [tool_turn(use()), answer("Five.")],
        compaction=CompactionConfig(enabled=True, trigger_tokens=1, keep_last_messages=2),
    ).run(QUESTION)
    assert events_of(run, ContextCompacted) == []
    assert "compaction" not in [event.node for event in events_of(run, NodeStarted)]
    assert run.messages[0] == Message.user_text(QUESTION)
    assert run.answer == "Five."


async def test_an_oversized_redaction_becomes_an_error_result() -> None:
    """The oversized text is never built; the hook fails and later hooks see the error."""
    growing = RedactHook(terms=[chr(97 + index) for index in range(26)], replacement="z" * 50)
    run = await make_harness(
        [tool_turn(use()), answer("Done.")],
        tools=[FunctionTool(ADD_SPEC, lambda _: "abcdefghij" * 2000)],
        hooks=[growing, LogHook(when="after_tool", message="after"), growing],
    ).run(QUESTION)
    failed, logged, again = events_of(run, HookRan)
    assert (failed.outcome, failed.message, failed.replacements) == (
        "failed",
        "The redacted result would be too large.",
        0,
    )
    assert failed.result == ToolResultBlock(
        tool_use_id="a", content="The redacted result would be too large.", is_error=True
    )
    assert logged.outcome == "logged"
    # The second pass works on the short error text, which it can redact safely.
    assert again.outcome == "redacted"
    assert again.result is not None
    assert again.result.is_error
    assert events_of(run, ToolFinished)[0].result.content == "abcdefghij" * 2000
    assert run.status == "completed"
    # Nothing that reaches the conversation is ever larger than the limit.
    assert all(
        len(block.content) <= MAX_REDACTED_CHARS
        for message in run.messages
        for block in message.content
        if isinstance(block, ToolResultBlock)
    )
