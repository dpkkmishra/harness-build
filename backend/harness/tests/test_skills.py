"""Skills are indexed in context and loaded through ordinary tool routing."""

import pytest
from pydantic import ValidationError

from harness_builder import (
    CompactionConfig,
    ContextBuilt,
    ContextCompacted,
    ContextConfig,
    FunctionTool,
    Harness,
    HarnessDefinition,
    HookRan,
    LogHook,
    Message,
    PermissionDecided,
    PermissionRule,
    PermissionsConfig,
    Recording,
    ScriptedModel,
    Skill,
    SkillsConfig,
    ToolFinished,
    ToolResultTruncated,
    ToolRouted,
    ToolsConfig,
    ToolSpec,
    ToolUseBlock,
    TruncationConfig,
    estimate_text_tokens,
    replay,
)
from harness_builder.demo import DemoWorkspace, demo_tools

from .conftest import FakeClock, answer, events_of, fixed_id, tool_turn

FIRST = Skill(name="first", description="First task.", instructions="Read this first.")
SECOND = Skill(name="second", description="Second task.", instructions="Detailed guidance. " * 100)
INDEX = (
    "Be brief.\n\nSkills\nRead a skill with the load_skill tool before doing the work it describes."
    "\n- second: Second task.\n- first: First task."
)


def definition(**changes):
    fields = {
        "id": "mixed",
        "name": "Mixed",
        "context": ContextConfig(system_prompt="Be brief."),
        "tools": ToolsConfig(enabled=["calculator", "find_slots", "mcp__crm__lookup_customer"]),
        "skills": SkillsConfig(enabled=["second", "missing", "first"]),
    }
    return HarnessDefinition.model_validate({**fields, **changes})


def use_tool(tool_name, **arguments):
    # Repeat a use ID across sources to exercise ordered outcome replay.
    return ToolUseBlock(id="same", name=tool_name, input=arguments)


def harness(model, **changes):
    return Harness(
        definition(**changes),
        model=model,
        tools=demo_tools(DemoWorkspace()),
        skills=[FIRST, SECOND],
        clock=FakeClock(),
        run_id_factory=fixed_id,
    )


async def test_routing_context_and_exact_replay():
    calls = [
        use_tool("calculator", expression="1+1"),
        use_tool("find_slots", day="mon"),
        use_tool("load_skill", name=[]),
        use_tool("mcp__crm__lookup_customer", phone="555-0101"),
        use_tool("load_skill", name="first"),
        use_tool("load_skill", name="missing"),
        use_tool("other"),
    ]
    model = ScriptedModel([tool_turn(*calls), answer("done")])
    run = await harness(model).run("Help")
    assert [(e.tool_name, e.kind, e.source) for e in events_of(run, ToolRouted)] == [
        ("calculator", "function", None),
        ("find_slots", "api", "clinic-api"),
        ("load_skill", "skill", None),
        ("mcp__crm__lookup_customer", "mcp", "crm"),
        ("load_skill", "skill", "first"),
        ("load_skill", "skill", None),
        ("other", None, None),
    ]
    for request, event in zip(model.calls, events_of(run, ContextBuilt), strict=True):
        assert request.system == event.system_prompt == INDEX
        assert event.tokens.system == estimate_text_tokens(INDEX)
        assert [s.name for s in request.tools] == [*definition().tools.enabled, "load_skill"]
        assert request.tools[-1].input_schema["properties"] == {
            "name": {"type": "string", "enum": ["second", "first"]}
        }
    loaded, unknown = events_of(run, ToolFinished)[-2:]
    assert loaded.result.content == FIRST.instructions
    assert unknown.result.is_error and "second, first" in unknown.result.content
    recording = Recording.from_json(run.recording().to_json())
    assert recording.skills == [SECOND, FIRST]
    played = await replay(recording)
    assert played.events == run.events
    assert played.messages == run.messages


async def test_loader_passes_through_permission_gate():
    model = ScriptedModel(
        [
            tool_turn(use_tool("load_skill", name="first")),
            answer("denied"),
        ]
    )
    run = await harness(
        model,
        permissions=PermissionsConfig(rules=[PermissionRule(tool="load_skill", decision="deny")]),
    ).run("Read")
    assert [(e.decision, e.source) for e in events_of(run, PermissionDecided)] == [("deny", "rule")]
    assert not events_of(run, ToolFinished)


async def test_index_survives_compaction_and_loading_runs_hooks_and_truncation():
    model = ScriptedModel(
        [
            tool_turn(use_tool("load_skill", name="second")),
            answer("done"),
        ]
    )
    run = await harness(
        model,
        context=ContextConfig(
            system_prompt="Be brief.",
            truncation=TruncationConfig(enabled=True, max_result_chars=40),
            compaction=CompactionConfig(
                enabled=True, trigger_tokens=1, keep_last_messages=1, keep_question=False
            ),
        ),
        tools=ToolsConfig(hooks=[LogHook(when="after_tool", tool="load_skill")]),
    ).run(
        "Read",
        history=[
            Message.user_text("old question " * 200),
            Message(role="assistant", content=answer("old reply").content),
        ],
    )
    assert events_of(run, ContextCompacted)
    assert all(e.system_prompt == INDEX for e in events_of(run, ContextBuilt))
    assert events_of(run, ToolFinished)[0].result.content == SECOND.instructions
    assert events_of(run, HookRan)[0].outcome == "logged"
    truncated = events_of(run, ToolResultTruncated)[0]
    assert truncated.kept_chars == 40 and truncated.original_chars == len(SECOND.instructions)


async def test_only_unknown_skills_and_explicit_loader_name():
    model = ScriptedModel([tool_turn(use_tool("load_skill")), answer("done")])
    run = await harness(
        model, skills=SkillsConfig(enabled=["absent"]), tools=ToolsConfig(enabled=["load_skill"])
    ).run("Read")
    assert model.calls[0].system == "Be brief." and model.calls[0].tools == []
    assert not events_of(run, ToolRouted)[0].known


def test_duplicate_skills_and_shadowing():
    model = ScriptedModel([])
    with pytest.raises(ValueError, match="Duplicate skill"):
        Harness(definition(), model=model, skills=[FIRST, FIRST])
    shadow = FunctionTool(
        ToolSpec(name="load_skill", description="", input_schema={}), lambda _: ""
    )
    with pytest.raises(ValueError, match="load_skill"):
        Harness(definition(skills=SkillsConfig()), model=model, tools=[shadow])


@pytest.mark.parametrize(
    "enabled", [["a" * 41], ["Upper"], ["a", "a"], [str(i) for i in range(21)]]
)
def test_enabled_name_bounds(enabled):
    with pytest.raises(ValidationError):
        SkillsConfig(enabled=enabled)
