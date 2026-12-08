"""Showcase behavior and full traces captured before retrieval and voice existed."""

import gzip
import json
import runpy
from pathlib import Path

import pytest

from harness_builder import (
    AnswerChecked,
    ContextRetrieved,
    PermissionRequested,
    Recording,
    RunFinished,
    SpeechSpoken,
    ToolRouted,
    replay,
    to_markdown,
    to_python,
)
from harness_builder.demo import DEMO_SKILLS, DEMO_TOOL_SPECS, get_preset, run_scenario

from ..conftest import FakeClock, events_of, fixed_id
from .test_sources import extend_legacy_events


async def test_legacy_event_lists():
    fixture = Path(__file__).parent / "fixtures" / "legacy-events.json.gz"
    traces = json.loads(gzip.decompress(fixture.read_bytes()))
    assert len(traces) == 7
    for scenario, expected in traces.items():
        run = await run_scenario(scenario, clock=FakeClock(), run_id_factory=fixed_id)
        extend_legacy_events(expected)
        assert [e.model_dump(mode="json") for e in run.events] == expected, scenario


@pytest.mark.parametrize(
    ("scenario", "checks"),
    [
        ("refund-window", ["accepted"]),
        ("uncited-answer", ["retry", "accepted"]),
        ("not-in-handbook", []),
    ],
)
async def test_researcher(scenario, checks):
    run = await run_scenario(scenario)
    (search,) = events_of(run, ContextRetrieved)
    assert [e.action for e in events_of(run, AnswerChecked)] == checks
    assert search.mode_used == "hybrid" and search.embedder == "local-hash"
    assert bool(search.passages) == bool(checks)
    assert run.status == "completed"
    assert (await replay(Recording.from_json(run.recording().to_json()))).events == run.events


@pytest.mark.parametrize("approve", [True, False])
async def test_booking(approve):
    run = await run_scenario("book-visit", approve=approve)
    assert [(e.tool_name, e.kind) for e in events_of(run, ToolRouted)] == [
        ("load_skill", "skill"),
        ("mcp__crm__lookup_customer", "mcp"),
        ("find_slots", "api"),
        ("book_appointment", "api"),
    ]
    assert [e.tool_name for e in events_of(run, PermissionRequested)] == ["book_appointment"]
    spoken = events_of(run, SpeechSpoken)[-1]
    assert ("booked for Thursday" in spoken.text) == approve
    assert ("did not book" in spoken.text) != approve
    assert events_of(run, RunFinished)[0].spoken == spoken.text
    assert (await replay(Recording.from_json(run.recording().to_json()))).events == run.events


@pytest.mark.parametrize(
    ("preset", "section"),
    [
        ("grounded-researcher", "Retrieval"),
        ("voice-receptionist", "Voice"),
        ("cached-helpdesk", "Answer cache"),
        ("coding-agent", "Plan"),
        ("lead-with-sub-agents", "Sub-agents"),
    ],
)
def test_export_new_definitions(tmp_path, capsys, preset, section):
    definition = get_preset(preset)
    assert f"## {section}" in to_markdown(definition)
    path = tmp_path / "example.py"
    path.write_text(to_python(definition, specs=DEMO_TOOL_SPECS, skills=DEMO_SKILLS))
    assert runpy.run_path(str(path), run_name="__main__")["DEFINITION"] == definition
    assert "run_finished" in capsys.readouterr().out


async def test_every_event_carries_every_field():
    """The page checks events against the published schema, where every field is required."""
    from harness_builder.demo import SCENARIOS

    for scenario in SCENARIOS:
        run = await run_scenario(scenario.id)
        for event in run.events:
            assert set(event.model_dump(mode="json")) == set(type(event).model_fields), event.type
