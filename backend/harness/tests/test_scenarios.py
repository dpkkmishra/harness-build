"""Golden traces for the three reference conversations."""

from harness_builder import (
    ContextBuilt,
    ContextTokens,
    LoopChecked,
    Message,
    ModelCalled,
    ModelResponse,
    NodeStarted,
    PermissionDecided,
    RunFinished,
    RunResult,
    RunStarted,
    ToolFinished,
    ToolResultBlock,
    ToolRouted,
    Usage,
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

QUESTION_MESSAGE = Message.user_text(QUESTION)
ADD_RESPONSE = tool_turn(use())
ADD_MESSAGE = Message(role="assistant", content=[use()])
SUM = ToolResultBlock(tool_use_id="a", content="5")
DENIAL = ToolResultBlock(tool_use_id="a", content="Permission denied for tool: add", is_error=True)


def _assert_trace(
    run: RunResult, clock: FakeClock, expected: str, nodes: list[tuple[int, str]]
) -> None:
    assert_trace(run, clock, expected)
    assert clock.calls == 1 + 2 * len(nodes)
    started = events_of(run, NodeStarted)
    assert [(event.turn, event.node) for event in started] == nodes
    tool_ids = {1: "a", 2: "b"}
    for event in started:
        if event.node in {"route_tool", "permission_gate", "run_tool"}:
            assert event.tool_use_id == tool_ids[event.turn]
        else:
            assert event.tool_use_id is None
    first, last = run.events[0], run.events[-1]
    assert isinstance(first, RunStarted)
    assert (first.harness_id, first.harness_name, first.question, first.history_messages) == (
        "math",
        "Math",
        QUESTION,
        0,
    )
    assert isinstance(last, RunFinished)
    assert (last.status, last.turns, last.answer, last.usage, last.error) == (
        run.status,
        run.turns,
        run.answer,
        run.usage,
        None,
    )
    assert last.duration_ms == last.elapsed_ms
    for event in run.events[1:-1]:
        if not isinstance(event, NodeStarted):
            assert event.model_dump()["duration_ms"] == 10


def _assert_context_and_model(
    run: RunResult,
    result: ToolResultBlock,
    history_tokens: int,
    second_response: ModelResponse,
    output: int,
) -> None:
    messages = [QUESTION_MESSAGE, ADD_MESSAGE, Message(role="user", content=[result])]
    contexts = events_of(run, ContextBuilt)
    assert [(e.turn, e.system_prompt, e.messages, e.tools, e.tokens) for e in contexts] == [
        (
            1,
            "Be brief.",
            [QUESTION_MESSAGE],
            [ADD_SPEC],
            ContextTokens(system=3, tools=41, history=2),
        ),
        (
            2,
            "Be brief.",
            messages,
            [ADD_SPEC],
            ContextTokens(system=3, tools=41, history=history_tokens),
        ),
    ]
    assert [
        (e.turn, e.model, e.response, e.usage, e.usage_estimated)
        for e in events_of(run, ModelCalled)
    ] == [
        (1, "scripted", ADD_RESPONSE, Usage(input_tokens=46, output_tokens=16), True),
        (
            2,
            "scripted",
            second_response,
            Usage(input_tokens=44 + history_tokens, output_tokens=output),
            True,
        ),
    ]


def _assert_tools(
    run: RunResult, ids: list[str], decision: str, results: list[ToolResultBlock]
) -> None:
    assert [(e.turn, e.tool_use_id, e.tool_name, e.known) for e in events_of(run, ToolRouted)] == [
        (turn, identifier, "add", True) for turn, identifier in enumerate(ids, start=1)
    ]
    assert [
        (e.turn, e.tool_use_id, e.tool_name, e.decision, e.source)
        for e in events_of(run, PermissionDecided)
    ] == [
        (turn, identifier, "add", decision, "default")
        for turn, identifier in enumerate(ids, start=1)
    ]
    assert [
        (e.turn, e.tool_use_id, e.tool_name, e.result) for e in events_of(run, ToolFinished)
    ] == [(turn, result.tool_use_id, "add", result) for turn, result in enumerate(results, start=1)]


def _assert_outcome(run: RunResult, status: str, text: str, usage: Usage) -> None:
    assert (run.run_id, run.status, run.turns, run.answer, run.error, run.usage) == (
        "run-1",
        status,
        2,
        text,
        None,
        usage,
    )
    assert [
        (e.turn, e.decision, e.reason, e.total_tokens) for e in events_of(run, LoopChecked)
    ] == [
        (1, "continue", None, 62),
        (2, "stop", status, usage.total),
    ]


async def test_tool_success() -> None:
    """An allowed tool is executed and included in the next model request."""
    clock = FakeClock()
    run = await make_harness(script(), clock=clock).run(QUESTION)
    _assert_trace(
        run,
        clock,
        f"run_started {MODEL} {GATE} {EXECUTE} {CHECK} {MODEL} {CHECK} run_finished",
        [
            (1, "build_context"),
            (1, "call_model"),
            (1, "route_tool"),
            (1, "permission_gate"),
            (1, "run_tool"),
            (1, "loop_control"),
            (2, "build_context"),
            (2, "call_model"),
            (2, "loop_control"),
        ],
    )
    _assert_context_and_model(run, SUM, 36, answer("Five."), 2)
    _assert_tools(run, ["a"], "allow", [SUM])
    _assert_outcome(run, "completed", "Five.", Usage(input_tokens=126, output_tokens=18))
    assert run.messages == [
        QUESTION_MESSAGE,
        ADD_MESSAGE,
        Message(role="user", content=[SUM]),
        Message(role="assistant", content=[*answer("Five.").content]),
    ]


async def test_permission_denied() -> None:
    """A denied tool produces an error result and takes the script's error branch."""
    clock = FakeClock()
    run = await make_harness(script(), policy="deny", clock=clock).run(QUESTION)
    _assert_trace(
        run,
        clock,
        f"run_started {MODEL} {GATE} {CHECK} {MODEL} {CHECK} run_finished",
        [
            (1, "build_context"),
            (1, "call_model"),
            (1, "route_tool"),
            (1, "permission_gate"),
            (1, "loop_control"),
            (2, "build_context"),
            (2, "call_model"),
            (2, "loop_control"),
        ],
    )
    _assert_context_and_model(run, DENIAL, 43, answer("Denied."), 2)
    _assert_tools(run, ["a"], "deny", [])
    _assert_outcome(run, "completed", "Denied.", Usage(input_tokens=133, output_tokens=18))
    assert run.messages[-2] == Message(role="user", content=[DENIAL])


async def test_loop_limit() -> None:
    """The final allowed turn still delivers all tool results."""
    clock = FakeClock()
    full_turn = f"{MODEL} {GATE} {EXECUTE} {CHECK}"
    second = tool_turn(use("b"))
    run = await make_harness([ADD_RESPONSE, second], max_turns=2, clock=clock).run(QUESTION)
    _assert_trace(
        run,
        clock,
        f"run_started {full_turn} {full_turn} run_finished",
        [
            (turn, node)
            for turn in (1, 2)
            for node in (
                "build_context",
                "call_model",
                "route_tool",
                "permission_gate",
                "run_tool",
                "loop_control",
            )
        ],
    )
    _assert_context_and_model(run, SUM, 36, second, 16)
    final_result = ToolResultBlock(tool_use_id="b", content="5")
    _assert_tools(run, ["a", "b"], "allow", [SUM, final_result])
    _assert_outcome(run, "max_turns", "", Usage(input_tokens=126, output_tokens=32))
    assert run.messages[-1] == Message(role="user", content=[final_result])
