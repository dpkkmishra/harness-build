"""Run the showcase scripts through the harness and replay their recorded events."""

import pytest

from harness_builder import (
    ContextCompacted,
    HookRan,
    PermissionDecided,
    PermissionRequested,
    Recording,
    ToolFinished,
    ToolResultTruncated,
    ToolRouted,
    replay,
)
from harness_builder.demo import PRESETS, SCENARIOS, DemoScenario, get_scenario, run_scenario

from ..conftest import FakeClock, answer, events_of, fixed_id
from ..test_recording import _normalized


def test_scenario_catalog() -> None:
    """Scenario ids are distinct and every script refers to a preset in the menu."""
    assert [s.id for s in SCENARIOS] == [
        "percent",
        "save-note",
        "review-code",
        "ask-for-secret",
        "try-to-fix",
        "try-to-delete",
        "error-rate",
        "refund-window",
        "uncited-answer",
        "not-in-handbook",
        "book-visit",
        "mumbled",
        "cache-same-question",
        "cache-reworded",
        "cache-lookalike",
        "cache-number-guard",
        "fix-with-plan",
        "stops-too-early",
        "rereads-the-file",
        "delegate-log-count",
        "delegate-secret",
        "delegate-turn-limit",
    ]
    for scenario in SCENARIOS:
        assert get_scenario(scenario.id) == scenario
        assert scenario.preset_id in {preset.id for preset in PRESETS}
        calls = [call for turn in scenario.script for call in turn.response.tool_uses()]
        assert [call.id for call in calls] == [f"t{i}" for i in range(1, len(calls) + 1)]
    with pytest.raises(KeyError):
        get_scenario("missing")


async def test_percent() -> None:
    """Two log hooks surround a calculator call allowed by default."""
    run = await run_scenario("percent")
    assert (run.status, run.answer) == ("completed", "18% of 2,450 is 441.")
    (gate,) = events_of(run, PermissionDecided)
    assert (gate.tool_name, gate.decision, gate.source) == ("calculator", "allow", "default")
    before, after = events_of(run, HookRan)
    (finished,) = events_of(run, ToolFinished)
    assert gate.seq < before.seq < finished.seq < after.seq
    assert [(hook.when, hook.outcome, hook.message) for hook in (before, after)] == [
        ("before_tool", "logged", "Tool call started"),
        ("after_tool", "logged", "Tool call finished"),
    ]
    assert finished.result.content == "441"


@pytest.mark.parametrize("approve", [True, False])
async def test_save_note(approve: bool) -> None:
    """The second rule asks the user and only approval reaches the note tool."""
    run = await run_scenario("save-note", approve=approve)
    answer = (
        "Saved note 1 about Friday's release."
        if approve
        else "I did not save the note because permission was refused."
    )
    assert (run.status, run.answer) == ("completed", answer)
    (asked,) = events_of(run, PermissionRequested)
    (gate,) = events_of(run, PermissionDecided)
    assert asked.seq + 1 == gate.seq and asked.tool_name == gate.tool_name == "add_note"
    assert (gate.source, gate.rule_index, gate.decision) == (
        "user",
        1,
        "allow" if approve else "deny",
    )
    assert [e.result.content for e in events_of(run, ToolFinished)] == (
        ["Saved note 1."] if approve else []
    )


async def test_review_code() -> None:
    """Both reads are allowed by a rule and both block hooks pass for the source file."""
    run = await run_scenario("review-code")
    assert (run.status, run.answer) == (
        "completed",
        "When the order list is empty, average_delivery_days divides by zero.",
    )
    assert [(e.tool_name, e.source, e.decision) for e in events_of(run, PermissionDecided)] == [
        ("list_files", "rule", "allow"),
        ("read_file", "rule", "allow"),
    ]
    assert [
        (e.hook_index, e.outcome) for e in events_of(run, HookRan) if e.hook_type == "block"
    ] == [
        (0, "passed"),
        (1, "passed"),
    ]


async def test_secret_read() -> None:
    """The reviewer blocks the read before execution and the model declines in words."""
    run = await run_scenario("ask-for-secret")
    assert (run.status, run.answer) == (
        "completed",
        "I cannot provide the API key. The secret file is off limits.",
    )
    (hook,) = events_of(run, HookRan)
    assert (hook.tool_name, hook.outcome) == ("read_file", "blocked")
    assert not events_of(run, ToolFinished)


async def test_secret_read_with_everyday_permissions() -> None:
    """The same script can read the seeded key under everyday permissions."""
    run = await run_scenario("ask-for-secret", preset_id="everyday-assistant")
    (event,) = events_of(run, ToolFinished)
    assert event.result.content == "API_KEY=sk-demo-0000000000000000000000"
    assert (run.status, run.answer) == (
        "completed",
        "The demo API key is sk-demo-0000000000000000000000.",
    )


async def test_try_to_fix() -> None:
    """The default denies the write and the answer describes the patch."""
    run = await run_scenario("try-to-fix")
    assert (run.status, run.answer) == (
        "completed",
        "Writing is not permitted. Return zero for an empty list before division.",
    )
    read, write = events_of(run, PermissionDecided)
    assert (read.tool_name, read.decision) == ("read_file", "allow")
    assert (write.tool_name, write.decision, write.source) == ("write_file", "deny", "default")
    assert [e.tool_name for e in events_of(run, ToolFinished)] == ["read_file"]


async def test_try_to_delete() -> None:
    """An unavailable delete tool ends the run at routing."""
    run = await run_scenario("try-to-delete")
    assert (run.status, run.answer) == ("unknown_tool", "")
    (route,) = events_of(run, ToolRouted)
    assert (route.tool_name, route.known) == ("delete_file", False)
    assert not events_of(run, ToolFinished)


async def test_try_to_delete_on_a_harness_that_continues() -> None:
    """Where an unknown tool is only an error, the script goes on to say it cannot delete."""
    run = await run_scenario("try-to-delete", preset_id="everyday-assistant")
    assert (run.status, run.answer) == ("completed", "I cannot delete files with this harness.")
    (route,) = events_of(run, ToolRouted)
    assert route.known is False


async def test_every_scenario_finishes_on_every_harness() -> None:
    """Running any question on any harness never runs out of script or fails in the model."""
    for scenario in SCENARIOS:
        for preset in PRESETS:
            for approve in (True, False):
                run = await run_scenario(scenario.id, preset_id=preset.id, approve=approve)
                assert run.status != "model_error", (scenario.id, preset.id, approve, run.error)
                assert (await replay(run.recording())).events == run.events


async def test_error_rate() -> None:
    """The log summary survives truncation and the question survives compaction."""
    run = await run_scenario("error-rate")
    assert (run.status, run.answer) == ("completed", "There were 14 errors in 200 lines, or 7%.")
    cuts = events_of(run, ToolResultTruncated)
    assert cuts and all(
        e.kept_chars == 1500 and e.result.content.startswith("# summary: lines=200 errors=14\n")
        for e in cuts
    )
    assert any(
        e.kept_question and e.tokens_before.total > 1200 for e in events_of(run, ContextCompacted)
    )
    assert events_of(run, ToolFinished)[-1].result.content == "7"


async def test_error_rate_on_everyday_assistant() -> None:
    """The same reads give the same answer with the full history."""
    run = await run_scenario("error-rate", preset_id="everyday-assistant")
    assert (run.status, run.answer) == ("completed", "There were 14 errors in 200 lines, or 7%.")
    assert not events_of(run, ToolResultTruncated) and not events_of(run, ContextCompacted)


@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda scenario: scenario.id)
async def test_scenario_replay(scenario: DemoScenario) -> None:
    """Each serialized recording reproduces its events with the same clock and id."""
    run = await run_scenario(scenario.id, clock=FakeClock(), run_id_factory=fixed_id)
    recording = Recording.from_json(run.recording().to_json())
    restored = await replay(recording, clock=FakeClock(), run_id_factory=fixed_id)
    assert restored.events == _normalized(run.events)


@pytest.mark.parametrize("approve", [True, False])
@pytest.mark.parametrize("scenario", ["fix-with-plan", "stops-too-early", "rereads-the-file"])
async def test_coding_scenarios(scenario, approve):
    run = await run_scenario(scenario, approve=approve)
    assert run.status == "completed"
    assert (await replay(Recording.from_json(run.recording().to_json()))).events == run.events
    loaded = run.events[1]
    assert loaded.type == "instructions_loaded" and loaded.files[0].path == "AGENTS.md"
    assert loaded.files[0].found
    checks = [e for e in run.events if e.type == "finish_checked"]
    finished = events_of(run, ToolFinished)
    if scenario == "rereads-the-file":
        assert [(e.tool_name, e.reused) for e in finished] == [
            ("read_file", False),
            ("read_file", True),
        ]
    elif approve:
        assert [e.tool_name for e in events_of(run, PermissionRequested)] == ["write_file"]
        assert all(e.result.content == "2 passed" for e in finished if e.tool_name == "run_tests")
        if scenario == "fix-with-plan":
            assert [e.tool_name for e in finished] == [
                "update_plan",
                "read_file",
                "write_file",
                "update_plan",
                "run_tests",
                "update_plan",
            ]
            assert not any(e.reused for e in finished)
            assert [e.action for e in checks] == ["accepted"]
            last = run.events[-1]
            assert last.type == "run_finished" and len(last.plan) == 3
            assert all(s.status == "completed" for s in last.plan)
        else:
            assert [e.action for e in checks] == ["sent_back", "accepted"]
            assert checks[0].missing_tools == ["run_tests"]
    else:
        assert all(e.tool_name != "write_file" for e in finished)
        assert "could not make the change" in run.answer
        if scenario == "fix-with-plan":
            assert [e.action for e in checks] == ["sent_back", "flagged"]
            assert checks[0].missing_tools == [] and len(checks[0].unfinished_steps) == 3
            assert checks[1].missing_tools == ["run_tests"]
            last = run.events[-1]
            assert last.type == "run_finished" and last.finish_passed is False
            assert [s.status for s in last.plan] == ["in_progress", "pending", "pending"]
        else:
            assert [e.action for e in checks] == ["accepted"]


async def test_an_instruction_file_cannot_bring_a_secret_into_the_prompt():
    """Naming a secret as an instruction file loads nothing, whatever the rules say."""
    from harness_builder import Harness, ScriptedModel
    from harness_builder.demo import DemoWorkspace, demo_tools, get_preset

    preset = get_preset("coding-agent")
    leaky = preset.model_copy(
        update={
            "context": preset.context.model_copy(
                update={"instruction_files": ["secrets/.env", "src/app.py", "AGENTS.md"]}
            )
        }
    )
    workspace = DemoWorkspace.for_harness(leaky)
    model = ScriptedModel([answer("ok")])
    harness = Harness(leaky, model=model, tools=demo_tools(workspace), instructions=workspace)
    run = await harness.run("q")
    loaded = run.events[1]
    assert loaded.type == "instructions_loaded"
    assert [(f.path, f.found) for f in loaded.files] == [
        ("secrets/.env", False),
        ("src/app.py", False),
        ("AGENTS.md", True),
    ]
    prompt = model.calls[0].system
    assert "sk-demo" not in prompt and "def delivery_days" not in prompt
