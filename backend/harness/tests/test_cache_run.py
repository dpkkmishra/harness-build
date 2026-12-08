"""The three caches exercised through the event stream and replay."""

import pytest

from harness_builder import (
    AnswerCacheConfig,
    CacheChecked,
    CacheStored,
    ContextBuilt,
    ContextRetrieved,
    FunctionTool,
    Harness,
    HarnessDefinition,
    HookRan,
    LogHook,
    MemoryAnswerCache,
    Message,
    ModelCalled,
    ModelConfig,
    ModelFailed,
    NodeStarted,
    PermissionDecided,
    PermissionsConfig,
    PrefixReport,
    Recording,
    RetrievalConfig,
    RunFinished,
    ScriptedModel,
    ToolError,
    ToolFinished,
    ToolsConfig,
    ToolSpec,
    Usage,
    VoiceConfig,
    estimate_message_tokens,
    estimate_tools_tokens,
    prefix_report,
    replay,
    to_markdown,
)
from harness_builder.demo import (
    DEMO_TOOL_SPECS,
    demo_retriever,
    get_preset,
    get_scenario,
    run_scenario,
)
from harness_builder.demo.recorded_vectors import RECORDED_VECTORS

from .conftest import ADD_SPEC, Resolver, answer, events_of, request, tool_turn, use

CACHE = AnswerCacheConfig(enabled=True)
MATH = HarnessDefinition(id="math", name="Math", cache=CACHE)


def math_run(*turns, answer_cache=None, **changes):
    return Harness(
        MATH.model_copy(update=changes),
        model=ScriptedModel(turns),
        answer_cache=MemoryAnswerCache() if answer_cache is None else answer_cache,
        tools=[FunctionTool(ADD_SPEC, lambda call: "tool result")],
        retriever=demo_retriever(),
        clock=lambda: 3,
    )


def test_demo_read_only_inventory():
    assert {spec.name for spec in DEMO_TOOL_SPECS if spec.read_only} == {
        "calculator",
        "list_files",
        "read_file",
        "search_docs",
        "list_notes",
        "current_time",
        "find_slots",
        "run_tests",
        "get_appointment",
        "mcp__crm__lookup_customer",
        "mcp__crm__recent_visits",
    }


@pytest.mark.parametrize("reuse", [True, False])
async def test_read_reuse_through_gate_and_hooks(reuse):
    calls = []
    read = ADD_SPEC.model_copy(update={"read_only": True})
    write = ToolSpec(name="write", description="Write", input_schema={})

    def run_tool(call):
        calls.append(call.id)
        if call.id in {"read-error", "write-error"}:
            raise ToolError("failed")
        return call.id

    def read_call(id_, value):
        return use(id_).model_copy(update={"input": value})

    same = {"b": 2, "a": 1}
    other = {"a": 2}
    uses = [
        read_call("initial", same),
        read_call("repeat", {"a": 1, "b": 2}),
        read_call("read-error", other),
        read_call("retry", other),
        read_call("other-again", other),
        use("write-error", "write"),
        read_call("after-error", same),
        use("write-ok", "write"),
        read_call("after-write", same),
    ]
    resolver = Resolver(True)
    config = ToolsConfig(
        enabled=["add", "write"],
        reuse_results=reuse,
        hooks=[LogHook(when="before_tool"), LogHook(when="after_tool")],
    )
    harness = Harness(
        MATH.model_copy(update={"tools": config, "permissions": PermissionsConfig(default="ask")}),
        model=ScriptedModel([tool_turn(*uses), answer("ok")]),
        tools=[FunctionTool(spec, run_tool) for spec in [read, write]],
        permission_resolver=resolver,
    )
    result = await harness.run("q")
    expected = {"repeat", "other-again", "after-error"} if reuse else set()
    assert calls == [u.id for u in uses if u.id not in expected]
    finished = events_of(result, ToolFinished)
    assert [e.tool_use_id for e in finished if e.reused] == [u.id for u in uses if u.id in expected]
    assert [e.result.tool_use_id for e in finished] == [u.id for u in uses]
    assert finished[1].result.content == ("initial" if reuse else "repeat")
    assert [req.call.id for req in resolver.requests] == [u.id for u in uses]
    for event in finished:
        hooks = [h for h in events_of(result, HookRan) if h.tool_use_id == event.tool_use_id]
        gate = next(
            g for g in events_of(result, PermissionDecided) if g.tool_use_id == event.tool_use_id
        )
        assert gate.seq < hooks[0].seq < event.seq < hooks[1].seq
    assert (await replay(Recording.from_json(result.recording().to_json()))).events == result.events


async def test_reuse_capacity_is_fifo_and_resets_each_run():
    read = ADD_SPEC.model_copy(update={"read_only": True})

    def item(i):
        return use(str(i)).model_copy(update={"input": {"value": i}})

    calls = [*(item(i) for i in range(100)), item(0), item(100), item(0), item(99)]
    model = ScriptedModel([tool_turn(*calls), answer("ok"), tool_turn(item(99)), answer("ok")])
    harness = Harness(
        MATH.model_copy(update={"tools": ToolsConfig(enabled=["add"], reuse_results=True)}),
        model=model,
        tools=[FunctionTool(read, lambda c: c.id)],
    )
    first = await harness.run("q")
    assert [e.reused for e in events_of(first, ToolFinished)] == [False] * 100 + [
        True,
        False,
        False,
        True,
    ]
    assert not events_of(await harness.run("new"), ToolFinished)[0].reused


def test_prefix_tools_system_and_partial_history():
    prior = request(Message.user_text("same"), Message.user_text("before")).model_copy(
        update={"tools": [ADD_SPEC], "system": "rule"}
    )
    tool_tokens = estimate_tools_tokens([ADD_SPEC])
    assert prefix_report(prior, prior.model_copy(update={"tools": []})).broken_by == "tools"
    assert prefix_report(prior, prior.model_copy(update={"tools": []})).reused_tokens == 0
    system = prefix_report(prior, prior.model_copy(update={"system": "other"}))
    assert (system.broken_by, system.reused_tokens) == ("system", tool_tokens)
    for suffix in [[], [Message.user_text("after")]]:
        history = prefix_report(
            prior, prior.model_copy(update={"messages": [prior.messages[0], *suffix]})
        )
        assert (history.broken_by, history.reused_tokens) == ("history", tool_tokens + 2)


async def test_prefix_in_loop_append_compaction_and_failure():
    run = await run_scenario("error-rate")
    contexts, calls = events_of(run, ContextBuilt), events_of(run, ModelCalled)
    assert calls[0].prefix == PrefixReport(total_tokens=contexts[0].tokens.total)
    assert all(
        e.usage.cache_read_input_tokens == e.usage.cache_creation_input_tokens == 0 for e in calls
    )
    assert (
        calls[1].prefix.reused_tokens == contexts[0].tokens.total
        and calls[1].prefix.broken_by is None
    )
    assert any(e.prefix.broken_by == "history" for e in calls)
    for i in range(1, len(calls)):
        prev, curr = contexts[i - 1], contexts[i]
        reused = curr.tokens.tools + curr.tokens.system
        for old, new in zip(prev.messages, curr.messages, strict=False):
            if old != new:
                break
            reused += estimate_message_tokens(new)
        assert (
            calls[i].prefix.total_tokens == curr.tokens.total
            and calls[i].prefix.reused_tokens == reused
        )
    failed = await math_run(tool_turn(use()), model=ModelConfig(cache_prompt=True)).run("q")
    assert (
        events_of(failed, ModelFailed)[0].prefix.reused_tokens
        == events_of(failed, ContextBuilt)[0].tokens.total
    )


@pytest.mark.parametrize(
    ("id_", "kind", "score", "reason"),
    [
        ("cache-same-question", "exact", None, None),
        ("cache-reworded", "semantic", 0.969, None),
        ("cache-lookalike", None, 0.931, "below_threshold"),
        ("cache-number-guard", None, 0.966, "different_numbers"),
    ],
)
async def test_demo_cache_stream(id_, kind, score, reason):
    scenario = get_scenario(id_)
    assert scenario.question in RECORDED_VECTORS
    assert [pair.question for pair in scenario.cached] == list(RECORDED_VECTORS)[:3]
    result = await run_scenario(id_)
    (check,) = events_of(result, CacheChecked)
    assert check.kind == kind and check.rejected == reason and check.hit is (kind is not None)
    assert check.similarity == (None if score is None else pytest.approx(score, abs=0.005))
    assert events_of(result, RunFinished)[0].cached == check.hit
    if check.hit:
        assert result.turns == 0 and result.usage == Usage(input_tokens=0, output_tokens=0)
        assert [n.node for n in events_of(result, NodeStarted)] == ["cache"]
        assert result.messages[-1].text() == result.answer
    else:
        assert events_of(result, CacheStored)[0].stored and events_of(result, ContextRetrieved)
        assert ("seven days" if id_ == "cache-lookalike" else "nine") in result.answer
    assert (await replay(Recording.from_json(result.recording().to_json()))).events == result.events


async def test_node_order_and_follow_up():
    harness = math_run(
        answer("Use [1]."),
        answer("Again [1]."),
        voice=VoiceConfig(enabled=True),
        retrieval=RetrievalConfig(enabled=True),
        model=ModelConfig(cache_prompt=True),
    )
    question = "How long is the annual refund window?"
    first = await harness.run(question)
    assert [n.node for n in events_of(first, NodeStarted)] == [
        "listen",
        "cache",
        "retrieve",
        "build_context",
        "call_model",
        "check_answer",
        "loop_control",
        "cache",
        "speak",
    ]
    assert events_of(first, CacheStored)[0].reason == "stored"
    hit = await harness.run(question)
    assert [n.node for n in events_of(hit, NodeStarted)] == ["listen", "cache", "speak"]
    assert hit.answer == first.answer and events_of(hit, RunFinished)[0].spoken == "Use."
    follow = await harness.run(question, history=hit.messages)
    assert events_of(follow, CacheChecked)[0].skipped == "follow_up"
    assert events_of(follow, CacheStored)[0].reason == "follow_up" and follow.answer == "Again [1]."
    assert isinstance(harness.model, ScriptedModel)
    assert len(harness.model.calls) == 2 and all(req.cache_prompt for req in harness.model.calls)
    assert events_of(follow, ModelCalled)[0].prefix.reused_tokens == 0


@pytest.mark.parametrize(
    ("question", "turns", "changes", "reason"),
    [
        ("q", [], {}, "not_completed"),
        (
            "annual refund",
            [answer("none")],
            {"retrieval": RetrievalConfig(enabled=True, on_ungrounded="flag")},
            "not_grounded",
        ),
        (
            "q",
            [tool_turn(use()), answer("ok")],
            {"tools": ToolsConfig(enabled=["add"])},
            "used_a_tool",
        ),
        (
            "q",
            [tool_turn(use()), answer("ok")],
            {
                "tools": ToolsConfig(enabled=["add"]),
                "cache": AnswerCacheConfig(enabled=True, store_tool_answers=True),
            },
            "stored",
        ),
        ("q" * 2001, [answer("ok")], {}, "too_long"),
        ("q", [answer("a" * 20001)], {}, "too_long"),
    ],
)
async def test_store_admission(question, turns, changes, reason):
    harness = math_run(*turns, **changes)
    result = await harness.run(question)
    (stored,) = events_of(result, CacheStored)
    assert stored.reason == reason and stored.stored is (reason == "stored")


async def test_external_cache_failure_does_not_fail_run():
    class Unavailable:
        async def lookup(self, *args, **kwargs):
            raise ValueError

        async def store(self, *args, **kwargs):
            raise ValueError

    result = await math_run(answer("ok"), answer_cache=Unavailable()).run("q")
    assert result.status == "completed" and result.answer == "ok"
    assert (
        not events_of(result, CacheChecked)[0].hit and not events_of(result, CacheStored)[0].stored
    )
    assert (await replay(result.recording())).events == result.events


def test_markdown_cache_settings():
    preset = get_preset("cached-helpdesk").model_copy(
        update={"tools": ToolsConfig(reuse_results=True), "model": ModelConfig(cache_prompt=True)}
    )
    md = to_markdown(preset)
    for part in [
        "## Answer cache",
        "exact match",
        "meaning",
        "0.94",
        "Numbers and negations",
        "900 seconds",
        "follow-ups",
        "20,000",
        "read-only results",
        "Prompt caching",
    ]:
        assert part in md
