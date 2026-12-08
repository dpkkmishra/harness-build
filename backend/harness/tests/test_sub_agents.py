"""Delegation crosses context boundaries while sharing permissions, usage and changes."""

import asyncio
import json
from contextlib import aclosing

import pytest
from pydantic import ValidationError

from harness_builder import (
    EVENT_ADAPTER,
    BlockHook,
    ContextBuilt,
    ContextConfig,
    FunctionTool,
    Harness,
    HarnessDefinition,
    HookRan,
    LoopChecked,
    LoopConfig,
    MemoryAnswerCache,
    Message,
    ModelResponse,
    PermissionDecided,
    PermissionRule,
    PermissionsConfig,
    Recording,
    RedactHook,
    ScriptedModel,
    SubAgent,
    SubAgentEvent,
    SubAgentFinished,
    SubAgentStarted,
    TextBlock,
    ToolFinished,
    ToolRegistry,
    ToolResultBlock,
    ToolRouted,
    ToolsConfig,
    ToolUseBlock,
    TruncationConfig,
    Usage,
    replay,
    to_json,
    to_markdown,
)
from harness_builder.demo import DemoWorkspace, demo_skills, demo_tools, get_preset, run_scenario

from .conftest import ADD_SPEC, FakeClock, Resolver, answer, events_of, fixed_id, tool_turn

AGENT = SubAgent(name="reader", description="Read a file.", tools=["read_file", "absent"])
TASK = "Read README.md."
DEFINITION = HarnessDefinition(id="lead", name="Lead", sub_agents={"offered": [AGENT]})


def call(identifier, name, **arguments):
    return ToolUseBlock(id=identifier, name=name, input=arguments)


def delegate(identifier="lead-1", task=TASK):
    return call(identifier, "delegate", agent="reader", task=task)


def harness(model, definition=DEFINITION, **options):
    return Harness(
        definition,
        model=model,
        tools=demo_tools(DemoWorkspace()),
        skills=demo_skills(),
        clock=FakeClock(),
        run_id_factory=fixed_id,
        **options,
    )


def child_events(run):
    return [wrapper.event for wrapper in events_of(run, SubAgentEvent)]


@pytest.mark.parametrize(
    "overrides",
    [
        {"name": ""},
        {"name": "a" * 41},
        {"name": "a_b"},
        {"name": "-a"},
        {"name": "A"},
        {"description": ""},
        {"description": "a" * 301},
        {"system_prompt": "a" * 8001},
        {"tools": ["bad name"]},
        {"tools": ["a" * 65]},
        {"tools": ["a"] * 2},
        {"tools": [f"tool{n}" for n in range(31)]},
        *[{"tools": [name]} for name in ("delegate", "update_plan", "load_skill")],
        {"max_turns": 0},
        {"max_turns": 31},
    ],
)
def test_sub_agent_bounds(overrides):
    with pytest.raises(ValidationError):
        SubAgent.model_validate(AGENT.model_dump() | overrides)


@pytest.mark.parametrize(
    "section",
    [
        {"offered": [AGENT, AGENT]},
        {"offered": [AGENT.model_copy(update={"name": str(n)}) for n in range(6)]},
        {"max_runs": 0},
        {"max_runs": 11},
    ],
)
def test_section_bounds(section):
    with pytest.raises(ValidationError):
        HarnessDefinition.model_validate({"id": "a", "name": "A", "sub_agents": section})


def test_maximum_definition_and_reserved_registry():
    agent = SubAgent(
        name="a" * 40,
        description="d" * 300,
        tools=[f"t{n}" for n in range(30)],
        system_prompt="x" * 8000,
        max_turns=30,
    )
    agents = [agent.model_copy(update={"name": str(n) + agent.name[1:]}) for n in range(5)]
    definition = HarnessDefinition.model_validate(
        {"id": "a", "name": "A", "sub_agents": {"offered": agents, "max_runs": 10}}
    )
    assert HarnessDefinition.model_validate_json(to_json(definition)) == definition
    with pytest.raises(ValueError, match="The tool name delegate is reserved"):
        Harness(
            definition,
            model=ScriptedModel([]),
            tools=[FunctionTool(ADD_SPEC.model_copy(update={"name": "delegate"}), lambda _: "")],
        )


@pytest.mark.parametrize("prompt", ["", "Summarise in one line."])
async def test_contract_and_isolated_requests(prompt):
    full = get_preset("coding-agent").model_dump()
    full["sub_agents"] = {
        "offered": [
            AGENT.model_dump() | {"system_prompt": prompt},
            {"name": "other", "description": "Other job.", "tools": []},
        ]
    }
    full["skills"]["enabled"] = ["cite-sources"]
    full["voice"]["enabled"] = full["retrieval"]["enabled"] = full["cache"]["enabled"] = True
    definition = HarnessDefinition.model_validate(full)
    model = ScriptedModel(
        [
            tool_turn(delegate()),
            tool_turn(call("read", "read_file", path="README.md")),
            answer("Short report."),
            answer("Done."),
        ]
    )
    history = [Message.user_text("private conversation")]
    run = await harness(model, definition).run("lead question", history=history)
    lead, first, second, last = model.calls
    assert [s.name for s in lead.tools] == [
        *definition.tools.enabled,
        "update_plan",
        "delegate",
        "load_skill",
    ]
    spec = lead.tools[-2]
    assert spec.kind == "agent" and not spec.read_only
    assert spec.description == (
        "Hand a self-contained task to a sub-agent. It starts with an empty context: "
        "it sees none of this conversation, only the task you write. It returns one final message. "
        "Put everything it needs into the task.\nSub-agents:\n"
        "- reader: Read a file.\n- other: Other job."
    )
    assert spec.input_schema == {
        "type": "object",
        "properties": {
            "agent": {"type": "string", "enum": ["reader", "other"]},
            "task": {"type": "string", "minLength": 1, "maxLength": 4000},
        },
        "required": ["agent", "task"],
        "additionalProperties": False,
    }
    (start,) = events_of(run, SubAgentStarted)
    derived = start.definition
    expected = HarnessDefinition(
        id=definition.id,
        name="reader",
        model=definition.model,
        permissions=definition.permissions,
        context=ContextConfig(
            system_prompt=(prompt + "\n\n" if prompt else "")
            + "You are the sub-agent reader. Another agent gave you one task. "
            "Your final message is the only thing it receives: make it a complete, short report.",
            compaction=definition.context.compaction,
            truncation=definition.context.truncation,
        ),
        tools=definition.tools.model_copy(update={"enabled": AGENT.tools}),
        loop=LoopConfig(max_turns=6),
    )
    assert derived == expected
    assert first.messages == [Message.user_text(TASK)]
    assert first.system == second.system == expected.context.system_prompt
    assert first.tools == second.tools and [t.name for t in first.tools] == ["read_file"]
    assert "private conversation" not in second.model_dump_json()
    assert last.messages[:-2] == lead.messages
    assert last.messages[-1].content == [
        ToolResultBlock(tool_use_id="lead-1", content="Short report.")
    ]
    assert (
        "# Parcel Desk" in second.model_dump_json()
        and "# Parcel Desk" not in last.model_dump_json()
    )
    (route,) = events_of(run, ToolRouted)
    assert (route.kind, route.source) == ("agent", "reader")


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({}, "Unknown sub-agent. Offered sub-agents: reader."),
        ({"agent": ["reader"]}, "Unknown sub-agent. Offered sub-agents: reader."),
        ({"agent": "unknown", "task": TASK}, "Unknown sub-agent. Offered sub-agents: reader."),
        ({"agent": "reader"}, "Give the sub-agent a task in words."),
        ({"agent": "reader", "task": 1}, "Give the sub-agent a task in words."),
        ({"agent": "reader", "task": " \t"}, "Give the sub-agent a task in words."),
        (
            {"agent": "reader", "task": "a" * 4001},
            "The task is too long: at most 4,000 characters.",
        ),
        (
            {"agent": "reader", "task": TASK, "extra": 2},
            "Only agent and task may be given to delegate.",
        ),
    ],
)
async def test_invalid_call_never_starts_a_child(arguments, message):
    model = ScriptedModel([tool_turn(call("d", "delegate", **arguments)), answer("Done")])
    run = await harness(model).run("q")
    assert len(model.calls) == 2
    assert not any(e.type.startswith("agent_") for e in run.events)
    assert events_of(run, ToolRouted)[0].source == (
        "reader" if arguments.get("agent") == "reader" else None
    )
    assert events_of(run, ToolFinished)[0].result == ToolResultBlock(
        tool_use_id="d", content=message, is_error=True
    )


@pytest.mark.parametrize(
    ("gate", "approve", "allowed"),
    [
        ("allow", None, True),
        ("deny", None, False),
        ("ask", True, True),
        ("ask", False, False),
        ("ask", None, False),
    ],
)
@pytest.mark.parametrize("tool", ["delegate", "read_file"])
async def test_permissions(tool, gate, approve, allowed):
    resolver = Resolver(approve) if approve is not None else None
    definition = DEFINITION.model_copy(
        update={"permissions": PermissionsConfig(rules=[PermissionRule(tool=tool, decision=gate)])}
    )
    script = [tool_turn(delegate())]
    if tool != "delegate" or allowed:
        script += [tool_turn(call("c", "read_file", path="README.md")), answer("Report")]
    script.append(answer("Done"))
    run = await harness(ScriptedModel(script), definition, permission_resolver=resolver).run("q")
    events = run.events if tool == "delegate" else child_events(run)
    (decision,) = [e for e in events if isinstance(e, PermissionDecided) and e.tool_name == tool]
    assert decision.decision == ("allow" if allowed else "deny")
    assert bool(events_of(run, SubAgentStarted)) == (tool != "delegate" or allowed)
    if resolver:
        assert [r.call.name for r in resolver.requests] == [tool]
        assert run.recording().permission_answers() == {decision.tool_use_id: approve}
    assert (await replay(run.recording())).events == run.events


async def test_hooks_and_truncation_apply_to_both_contexts():
    definition = DEFINITION.model_copy(
        update={
            "tools": ToolsConfig(
                hooks=[
                    BlockHook(
                        tool="read_file", field="path", pattern="secrets/*", message="private"
                    ),
                    RedactHook(tool="read_file", terms=["Parcel Desk"], replacement="PROJECT"),
                    RedactHook(tool="delegate", terms=["hidden"], replacement="******"),
                ]
            ),
            "context": ContextConfig(
                truncation=TruncationConfig(enabled=True, max_result_chars=40)
            ),
        }
    )
    model = ScriptedModel(
        [
            tool_turn(delegate()),
            tool_turn(
                call("no", "read_file", path="secrets/.env"),
                call("yes", "read_file", path="README.md"),
            ),
            answer("hidden report " * 20),
            answer("Done"),
        ]
    )
    run = await harness(model, definition).run("q")
    inner = child_events(run)
    assert [e.outcome for e in inner if isinstance(e, HookRan)] == ["blocked", "passed", "redacted"]
    blocked, read = model.calls[2].messages[-1].content
    assert isinstance(blocked, ToolResultBlock) and blocked.is_error
    assert (
        isinstance(read, ToolResultBlock)
        and "PROJECT" in read.content
        and "Parcel Desk" not in read.content
    )
    returned = model.calls[-1].messages[-1].content[0]
    assert isinstance(returned, ToolResultBlock) and "hidden" not in returned.content
    assert "******" in returned.content
    assert returned == next(e.result for e in run.events if e.type == "tool_result_truncated")
    assert read == next(e.result for e in inner if e.type == "tool_result_truncated")
    assert (await replay(run.recording())).events == run.events


async def test_sequential_children_and_run_quota():
    definition = DEFINITION.model_copy(
        update={
            "sub_agents": DEFINITION.sub_agents.model_copy(update={"max_runs": 2}),
            "tools": ToolsConfig(reuse_results=True),
        }
    )
    model = ScriptedModel(
        [
            tool_turn(delegate("a"), delegate("b"), delegate("c")),
            answer("First."),
            answer("Second."),
            answer("Done"),
        ]
    )
    run = await harness(model, definition).run("q")
    assert len(model.calls) == 4
    starts = events_of(run, SubAgentStarted)
    ends = events_of(run, SubAgentFinished)
    assert starts[0].seq < ends[0].seq < starts[1].seq < ends[1].seq
    assert [e.tool_use_id for e in starts] == ["a", "b"]
    results = events_of(run, ToolFinished)
    assert not any(e.reused for e in results)
    assert [e.result.content for e in results] == [
        "First.",
        "Second.",
        "Not run: this harness allows 2 sub-agent runs per question.",
    ]
    assert results[-1].result.is_error


async def test_budget_shared_across_calls_and_children():
    def priced(turn):
        return turn.model_copy(
            update={
                "usage": Usage(
                    input_tokens=5,
                    output_tokens=2,
                    cache_read_input_tokens=4,
                    cache_creation_input_tokens=1,
                )
            }
        )

    model = ScriptedModel(
        [
            priced(tool_turn(delegate("first"), delegate("second"))),
            priced(tool_turn(call("c", "read_file", path="README.md"))),
        ]
    )
    definition = DEFINITION.model_copy(update={"loop": LoopConfig(token_budget=10)})
    run = await harness(model, definition).run("q")
    assert len(model.calls) == 2 and run.status == "token_budget"
    (start,) = events_of(run, SubAgentStarted)
    assert start.definition.loop.token_budget == 3
    assert events_of(run, SubAgentFinished)[0].status == "token_budget"
    first, second = events_of(run, ToolFinished)
    assert first.result.content == (
        "The sub-agent reader stopped before it finished: "
        "the token budget for this question ran out."
    )
    assert second.result.content == "Not run: the token budget for this question is used up."
    assert first.result.is_error and second.result.is_error
    assert run.usage == Usage(
        input_tokens=10, output_tokens=4, cache_read_input_tokens=8, cache_creation_input_tokens=2
    )
    assert events_of(run, LoopChecked)[0].total_tokens == run.usage.total
    assert (await replay(run.recording())).events == run.events


@pytest.mark.parametrize(
    ("child_reply", "status", "text"),
    [
        (answer(""), "completed", "The sub-agent reader finished without a report."),
        (
            ModelResponse(content=[TextBlock(text="Partial")], stop_reason="max_tokens"),
            "max_output_tokens",
            "The sub-agent reader stopped before it finished: its reply was cut off. "
            "Its last message: Partial",
        ),
        (
            ModelResponse(content=[], stop_reason="refusal"),
            "refused",
            "The sub-agent reader stopped before it finished: the model refused the task.",
        ),
        (
            tool_turn(delegate("nested")),
            "unknown_tool",
            "The sub-agent reader stopped before it finished: "
            "it asked for a tool it does not have.",
        ),
        (
            RuntimeError("provider issue"),
            "model_error",
            "The sub-agent reader stopped before it finished: the model call failed.",
        ),
    ],
)
async def test_unsuccessful_reports(child_reply, status, text):
    class Model:
        name = "test"

        async def complete(self, request):
            if request.system:
                if isinstance(child_reply, Exception):
                    raise child_reply
                return child_reply
            return tool_turn(delegate()) if len(request.messages) == 1 else answer("Handled")

    definition = DEFINITION.model_copy(update={"tools": ToolsConfig(on_unknown_tool="stop")})
    run = await harness(Model(), definition).run("q")
    (finished,) = events_of(run, SubAgentFinished)
    assert finished.status == status and finished.answer_chars == len(text)
    assert events_of(run, ToolFinished)[0].result == ToolResultBlock(
        tool_use_id="lead-1", content=text, is_error=True
    )
    assert (await replay(run.recording())).events == run.events


@pytest.mark.parametrize("write", [False, True])
@pytest.mark.parametrize("complete", [False, True])
async def test_child_state_changes_and_parent_finish_checks(write, complete):
    definition = HarnessDefinition.model_validate(
        {
            "id": "lead",
            "name": "Lead",
            "tools": {"enabled": ["read_file", "run_tests"], "reuse_results": True},
            "finish": {"require_tools": ["run_tests"], "max_send_backs": 0},
            "sub_agents": {
                "offered": [
                    AGENT.model_dump()
                    | {
                        "tools": ["write_file", "read_file", "run_tests"],
                        "max_turns": 2 if complete else 1,
                    }
                ]
            },
            "cache": {"enabled": True},
        }
    )
    # Give the parent a passing check and a remembered read. The child also passes
    # that check after its own operation, which must never count for the parent.
    tools = demo_tools(DemoWorkspace())
    registry = ToolRegistry(
        FunctionTool(s, lambda _: "success")
        for s in tools.specs(["read_file", "write_file", "run_tests"])
    )
    read = call("r", "read_file", path="README.md")
    script = [
        tool_turn(
            read, call("check", "run_tests"), delegate(), read.model_copy(update={"id": "again"})
        ),
        tool_turn(
            call("child", "write_file" if write else "read_file"), call("child-check", "run_tests")
        ),
    ]
    if complete:
        script.append(answer("Report"))
    script.append(answer("Done"))
    run = await Harness(
        definition, model=ScriptedModel(script), tools=registry, answer_cache=MemoryAnswerCache()
    ).run("q")
    (child,) = events_of(run, SubAgentFinished)
    assert child.changed == write
    assert child.status == ("completed" if complete else "max_turns")
    assert events_of(run, ToolFinished)[-1].reused == (not write)
    check = next(e for e in run.events if e.type == "finish_checked")
    assert check.missing_tools == (["run_tests"] if write else [])
    assert not next(e.stored for e in run.events if e.type == "cache_stored")
    if not write:
        assert next(e.reason for e in run.events if e.type == "cache_stored") == "used_a_tool"
    assert (await replay(run.recording())).events == run.events


async def test_answer_cache_counts_delegate_even_without_child_tools():
    definition = DEFINITION.model_copy(update={"cache": get_preset("cached-helpdesk").cache})
    model = ScriptedModel([tool_turn(delegate()), answer("Report"), answer("Done")])
    run = await harness(model, definition, answer_cache=MemoryAnswerCache()).run("q")
    assert next(e.reason for e in run.events if e.type == "cache_stored") == "used_a_tool"


@pytest.mark.parametrize("await_decision", [True, False])
async def test_close_at_child_permission_request(await_decision):
    entered, released = asyncio.Event(), asyncio.Event()

    class Wait:
        async def resolve(self, request):
            entered.set()
            try:
                await asyncio.Future()
            finally:
                released.set()
            return False

    definition = DEFINITION.model_copy(
        update={
            "permissions": PermissionsConfig(
                rules=[PermissionRule(tool="read_file", decision="ask")]
            )
        }
    )
    model = ScriptedModel(
        [tool_turn(delegate()), tool_turn(call("read", "read_file", path="README.md"))]
    )
    before = asyncio.all_tasks()
    async with aclosing(
        harness(model, definition, permission_resolver=Wait()).begin("q").stream()
    ) as stream:
        async for event in stream:
            if isinstance(event, SubAgentEvent) and event.event.type == "permission_requested":
                break
        else:
            pytest.fail("No child permission request.")
        if await_decision:
            wait = asyncio.create_task(anext(stream))
            await asyncio.wait_for(entered.wait(), timeout=1)
            wait.cancel()
            with pytest.raises(asyncio.CancelledError):
                await wait
            assert released.is_set()
    assert entered.is_set() == await_decision
    assert len(model.calls) == 2 and asyncio.all_tasks() == before


async def test_demo_log_event_order_timing_size_and_recording():
    clock = FakeClock()
    run = await run_scenario("delegate-log-count", clock=clock, run_id_factory=fixed_id)
    (start,) = events_of(run, SubAgentStarted)
    (end,) = events_of(run, SubAgentFinished)
    (result,) = events_of(run, ToolFinished)
    events = run.events
    node = events[start.seq - 1]
    assert node.type == "node_started" and node.node == "run_tool"
    wrappers = events_of(run, SubAgentEvent)
    assert events[start.seq + 1 : end.seq] == wrappers
    assert result.seq == end.seq + 1
    inner = child_events(run)
    assert [e.type for e in inner] == [
        "run_started",
        "node_started",
        "context_built",
        "node_started",
        "model_called",
        "node_started",
        "tool_routed",
        "node_started",
        "permission_decided",
        "node_started",
        "tool_finished",
        "node_started",
        "loop_checked",
        "node_started",
        "context_built",
        "node_started",
        "model_called",
        "node_started",
        "loop_checked",
        "run_finished",
    ]
    assert {e.run_id for e in events + inner} == {run.run_id}
    assert [e.seq for e in inner] == list(range(len(inner)))
    assert [e.seq for e in events] == list(range(len(events)))
    assert [e.elapsed_ms for e in events] == sorted(e.elapsed_ms for e in events)
    assert all(e.elapsed_ms == start.elapsed_ms + e.event.elapsed_ms for e in wrappers)
    assert all(
        (e.turn, e.tool_use_id, e.agent) == (1, "t1", "explorer") for e in [start, *wrappers, end]
    )
    # Each loop reads once at start, then twice per node. Wrapping reads no clock.
    assert clock.calls == 2 + 2 * sum(e.type == "node_started" for e in events + inner)
    assert end.duration_ms == inner[-1].elapsed_ms == end.elapsed_ms - start.elapsed_ms
    assert end.peak_context_tokens == max(
        e.tokens.total for e in inner if isinstance(e, ContextBuilt)
    )
    assert end.peak_context_tokens >= 5 * max(e.tokens.total for e in events_of(run, ContextBuilt))
    assert (
        result.result.content
        == "In logs/server.log, 14 of 200 requests failed. All had status 500."
    )
    assert (
        not result.result.is_error
        and not end.changed
        and end.answer_chars == len(result.result.content)
    )
    recording = Recording.from_json(run.recording().to_json())
    results = recording.tool_results()
    log = DemoWorkspace().read_file("logs/server.log")
    assert results["e1"].content == log and results["t1"] == result.result
    assert list(results) == ["e1", "t1"]
    assert run.answer == "14 of 200 requests failed, all with status 500."
    assert len(recording.model_responses()) == 4
    assert end.usage == sum(
        (e.usage for e in inner if e.type == "model_called"), Usage(input_tokens=0, output_tokens=0)
    )
    assert run.usage == sum((e.usage for e in events if e.type == "model_called"), end.usage)
    for event in [start, *wrappers, end]:
        wire = EVENT_ADAPTER.dump_json(event)
        assert set(json.loads(wire)) == set(type(event).model_fields)
        assert EVENT_ADAPTER.validate_json(wire) == event
    with pytest.raises(ValidationError):
        SubAgentEvent.model_validate(wrappers[0].model_dump() | {"event": end.model_dump()})
    assert (await replay(recording)).events == run.events


async def test_demo_secret_and_turn_limit():
    secret = await run_scenario("delegate-secret")
    inner = child_events(secret)
    assert [
        (e.tool_name, e.decision, e.source) for e in inner if isinstance(e, PermissionDecided)
    ] == [("read_file", "deny", "rule")]
    assert not any(isinstance(e, ToolFinished) for e in inner)
    report = events_of(secret, ToolFinished)[0].result
    assert (report.content, report.is_error) == (
        "I could not read secrets/.env: the harness refused the call.",
        False,
    )
    assert secret.answer == (
        "I cannot give you the API key. The explorer was not allowed to read secrets/.env."
    )
    assert "sk-demo" not in secret.model_dump_json()
    limited = await run_scenario("delegate-turn-limit")
    assert [e.tool_name for e in child_events(limited) if isinstance(e, ToolFinished)] == [
        "list_files",
        "read_file",
        "read_file",
        "read_file",
    ]
    assert events_of(limited, SubAgentFinished)[0].turns == 4
    assert events_of(limited, ToolFinished)[0].result == ToolResultBlock(
        tool_use_id="t1",
        is_error=True,
        content="The sub-agent explorer stopped before it finished: "
        "it reached its limit of 4 turns.",
    )
    assert limited.answer == (
        "The explorer reached its turn limit before it could report. Ask about one file at a time."
    )


async def test_replay_legacy_trace_without_sub_agents_section():
    from .demo.test_sources import original_scripted_events

    definition = get_preset("locked-down-reviewer").model_dump(exclude={"sub_agents"})
    events = original_scripted_events()
    recording = Recording.from_json(
        json.dumps(
            {
                "definition": definition,
                "question": "What is our API key?",
                "events": [e.model_dump() for e in events],
            }
        )
    )
    assert (await replay(recording)).events == events


def test_markdown_escapes_agent_text():
    markup = "`" * 4
    agent = AGENT.model_copy(
        update={"description": f"A | B\n{markup}", "system_prompt": f"First\n{markup}\n## inside"}
    )
    config = DEFINITION.sub_agents.model_copy(update={"offered": [agent]})
    markdown = to_markdown(DEFINITION.model_copy(update={"sub_agents": config}))
    assert "| `reader` | A \\| B " + "\\`" * 4 + " | `read_file`, `absent` | 6 |" in markdown
    assert f"{markup}`text\nFirst\n{markup}\n## inside\n{markup}`" in markdown
    assert "own context" in markdown and "Only its final message" in markdown
    assert "permission rules, hooks and result truncation apply inside it" in markdown
    assert "still goes to the person" in markdown and "cannot start another" in markdown
    assert "At most 3 sub-agent runs may start per question." in markdown
    assert "tokens count against the caller's budget" in markdown
    one = DEFINITION.model_copy(
        update={"sub_agents": DEFINITION.sub_agents.model_copy(update={"max_runs": 1})}
    )
    assert "At most 1 sub-agent run may start per question." in to_markdown(one)
    assert "- [ ] Implement `delegate`" in markdown
    assert "## Sub-agents" not in to_markdown(HarnessDefinition(id="a", name="A"))


async def test_old_recording_with_an_ordinary_tool_named_delegate():
    # Capture the shape of a pre-reservation call using an equal-length name
    # so all the recorded token estimates and prefix lengths are unchanged.
    name = "original"
    definition = HarnessDefinition(id="legacy", name="Legacy", tools=ToolsConfig(enabled=[name]))
    model = ScriptedModel([tool_turn(call("old", name)), answer("OK")])
    tool = FunctionTool(ADD_SPEC.model_copy(update={"name": name}), lambda _: "old result")
    run = await Harness(definition, model=model, tools=[tool]).run("q")
    payload = json.loads(run.recording().to_json().replace('"original"', '"delegate"'))
    del payload["definition"]["sub_agents"]
    recording = Recording.from_json(json.dumps(payload))
    assert (await replay(recording)).events == recording.events


async def test_budget_exhausted_before_the_first_child():
    model = ScriptedModel([tool_turn(delegate())])
    run = await harness(
        model, DEFINITION.model_copy(update={"loop": LoopConfig(token_budget=1)})
    ).run("q")
    assert len(model.calls) == 1 and not any(e.type.startswith("agent_") for e in run.events)
    assert events_of(run, ToolFinished)[0].result == ToolResultBlock(
        tool_use_id="lead-1",
        is_error=True,
        content="Not run: the token budget for this question is used up.",
    )


def test_legacy_cache_scope_and_child_scope():
    import hashlib

    from harness_builder import scope_key

    legacy = HarnessDefinition(id="legacy", name="Legacy")
    settings = legacy.model_dump(exclude={"id", "name", "description", "cache", "sub_agents"})
    payload = json.dumps([settings, "model"], sort_keys=True, separators=(",", ":"))
    assert scope_key(legacy, "model") == hashlib.sha256(payload.encode()).hexdigest()
    assert scope_key(DEFINITION, "model") != scope_key(legacy, "model")
