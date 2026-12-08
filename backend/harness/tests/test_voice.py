"""Confidence gating, spoken feedback and text normalization."""

import pytest
from pydantic import ValidationError

from harness_builder import (
    Harness,
    Heard,
    NodeStarted,
    RunFinished,
    ScriptedModel,
    SpeechHeard,
    SpeechSpoken,
    VoiceConfig,
    speakable,
)

from .conftest import answer, events_of, make_harness, tool_turn, use


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (" `inline`\n```python\ncode\n```", "inline code"),
        ("[Portal](https://example.test/path) [2].", "Portal."),
        ('# **Heading**\n> "Yes" and _sure_.', "Heading Yes and sure."),
        ("- First\n* Second!\n1. Third\n2) Fourth?", "First. Second! Third. Fourth?"),
        ("5% & 2+3=5 @ Noon", "5 percent and 2 plus 3 equals 5 at Noon"),
        (" A\n\t B   C ", "A B C"),
        ("It's 'Thursday'.", "It's Thursday."),
        ("• Thursday morning", "Thursday morning."),
        ("", ""),
    ],
)
def test_spoken_text(text, expected):
    assert speakable(text, 300) == expected


@pytest.mark.parametrize(
    ("start", "expected"),
    [
        ("First. More words here", "First."),
        ("The last whole word", "The last whole"),
        ("x" * 60, ""),
    ],
)
def test_truncation(start, expected):
    spoken = speakable(start + " and much more" * 10, 50)
    assert spoken == (expected + " I can tell you more if you like.").strip()
    assert len(spoken) <= 50


@pytest.mark.parametrize("source", ["deepgram", "browser", "scripted", None])
async def test_heard_at_floor_and_typed_default(source):
    model = ScriptedModel([answer("25% [1].")])
    base = make_harness()
    definition = base.definition.model_copy(update={"voice": VoiceConfig(enabled=True)})
    heard = Heard(confidence=0.6, duration_ms=1234, source=source) if source else None
    run = await Harness(definition, model=model).run("How much?", heard=heard)
    (event,) = events_of(run, SpeechHeard)
    assert (event.source, event.confidence, event.duration_ms) == (
        source or "typed",
        0.6 if source else 1,
        1234 if source else 0,
    )
    assert run.recording().heard == Heard(
        confidence=event.confidence, duration_ms=event.duration_ms, source=event.source
    )
    assert event.transcript == "How much?" and event.understood and len(model.calls) == 1
    assert events_of(run, RunFinished)[0].spoken == "25 percent."
    assert events_of(run, SpeechSpoken)[0].estimated_ms == 800


async def test_unclear_speech_skips_model_tools_and_retrieval():
    model = ScriptedModel([tool_turn(use())])
    base = make_harness()
    definition = base.definition.model_copy(
        update={
            "voice": VoiceConfig(enabled=True),
            "retrieval": base.definition.retrieval.model_copy(update={"enabled": True}),
        }
    )
    run = await Harness(definition, model=model, tools=base.tools).run(
        "uh", heard=Heard(confidence=0.59, duration_ms=3, source="browser")
    )
    assert [e.type for e in run.events] == [
        "run_started",
        "node_started",
        "speech_heard",
        "node_started",
        "speech_spoken",
        "run_finished",
    ]
    assert [e.node for e in events_of(run, NodeStarted)] == ["listen", "speak"]
    assert not events_of(run, SpeechHeard)[0].understood
    assert run.status == "unclear_speech" and run.turns == 0 and not model.calls
    assert (
        run.answer
        == events_of(run, RunFinished)[0].spoken
        == ("Sorry, I did not catch that. Could you say it again?")
    )


@pytest.mark.parametrize("filler", ["Please wait.", ""])
async def test_filler_after_first_known_route_before_gate_per_turn(filler):
    base = make_harness()
    model = ScriptedModel(
        [
            tool_turn(use("x", "missing"), use("first"), use("second")),
            tool_turn(use("next")),
            answer("Done."),
        ]
    )
    definition = base.definition.model_copy(
        update={"voice": VoiceConfig(enabled=True, filler=filler)}
    )
    run = await Harness(definition, model=model, tools=base.tools).run("Add.")
    fillers = [e for e in events_of(run, SpeechSpoken) if e.kind == "filler"]
    assert [e.turn for e in fillers] == ([1, 2] if filler else [])
    for e in fillers:
        assert e.text == filler and e.estimated_ms == 800
        previous, following = run.events[e.seq - 1], run.events[e.seq + 1]
        assert previous.type == "tool_routed" and previous.known
        assert following.type == "node_started" and following.node == "permission_gate"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("min_confidence", -1),
        ("min_confidence", 2),
        ("filler", "a" * 121),
        ("max_spoken_chars", 49),
        ("max_spoken_chars", 2001),
    ],
)
def test_voice_config_bounds(field, value):
    with pytest.raises(ValidationError):
        VoiceConfig.model_validate({field: value})


async def test_voice_does_not_repeat_a_previous_exchange_on_model_error():
    from harness_builder import Message, TextBlock

    base = make_harness()
    definition = base.definition.model_copy(update={"voice": VoiceConfig(enabled=True)})
    history = [
        Message.user_text("Earlier?"),
        Message(role="assistant", content=[TextBlock(text="Yes.")]),
    ]
    run = await Harness(definition, model=ScriptedModel([])).run("Now?", history=history)
    assert run.status == "model_error"
    assert not events_of(run, SpeechSpoken)
    assert events_of(run, RunFinished)[0].spoken is None
