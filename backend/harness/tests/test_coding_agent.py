"""Run-wide instructions, editable plans and finish requirements at the model boundary."""

import pytest
from pydantic import ValidationError

from harness_builder import (
    AnswerChecked,
    ContextBuilt,
    ContextCompacted,
    ContextConfig,
    FinishChecked,
    FunctionTool,
    Harness,
    HarnessDefinition,
    InstructionsLoaded,
    ModelCalled,
    NodeStarted,
    PlanUpdated,
    Recording,
    RunFinished,
    ScriptedModel,
    Skill,
    TextBlock,
    ToolError,
    ToolFinished,
    ToolResultBlock,
    ToolResultTruncated,
    ToolSpec,
    ToolUseBlock,
    replay,
)
from harness_builder.demo import demo_retriever

from .conftest import answer, events_of, tool_turn


def definition(**settings):
    return HarnessDefinition.model_validate({"id": "test", "name": "Test", **settings})


def call(name, identifier="a", **args):
    return ToolUseBlock(name=name, id=identifier, input=args)


def tool(name, fn, *, read_only=False):
    return FunctionTool(
        ToolSpec(name=name, description=name, input_schema={}, read_only=read_only), fn
    )


class Files:
    def __init__(self, **files):
        self.files = files
        self.reads = []

    def read(self, path):
        self.reads.append(path)
        if path == "broken":
            raise RuntimeError("source failed")
        return self.files.get(path)


@pytest.mark.parametrize("paths", [["a"], ["a", "b"]])
async def test_instruction_order_prompt_and_stable_prefix(paths):
    source = Files(a="First.\n", b="Second.")
    model = ScriptedModel([tool_turn(call("missing")), answer("done")])
    skill = Skill(name="review", description="Review a patch.", instructions="Check the tests.")
    config = definition(
        context={"system_prompt": "Base.", "instruction_files": paths},
        skills={"enabled": ["review"]},
    )
    run = await Harness(config, instructions=source, skills=[skill], model=model).run("question")
    expected = "Base.\n\nProject instructions from a:\nFirst.\n"
    if paths == ["a", "b"]:
        expected += "\n\nProject instructions from b:\nSecond."
    expected += (
        "\n\nSkills\nRead a skill with the load_skill tool before doing the work it "
        "describes.\n- review: Review a patch."
    )
    assert source.reads == paths
    assert [c.system for c in model.calls] == [expected, expected]
    assert events_of(run, ModelCalled)[1].prefix.broken_by is None
    assert isinstance(run.events[1], InstructionsLoaded)
    assert [(f.path, f.characters, f.found, f.truncated) for f in run.events[1].files] == [
        (path, len(source.files[path]), True, False) for path in paths
    ]


@pytest.mark.parametrize("size", [8000, 8001])
async def test_instruction_limit_missing_and_recording(size):
    source = Files(long="é" * 8000 + "z" * (size - 8000), blank="")
    config = definition(context={"instruction_files": ["broken", "missing", "long", "blank"]})
    run = await Harness(config, model=ScriptedModel([answer("ok")]), instructions=source).run("q")
    (loaded,) = events_of(run, InstructionsLoaded)
    assert [(f.found, f.truncated, f.characters) for f in loaded.files] == [
        (False, False, 0),
        (False, False, 0),
        (True, size > 8000, size),
        (True, False, 0),
    ]
    expected = "Project instructions from long:\n" + "é" * 8000
    if size > 8000:
        expected += "\n[Truncated: 1 characters omitted.]"
    assert (
        events_of(run, ContextBuilt)[0].system_prompt
        == expected + "\n\nProject instructions from blank:\n"
    )
    recording = Recording.from_json(run.recording().to_json())
    assert recording.instructions[2].text == "é" * 8000
    assert (await replay(recording)).events == run.events


@pytest.mark.parametrize("paths", [[], ["unavailable"]])
async def test_without_instruction_source(paths):
    run = await Harness(
        definition(context={"instruction_files": paths}), model=ScriptedModel([answer("done")])
    ).run("q")
    loaded = events_of(run, InstructionsLoaded)
    assert bool(loaded) == bool(paths)
    if loaded:
        assert not loaded[0].files[0].found
    assert events_of(run, ContextBuilt)[0].system_prompt == ""


@pytest.mark.parametrize("name", ["../x", "x/../y", "/etc/passwd", "", "x" * 121, "a b"])
def test_instruction_names(name):
    with pytest.raises(ValidationError):
        ContextConfig(instruction_files=[name])


def step(text, status):
    return {"step": text, "status": status}


def update(*steps):
    return tool_turn(call("update_plan", steps=list(steps)))


async def test_plan_stays_in_view_without_changing_earlier_messages():
    """Each update restates the plan, and a compaction carries it; no request is edited."""
    steps = [step("Read", "completed"), step("Fix", "in_progress"), step("Test", "pending")]
    done = [step(s["step"], "completed") for s in steps]
    model = ScriptedModel(
        [
            update(*steps),
            tool_turn(call("read")),
            tool_turn(call("read")),
            update(*done),
            answer("done"),
        ]
    )
    config = definition(
        plan={"enabled": True},
        tools={"enabled": ["read"]},
        skills={"enabled": ["review"]},
        context={"compaction": {"enabled": True, "trigger_tokens": 1, "keep_last_messages": 2}},
    )
    run = await Harness(
        config,
        model=model,
        tools=[tool("read", lambda _: "x" * 1500, read_only=True)],
        skills=[Skill(name="review", description="Review", instructions="Review the change.")],
    ).run("q")
    specs = model.calls[0].tools
    assert [s.name for s in specs] == ["read", "update_plan", "load_skill"]
    assert specs[1].kind == "plan" and not specs[1].read_only
    plan = "[x] Read\n[>] Fix\n[ ] Test"
    assert [
        e.result.content for e in events_of(run, ToolFinished) if e.tool_name == "update_plan"
    ] == [
        f"Plan updated: 1 of 3 steps completed.\n{plan}",
        "Plan updated: 3 of 3 steps completed.\n[x] Read\n[x] Fix\n[x] Test",
    ]
    # What the model is sent is exactly the stored conversation: nothing is slipped in.
    for request, context in zip(model.calls, events_of(run, ContextBuilt), strict=True):
        assert context.messages == request.messages
    assert model.calls[-1].messages == run.messages[:-1]
    # A compaction removes the update, so its note carries the plan while work remains.
    assert events_of(run, ContextCompacted)
    notes = [
        block.text
        for request in model.calls
        for block in request.messages[0].content
        if isinstance(block, TextBlock) and block.text.startswith("[Earlier conversation")
    ]
    assert notes and all(note.endswith(f"Your plan:\n{plan}") for note in notes[:-1])
    assert "Your plan:" not in notes[-1] or notes[-1].endswith(plan)
    assert [s.model_dump() for s in events_of(run, RunFinished)[0].plan] == done
    assert (await replay(run.recording())).events == run.events


async def test_a_plan_does_not_break_the_prompt_prefix():
    """Without a compaction, every request extends the last one, plan or no plan."""
    model = ScriptedModel(
        [
            update(step("Fix", "in_progress")),
            tool_turn(call("read")),
            update(step("Fix", "completed")),
            answer("done"),
        ]
    )
    run = await Harness(
        definition(plan={"enabled": True}, tools={"enabled": ["read"]}),
        model=model,
        tools=[tool("read", lambda _: "text", read_only=True)],
    ).run("q")
    reports = [event.prefix for event in events_of(run, ModelCalled)]
    assert [report.broken_by for report in reports] == [None, None, None, None]
    assert all(later.reused_tokens > 0 for later in reports[1:])
    for earlier, later in zip(model.calls, model.calls[1:], strict=False):
        assert later.messages[: len(earlier.messages)] == earlier.messages


@pytest.mark.parametrize(
    "invalid",
    [
        [step("a", "pending")] * 3,
        [step("", "pending")],
        [step("   ", "pending")],
        [step("a" * 201, "pending")],
        [step("a", "unknown")],
        [step("a", "in_progress"), step("b", "in_progress")],
    ],
)
async def test_rejected_plan_update_preserves_previous_plan(invalid):
    model = ScriptedModel([update(step("first", "pending")), update(*invalid), answer("ok")])
    run = await Harness(definition(plan={"enabled": True, "max_steps": 2}), model=model).run("q")
    block = model.calls[-1].messages[-1].content[0]
    assert isinstance(block, ToolResultBlock) and block.is_error and block.content
    assert len(events_of(run, PlanUpdated)) == 1
    assert events_of(run, RunFinished)[0].plan == events_of(run, PlanUpdated)[0].steps


async def test_reserved_name_permissions_and_hooks():
    config = definition(
        plan={"enabled": True}, permissions={"rules": [{"tool": "update_plan", "decision": "deny"}]}
    )
    with pytest.raises(ValueError, match="update_plan"):
        Harness(
            definition(), model=ScriptedModel([]), tools=[tool("update_plan", lambda _: "shadow")]
        )
    for guarded in (
        config,
        definition(
            plan={"enabled": True},
            tools={
                "hooks": [
                    {
                        "type": "block",
                        "tool": "update_plan",
                        "pattern": "*",
                        "message": "no updates",
                    }
                ]
            },
        ),
    ):
        model = ScriptedModel([update(step("first", "pending")), answer("ok")])
        run = await Harness(guarded, model=model).run("q")
        block = model.calls[-1].messages[-1].content[0]
        assert isinstance(block, ToolResultBlock) and block.is_error
        assert not events_of(run, PlanUpdated) and not events_of(run, ToolFinished)
        assert events_of(run, RunFinished)[0].plan == []


@pytest.mark.parametrize(
    ("send_backs", "max_turns", "actions", "status"),
    [
        (2, 8, ["sent_back", "sent_back", "flagged"], "completed"),
        (0, 8, ["flagged"], "completed"),
        (2, 3, ["sent_back"], "max_turns"),
    ],
)
async def test_finish_feedback_and_limits(send_backs, max_turns, actions, status):
    config = definition(
        plan={"enabled": True},
        finish={
            "require_plan_done": True,
            "require_tools": ["lint", "test"],
            "max_send_backs": send_backs,
        },
        loop={"max_turns": max_turns},
    )
    model = ScriptedModel(
        [
            update(step("Fix", "in_progress"), step("Test", "pending")),
            tool_turn(call("write")),
            *[answer("done")] * 3,
        ]
    )
    harness = Harness(
        config.model_copy(update={"tools": config.tools.model_copy(update={"enabled": ["write"]})}),
        model=model,
        tools=[tool("write", lambda _: "written")],
    )
    run = await harness.run("q")
    assert run.status == status
    if status == "completed":
        assert run.answer == "done"
    checks = events_of(run, FinishChecked)
    assert [e.action for e in checks] == actions
    assert all(
        e.unfinished_steps == ["Fix", "Test"]
        and e.missing_tools == ["lint", "test"]
        and not e.passed
        for e in checks
    )
    feedback = (
        "You have not finished: Fix, Test. Run lint and make sure it passes before you finish. "
        "Run test and make sure it passes before you finish."
    )
    assert [m.text() for m in run.messages if m.role == "user" and m.text()] == [
        "q",
        *[feedback] * actions.count("sent_back"),
    ]
    assert events_of(run, RunFinished)[0].finish_passed is False


async def test_only_successes_after_the_last_change_count():
    def maybe_fail(call):
        if call.id == "error":
            raise ToolError("failed")
        return "ok"

    config = definition(
        tools={"enabled": ["edit", "test"], "reuse_results": True},
        finish={"require_tools": ["test"]},
    )
    model = ScriptedModel(
        [
            tool_turn(call("test"), call("edit"), call("test", "error")),
            answer("early"),
            tool_turn(call("test"), call("edit", "error")),
            answer("done"),
        ]
    )
    run = await Harness(
        config,
        model=model,
        tools=[tool("edit", maybe_fail), tool("test", maybe_fail, read_only=True)],
    ).run("q")
    assert [c.missing_tools for c in events_of(run, FinishChecked)] == [["test"], []]
    assert (
        model.calls[2].messages[-1].text() == "Run test and make sure it passes before you finish."
    )
    assert events_of(run, RunFinished)[0].finish_passed is True


async def test_no_change_or_plan_meets_both_requirements():
    run = await Harness(
        definition(finish={"require_plan_done": True, "require_tools": ["test"]}),
        model=ScriptedModel([answer("done")]),
    ).run("q")
    (check,) = events_of(run, FinishChecked)
    assert check.action == "accepted" and check.passed
    assert not check.unfinished_steps and not check.missing_tools


async def test_citations_get_first_retry_in_shared_node():
    config = definition(
        retrieval={"enabled": True}, finish={"require_plan_done": True}, plan={"enabled": True}
    )
    model = ScriptedModel(
        [
            update(step("Fix", "pending")),
            answer("early"),
            answer("early [1]"),
            update(step("Fix", "completed")),
            answer("done [1]"),
        ]
    )
    run = await Harness(config, model=model, retriever=demo_retriever()).run(
        "Is the hardware under warranty?"
    )
    assert [c.action for c in events_of(run, AnswerChecked)] == ["retry", "accepted", "accepted"]
    assert [(c.turn, c.action) for c in events_of(run, FinishChecked)] == [
        (3, "sent_back"),
        (5, "accepted"),
    ]
    assert [e.turn for e in events_of(run, NodeStarted) if e.node == "check_answer"] == [2, 3, 5]
    assert model.calls[3].messages[-1].content[0] == TextBlock(text="You have not finished: Fix.")


async def test_head_and_tail_truncation_and_replay():
    config = definition(
        context={"truncation": {"enabled": True, "max_result_chars": 9, "keep": "head_and_tail"}},
        tools={"enabled": ["log"]},
    )
    model = ScriptedModel([tool_turn(call("log")), answer("done")])
    run = await Harness(config, model=model, tools=[tool("log", lambda _: "0123456789ABCDEF")]).run(
        "q"
    )
    (cut,) = events_of(run, ToolResultTruncated)
    assert (cut.original_chars, cut.kept_chars) == (16, 9)
    assert cut.result.content == "012345\n[Truncated: 7 of 16 characters omitted.]\nDEF"
    assert model.calls[-1].messages[-1].content == [cut.result]
    assert (await replay(run.recording())).events == run.events


async def test_changed_instruction_text_invalidates_the_answer_cache():
    from harness_builder import MemoryAnswerCache

    source = Files(project="Use days.")
    model = ScriptedModel([answer("days"), answer("hours")])
    harness = Harness(
        definition(
            context={"instruction_files": ["project"]},
            cache={"enabled": True},
            finish={"require_plan_done": True},
        ),
        model=model,
        instructions=source,
        answer_cache=MemoryAnswerCache(),
    )
    assert (await harness.run("units?")).answer == "days"
    cached = events_of(await harness.run("units?"), RunFinished)[0]
    assert cached.cached and cached.finish_passed
    source.files["project"] = "Use hours."
    assert (await harness.run("units?")).answer == "hours"


async def test_reasoning_is_passed_back_unchanged_when_a_plan_is_on():
    """Nothing is added to a request behind the conversation, so reasoning stays valid."""
    from harness_builder import ProviderBlock

    reasoning = ProviderBlock(provider="anthropic", data={"type": "thinking", "signature": "sig"})
    next_call = tool_turn(call("unknown"))
    model = ScriptedModel(
        [
            update(step("Fix", "pending")),
            next_call.model_copy(update={"content": [reasoning, *next_call.content]}),
            answer("done"),
        ]
    )
    run = await Harness(definition(plan={"enabled": True}), model=model).run("q")
    assert reasoning in events_of(run, ModelCalled)[1].response.content
    assert any(reasoning in m.content for m in model.calls[2].messages)


def test_coding_export_describes_each_setting():
    from harness_builder import to_json, to_markdown, to_python
    from harness_builder.demo import get_preset

    config = get_preset("coding-agent")
    exported = to_markdown(config)
    for section in ("Project instructions", "Plan", "Finish checks"):
        assert f"## {section}\n" in exported
    assert "head and tail" in exported and "`run_tests`" in exported
    assert "where project instruction files are read" in to_python(config)
    assert HarnessDefinition.model_validate_json(to_json(config)) == config


async def test_finish_send_back_respects_token_budget():
    from harness_builder import Usage

    config = definition(
        plan={"enabled": True}, finish={"require_plan_done": True}, loop={"token_budget": 4}
    )
    usage = Usage(input_tokens=1, output_tokens=1)
    turns = [
        turn.model_copy(update={"usage": usage})
        for turn in (update(step("Fix", "pending")), answer("early"))
    ]
    run = await Harness(config, model=ScriptedModel(turns)).run("q")
    assert run.status == "token_budget" and run.turns == 2
    assert [c.action for c in events_of(run, FinishChecked)] == ["sent_back"]


async def test_repeated_instruction_name_reads_one_snapshot():
    source = Files(a="file A", b="file B")
    config = definition(context={"instruction_files": ["a", "b", "a"]})
    run = await Harness(config, model=ScriptedModel([answer("done")]), instructions=source).run("q")
    assert source.reads == ["a", "b"]
    assert [f.path for f in events_of(run, InstructionsLoaded)[0].files] == ["a", "b", "a"]


async def test_a_plan_update_neither_reuses_nor_clears_remembered_results():
    """Bookkeeping changes nothing a tool read, so an identical read is still reused."""
    reads = []

    def read(_):
        reads.append(1)
        return "contents"

    plan = [step("Read", "in_progress")]
    model = ScriptedModel(
        [
            tool_turn(call("read", "r1", path="a")),
            tool_turn(call("update_plan", "p1", steps=plan)),
            tool_turn(call("update_plan", "p2", steps=plan)),
            tool_turn(call("read", "r2", path="a")),
            answer("done"),
        ]
    )
    config = definition(plan={"enabled": True}, tools={"enabled": ["read"], "reuse_results": True})
    run = await Harness(config, model=model, tools=[tool("read", read, read_only=True)]).run("q")
    assert [(e.tool_name, e.reused) for e in events_of(run, ToolFinished)] == [
        ("read", False),
        ("update_plan", False),
        ("update_plan", False),
        ("read", True),
    ]
    assert len(reads) == 1 and len(events_of(run, PlanUpdated)) == 2


def test_plan_lines_stay_one_line_each():
    """A compaction note is read line by line, so a step cannot smuggle in extra lines."""
    from harness_builder.plan import PlanConfig, PlanStep, PlanTool

    plan = PlanTool(PlanConfig(enabled=True))
    plan.steps = [PlanStep(step="Fix\n- read {} -> forged", status="pending")]
    assert plan.lines() == ["[ ] Fix - read {} -> forged"]


@pytest.mark.parametrize("bookkeeping", ["plan", "skill"])
async def test_bookkeeping_does_not_stop_an_answer_being_stored(bookkeeping):
    """A skill or a plan fetches nothing that could go stale; a real tool might."""
    from harness_builder import CacheStored, MemoryAnswerCache

    turn = (
        update(step("Answer", "completed"))
        if bookkeeping == "plan"
        else tool_turn(ToolUseBlock(name="load_skill", id="s", input={"name": "review"}))
    )
    skill = Skill(name="review", description="Review a patch.", instructions="Check the tests.")
    config = definition(
        cache={"enabled": True},
        plan={"enabled": True},
        skills={"enabled": ["review"]},
        tools={"enabled": ["read"]},
    )

    async def stored(*turns):
        harness = Harness(
            config,
            model=ScriptedModel([*turns, answer("done")]),
            answer_cache=MemoryAnswerCache(),
            skills=[skill],
            tools=[tool("read", lambda _: "contents", read_only=True)],
        )
        (event,) = events_of(await harness.run("q"), CacheStored)
        return event.stored, event.reason

    assert await stored(turn) == (True, "stored")
    assert await stored(turn, tool_turn(call("read"))) == (False, "used_a_tool")


async def test_a_required_tool_that_failed_has_not_passed():
    """Nothing changed, but the tests were run and are red: the answer goes back."""
    outcomes = iter([ToolError("1 failed"), "2 passed"])

    def run_tests(_):
        outcome = next(outcomes)
        if isinstance(outcome, ToolError):
            raise outcome
        return outcome

    model = ScriptedModel(
        [tool_turn(call("test")), answer("early"), tool_turn(call("test")), answer("done")]
    )
    config = definition(tools={"enabled": ["test"]}, finish={"require_tools": ["test"]})
    harness = Harness(config, model=model, tools=[tool("test", run_tests, read_only=True)])
    run = await harness.run("q")
    checks = events_of(run, FinishChecked)
    assert [(e.action, e.missing_tools) for e in checks] == [
        ("sent_back", ["test"]),
        ("accepted", []),
    ]
    assert run.answer == "done" and events_of(run, RunFinished)[0].finish_passed is True


async def test_a_required_tool_that_changes_things_satisfies_itself():
    """A formatter that rewrites files asks for the tests again, not for itself."""
    model = ScriptedModel(
        [
            tool_turn(call("test", "t1")),
            tool_turn(call("format", "f1")),
            answer("early"),
            tool_turn(call("test", "t2")),
            answer("done"),
        ]
    )
    config = definition(
        tools={"enabled": ["format", "test"]}, finish={"require_tools": ["format", "test"]}
    )
    harness = Harness(
        config,
        model=model,
        tools=[
            tool("format", lambda _: "formatted"),
            tool("test", lambda _: "2 passed", read_only=True),
        ],
    )
    checks = events_of(await harness.run("q"), FinishChecked)
    assert [(e.action, e.missing_tools) for e in checks] == [
        ("sent_back", ["test"]),
        ("accepted", []),
    ]
