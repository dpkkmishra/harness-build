"""Recording projections, replay equivalence and continuation behavior."""

from typing import Literal

import pytest

from harness_builder import (
    BlockHook,
    CompactionConfig,
    ContextCompacted,
    Event,
    FunctionTool,
    HookRan,
    LogHook,
    Message,
    ModelCalled,
    ModelError,
    PermissionDecided,
    PermissionRequest,
    PermissionRule,
    Recording,
    RedactHook,
    ReplayModel,
    ReplayPermissionResolver,
    ScriptedModel,
    SubAgentEvent,
    TextBlock,
    ToolCall,
    ToolError,
    ToolResultBlock,
    ToolResultTruncated,
    TruncationConfig,
    Usage,
    replay,
    replay_tools,
)

from .conftest import (
    ADD_SPEC,
    QUESTION,
    FakeClock,
    Resolver,
    answer,
    events_of,
    failing_tool,
    fixed_id,
    make_harness,
    request,
    script,
    tool_turn,
    use,
)


def _normalized(events: list[Event]) -> list[Event]:
    def normalize(event: Event) -> Event:
        if isinstance(event, ModelCalled):
            return event.model_copy(update={"model": "replay"})
        if isinstance(event, SubAgentEvent):
            return event.model_copy(update={"event": normalize(event.event)})
        return event

    return [normalize(event) for event in events]


@pytest.mark.parametrize(
    ("policy", "resolve"),
    [("allow", None), ("deny", None), ("ask", True), ("ask", False), ("ask", None)],
)
async def test_replay_trace(policy: Literal["allow", "deny", "ask"], resolve: bool | None) -> None:
    """A serialized recording reproduces every event with fresh time and ID sources."""
    resolver = Resolver(resolve) if resolve is not None else None
    history = [Message.user_text("hello")]
    original = await make_harness(script(), policy=policy, resolver=resolver).run(
        QUESTION, history=history
    )
    recording = original.recording()
    restored = Recording.from_json(recording.to_json())
    assert restored == recording and restored.to_json() == recording.to_json()
    assert restored.history == history and restored.question == QUESTION
    assert restored.permission_answers() == ({"a": resolve} if resolve is not None else {})
    assert restored.tool_results() == (
        {"a": ToolResultBlock(tool_use_id="a", content="5")} if policy == "allow" or resolve else {}
    )
    assert restored.model_responses() == [tool_turn(use()), answer(original.answer)]
    replayed = await replay(restored, clock=FakeClock(), run_id_factory=fixed_id)
    assert replayed.events == _normalized(original.events)
    assert replayed.messages == original.messages


@pytest.mark.parametrize("error", [ToolError("known"), RuntimeError("private")])
async def test_replay_errors_and_reported_usage(error: Exception) -> None:
    """Recorded tool failures and provider usage round-trip through the harness."""
    reported = Usage(input_tokens=7, output_tokens=3)
    response = tool_turn(use()).model_copy(update={"usage": reported})
    original = await make_harness([response, answer("handled")], tools=[failing_tool(error)]).run(
        QUESTION
    )
    recording = original.recording()
    assert [r.usage for r in recording.model_responses()] == [reported, None]
    assert (
        await replay(recording, clock=FakeClock(), run_id_factory=fixed_id)
    ).events == _normalized(original.events)


async def test_replay_rejects_model_failure() -> None:
    """A failed model call has no recorded response to play back."""
    run = await make_harness().run(QUESTION)
    with pytest.raises(ValueError, match="ModelFailed"):
        await replay(run.recording())


async def test_replay_model_continuation_and_exhaustion() -> None:
    """Only calls beyond the recorded prefix reach the continuation."""
    call = request(Message.user_text("new"))
    then = ScriptedModel([answer("new")])
    model = ReplayModel([answer("old")], then=then)
    assert await model.complete(call) == answer("old") and then.calls == []
    assert await model.complete(call) == answer("new") and then.calls == [call]
    with pytest.raises(ModelError, match=r"^The recording has no more model responses\.$"):
        await ReplayModel([]).complete(call)


async def test_missing_tool_result_and_missing_permission_answer() -> None:
    """An unseen tool-use ID produces the prescribed error or denial."""
    original = await make_harness(script()).run(QUESTION)
    tool = replay_tools(original.recording(), [ADD_SPEC]).get("add")
    call = ToolCall(id="unseen", name="add", input={}, turn=4)
    assert tool is not None
    with pytest.raises(ToolError, match=r"^No recorded result for this tool call\.$"):
        await tool.run(call)
    resolver = ReplayPermissionResolver({"a": True})
    assert not await resolver.resolve(PermissionRequest(call=call, spec=ADD_SPEC))


async def test_replay_reused_id_preserves_each_outcome() -> None:
    """Repeated IDs can have distinct user decisions and tool results."""

    class Ask:
        """Allow positive inputs."""

        async def resolve(self, request: PermissionRequest) -> bool:
            """Deny the zero input in the middle call."""
            return request.call.input["a"] != 0

    uses = [use().model_copy(update={"input": {"a": a, "b": 1}}) for a in (2, 0, 4)]
    run = await make_harness([tool_turn(*uses), answer("ok")], policy="ask", resolver=Ask()).run(
        QUESTION
    )
    recording = run.recording()
    assert recording.permission_answers() == {"a": True}
    assert recording.tool_results() == {"a": ToolResultBlock(tool_use_id="a", content="5")}
    replayed = await replay(recording, clock=FakeClock(), run_id_factory=fixed_id)
    assert replayed.events == _normalized(run.events)
    assert replayed.messages == run.messages


async def test_replay_all_slots_with_initial_history() -> None:
    """Replay starts from the original prefix and uses raw results for executed calls only."""
    # The old question is long, and not carried forward, so that removing it on
    # the first turn really shrinks the context; compaction is skipped otherwise.
    history = [
        Message.user_text("old question " * 30),
        Message(role="assistant", content=[TextBlock(text="old answer")]),
    ]
    blocked = use("blocked").model_copy(update={"input": {"a": 0}})
    run = await make_harness(
        [tool_turn(blocked, use()), answer("done")],
        tools=[FunctionTool(ADD_SPEC, lambda _: "private data for visitor@example.org")],
        compaction=CompactionConfig(
            enabled=True, trigger_tokens=1, keep_last_messages=2, keep_question=False
        ),
        truncation=TruncationConfig(enabled=True, max_result_chars=6),
        rules=[PermissionRule(tool="add", decision="allow")],
        policy="deny",
        hooks=[
            BlockHook(field="a", pattern="0"),
            LogHook(when="before_tool"),
            RedactHook(terms=["private"], detect=["email"]),
        ],
    ).run(QUESTION, history=history)
    assert run.messages[: len(history)] != history
    assert run.history == history
    assert [e.turn for e in events_of(run, ContextCompacted)] == [1, 2]
    assert [e.outcome for e in events_of(run, HookRan)] == [
        "blocked",
        "passed",
        "logged",
        "redacted",
    ]
    assert len(events_of(run, ToolResultTruncated)) == 1
    assert all(e.source == "rule" for e in events_of(run, PermissionDecided))
    recording = Recording.from_json(run.recording().to_json())
    assert recording.history == history
    assert recording.tool_results() == {
        "a": ToolResultBlock(tool_use_id="a", content="private data for visitor@example.org")
    }
    replayed = await replay(recording, clock=FakeClock(), run_id_factory=fixed_id)
    assert replayed.events == _normalized(run.events)
    assert replayed.messages == run.messages
