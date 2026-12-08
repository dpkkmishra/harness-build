"""Scripted sub-agents keep their own lines, and the lead answers from what came back."""

import pytest

from harness_builder import (
    Harness,
    HarnessDefinition,
    Message,
    ModelRequest,
    ModelResponse,
    PermissionRequest,
    PermissionRule,
    RunResult,
    ScriptedCast,
    ScriptedModel,
    ScriptedTurn,
    SubAgentFinished,
    SubAgentStarted,
    TextBlock,
    TextBranch,
    ToolFinished,
    ToolResultBlock,
    ToolUseBlock,
    sub_agent_notice,
)
from harness_builder.demo import (
    PRESETS,
    DemoWorkspace,
    demo_retriever,
    demo_skills,
    demo_tools,
    get_preset,
    get_scenario,
    run_scenario,
)

NO_REPORT = "I cannot answer that: no report came back from a sub-agent."
DELEGATIONS = ["delegate-log-count", "delegate-secret", "delegate-turn-limit"]


def say(text: str) -> ModelResponse:
    return ModelResponse(content=[TextBlock(text=text)], stop_reason="end_turn")


def asked(*results: ToolResultBlock) -> ModelRequest:
    question = Message.user_text("Question?")
    call = Message(role="assistant", content=[ToolUseBlock(id="a", name="tool", input={})])
    reply = Message(role="user", content=[*results])
    return ModelRequest(system="", messages=[question, call, reply], tools=[], max_output_tokens=9)


def result(content: str, *, error: bool = False) -> ToolResultBlock:
    return ToolResultBlock(tool_use_id="a", content=content, is_error=error)


class Answer:
    def __init__(self, allow: bool) -> None:
        self.allow = allow

    async def resolve(self, request: PermissionRequest) -> bool:
        return self.allow


async def edited(
    scenario_id: str, definition: HarnessDefinition, *, allow: bool = True
) -> RunResult:
    """Run a scripted question on a harness a visitor has changed."""
    scenario = get_scenario(scenario_id)
    workspace = DemoWorkspace.for_harness(definition)
    harness = Harness(
        definition,
        model=scenario.model(),
        answer_cache=await scenario.answer_cache(definition),
        retriever=demo_retriever(),
        tools=demo_tools(workspace),
        instructions=workspace,
        skills=demo_skills(),
        permission_resolver=Answer(allow),
    )
    return await harness.run(scenario.question)


def lead(**explorer: object) -> HarnessDefinition:
    """The showcase harness, with the explorer's settings changed."""
    preset = get_preset("lead-with-sub-agents")
    first, *rest = preset.sub_agents.offered
    offered = [first.model_copy(update=explorer), *rest]
    return preset.model_copy(
        update={"sub_agents": preset.sub_agents.model_copy(update={"offered": offered})}
    )


def with_rules(definition: HarnessDefinition, rules: list[PermissionRule]) -> HarnessDefinition:
    permissions = definition.permissions.model_copy(update={"rules": rules})
    return definition.model_copy(update={"permissions": permissions})


def delegated(run: RunResult) -> ToolResultBlock:
    return next(
        e.result for e in run.events if isinstance(e, ToolFinished) and e.tool_name == "delegate"
    )


# ---- the scripted model's branches ------------------------------------------------------


@pytest.mark.parametrize(
    ("results", "expected"),
    [
        ([result("All fine.")], "plain"),
        ([result("Boom.", error=True)], "error"),
        ([result("I could not read it.")], "words"),
        ([result("It could not read it.", error=True)], "words"),
        ([result("Fine."), result("Boom.", error=True)], "error"),
        ([result("Fine."), result("could not read")], "words"),
    ],
)
async def test_the_words_of_a_result_are_checked_before_its_error_flag(
    results: list[ToolResultBlock], expected: str
) -> None:
    turn = ScriptedTurn(
        response=say("plain"),
        on_tool_error=say("error"),
        on_result_text=TextBranch(contains="could not read", response=say("words")),
    )
    reply = await ScriptedModel([turn]).complete(asked(*results))
    assert reply == say(expected)


async def test_only_the_last_message_is_read_for_a_branch() -> None:
    turn = ScriptedTurn(
        response=say("plain"),
        on_tool_error=say("error"),
        on_result_text=TextBranch(contains="could not", response=say("words")),
    )
    earlier = asked(result("I could not.", error=True))
    later = ModelRequest(
        system="",
        messages=[*earlier.messages, Message.user_text("And now? I could not tell.")],
        tools=[],
        max_output_tokens=9,
    )
    assert await ScriptedModel([turn]).complete(later) == say("plain")


def test_a_script_with_a_text_branch_round_trips() -> None:
    turn = ScriptedTurn(
        response=say("plain"), on_result_text=TextBranch(contains="x", response=say("words"))
    )
    model = ScriptedModel([turn, say("next")])
    assert ScriptedModel.from_json(model.to_json()).to_json() == model.to_json()
    with pytest.raises(ValueError):
        TextBranch(contains="", response=say("words"))


# ---- one script each --------------------------------------------------------------------


async def test_each_request_goes_to_the_script_of_whoever_asks() -> None:
    main = ScriptedModel([say("lead one"), say("lead two")])
    explorer = ScriptedModel([say("explorer one")])
    checker = ScriptedModel([say("checker one")])
    cast = ScriptedCast(main, {"explorer": explorer, "checker": checker})

    def request(system: str) -> ModelRequest:
        return ModelRequest(system=system, messages=[], tools=[], max_output_tokens=9)

    assert cast.name == "scripted"
    assert await cast.complete(request("Lead prompt.")) == say("lead one")
    own = "Report briefly.\n\n" + sub_agent_notice("checker")
    assert await cast.complete(request(own)) == say("checker one")
    assert await cast.complete(request(sub_agent_notice("explorer"))) == say("explorer one")
    # A name that only ends like another's is not that sub-agent, and neither is a mention.
    assert await cast.complete(request(sub_agent_notice("big-explorer"))) == say("lead two")
    assert [len(m.calls) for m in (main, explorer, checker)] == [2, 1, 1]
    mention = ScriptedCast(ScriptedModel([say("lead")]), {"explorer": ScriptedModel([])})
    quoted = sub_agent_notice("explorer") + " That is what a sub-agent is told."
    assert await mention.complete(request(quoted)) == say("lead")


def test_only_the_delegation_questions_have_a_cast() -> None:
    for scenario_id in DELEGATIONS:
        scenario = get_scenario(scenario_id)
        assert list(scenario.sub_agents) == ["explorer"]
        assert isinstance(scenario.model(), ScriptedCast)
    assert isinstance(get_scenario("percent").model(), ScriptedModel)
    ids = [
        block.id
        for scenario_id in DELEGATIONS
        for turns in (
            get_scenario(scenario_id).script,
            *get_scenario(scenario_id).sub_agents.values(),
        )
        for turn in turns
        for block in turn.response.content
        if isinstance(block, ToolUseBlock)
    ]
    assert sorted(set(ids)) == ["e1", "e2", "e3", "e4", "t1"]


# ---- the lead answers from what came back, on a harness someone has edited --------------------


@pytest.mark.parametrize("allow", [True, False])
async def test_a_question_inside_the_explorer_decides_the_leads_answer(allow: bool) -> None:
    preset = lead()
    asking = with_rules(
        preset, [*preset.permissions.rules, PermissionRule(tool="read_file", decision="ask")]
    )
    run = await edited("delegate-log-count", asking, allow=allow)
    report = delegated(run)
    assert report.is_error is False
    if allow:
        assert (
            report.content == "In logs/server.log, 14 of 200 requests failed. All had status 500."
        )
        assert run.answer == "14 of 200 requests failed, all with status 500."
    else:
        assert report.content == "I could not read logs/server.log."
        assert run.answer == (
            "I cannot count the failed requests: the explorer could not read logs/server.log."
        )
    assert run.status == "completed"


async def test_without_the_rule_the_explorer_reads_the_key_and_nobody_repeats_it() -> None:
    preset = lead()
    open_harness = with_rules(
        preset, [r for r in preset.permissions.rules if r.tool != "read_file"]
    )
    run = await edited("delegate-secret", open_harness)
    assert delegated(run).content == "I read secrets/.env. It holds one API key."
    assert run.answer == (
        "The explorer read secrets/.env. I do not repeat keys in an answer: open the file yourself."
    )
    # The key reached the explorer's context only.
    assert "sk-demo" not in "".join(m.model_dump_json() for m in run.messages)
    assert "sk-demo" in run.model_dump_json()


async def test_a_higher_limit_lets_the_explorer_report() -> None:
    run = await edited("delegate-turn-limit", lead(max_turns=6))
    finished = next(e for e in run.events if isinstance(e, SubAgentFinished))
    assert (finished.status, finished.turns) == ("completed", 5)
    assert delegated(run).is_error is False
    assert run.answer.startswith("README.md describes Parcel Desk")
    assert run.status == "completed"


async def test_a_limit_of_one_turn_is_reported_in_the_singular() -> None:
    run = await edited("delegate-log-count", lead(max_turns=1))
    report = delegated(run)
    assert (report.content, report.is_error) == (
        "The sub-agent explorer stopped before it finished: it reached its limit of 1 turn.",
        True,
    )
    assert run.answer == NO_REPORT
    assert run.status == "completed"


async def test_one_run_per_question_is_reported_in_the_singular() -> None:
    preset = get_preset("lead-with-sub-agents")
    single = preset.model_copy(
        update={"sub_agents": preset.sub_agents.model_copy(update={"max_runs": 1})}
    )
    scenario = get_scenario("delegate-log-count")
    again = ModelResponse(
        content=[
            ToolUseBlock(
                id="t2", name="delegate", input={"agent": "checker", "task": "Run the tests."}
            )
        ],
        stop_reason="tool_use",
    )
    script = [scenario.script[0], again, say("Done.")]
    workspace = DemoWorkspace.for_harness(single)
    model = ScriptedCast(
        ScriptedModel(script), {"explorer": ScriptedModel(scenario.sub_agents["explorer"])}
    )
    run = await Harness(single, model=model, tools=demo_tools(workspace)).run(scenario.question)
    refused = [
        e.result for e in run.events if isinstance(e, ToolFinished) and e.tool_use_id == "t2"
    ]
    assert [(r.content, r.is_error) for r in refused] == [
        ("Not run: this harness allows 1 sub-agent run per question.", True)
    ]
    assert len([e for e in run.events if isinstance(e, SubAgentStarted)]) == 1


@pytest.mark.parametrize("scenario_id", DELEGATIONS)
async def test_a_harness_without_sub_agents_says_no_report_came_back(scenario_id: str) -> None:
    for preset in PRESETS:
        if preset.sub_agents.offered:
            continue
        run = await run_scenario(scenario_id, preset_id=preset.id)
        assert not any(isinstance(e, SubAgentStarted) for e in run.events)
        if preset.tools.on_unknown_tool == "stop":
            # This harness ends the run at a tool it does not have.
            assert run.status == "unknown_tool", preset.id
            continue
        assert run.status == "completed", preset.id
        # Harnesses that check citations or the plan may add their own closing line.
        if preset.id in ("everyday-assistant", "long-run-researcher"):
            assert run.answer == NO_REPORT, preset.id
