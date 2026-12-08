"""Search context, citation decisions and run limits through the public harness."""

import pytest
from pydantic import ValidationError

from harness_builder import (
    AnswerChecked,
    ContextBuilt,
    ContextRetrieved,
    Harness,
    HarnessDefinition,
    HybridRetriever,
    LoopConfig,
    Message,
    NodeStarted,
    Passage,
    Recording,
    RetrievalConfig,
    RunFinished,
    RunStarted,
    ScriptedModel,
    TextBlock,
    VoiceConfig,
    estimate_text_tokens,
    replay,
)

from .conftest import answer, events_of

QUESTION = "What is the refund?"
POLICY = Passage(id="refund", source="Billing", text="Refund policy.")
SECOND = Passage(id="other", source="Terms", text="Refund terms.")
HEADER = "Sources (cite them by number, like [1]):\n"
EMPTY = "No sources matched this question. Say that the sources do not cover it."
REWRITE = (
    "Your answer must cite the sources by number, like [1], and use only what they say. Rewrite it."
)


def harness(responses, retriever=None, *, loop=None, voice=False, **search):
    return Harness(
        HarnessDefinition(
            id="test",
            name="Test",
            retrieval=RetrievalConfig(enabled=True, **search),
            loop=loop or LoopConfig(),
            voice=VoiceConfig(enabled=voice),
        ),
        model=ScriptedModel([answer(s) for s in responses]),
        retriever=retriever,
    )


class BrokenRetriever:
    async def retrieve(self, question, queries, config):
        raise ValueError("private retriever diagnostic")


@pytest.mark.parametrize(
    ("retriever", "sources", "count"),
    [
        (None, EMPTY, 0),
        (BrokenRetriever(), EMPTY, 0),
        (HybridRetriever([]), EMPTY, 0),
        (HybridRetriever([POLICY]), HEADER + "[1] Billing: Refund policy.", 1),
        (
            HybridRetriever([POLICY, SECOND]),
            HEADER + "[1] Billing: Refund policy.\n[2] Terms: Refund terms.",
            2,
        ),
    ],
)
async def test_sources_and_context_event(retriever, sources, count):
    run = await harness(["Yes [1]."], retriever).run(QUESTION)
    (search,) = events_of(run, ContextRetrieved)
    assert (search.queries, search.mode_used, search.embedder) == (
        [QUESTION, "refund"],
        "keyword",
        None,
    )
    assert (search.candidates, search.dropped, search.tokens) == (
        count,
        0,
        estimate_text_tokens(sources),
    )
    assert [p.number for p in search.passages] == list(range(1, count + 1))
    assert events_of(run, RunStarted)[0].question == QUESTION
    assert events_of(run, ContextBuilt)[0].messages == [
        Message(role="user", content=[TextBlock(text=QUESTION), TextBlock(text=sources)])
    ]
    assert events_of(run, RunFinished)[0].grounded is (True if count else None)
    assert "private retriever" not in run.model_dump_json()


async def test_recording_preserves_full_source_beyond_event_preview():
    passage = Passage(id="long", source="Archive", text="refund " + "x" * 2000)
    run = await harness(
        ["Yes."], HybridRetriever([passage]), require_citations=False, rewrite=False
    ).run(QUESTION)
    (event,) = events_of(run, ContextRetrieved)
    assert event.passages[0].text == passage.text[:1200] and event.queries == [QUESTION]
    assert passage.text in events_of(run, ContextBuilt)[0].messages[-1].text()
    assert not events_of(run, AnswerChecked)
    assert (await replay(Recording.from_json(run.recording().to_json()))).events == run.events


@pytest.mark.parametrize(
    ("policy", "responses", "actions", "grounded"),
    [
        ("retry", ["One [2][1][2].", "Again [0] and [98]."], ["retry", "flagged"], False),
        ("retry", ["Nothing.", "Policy [1][1]."], ["retry", "accepted"], True),
        ("flag", ["No citation [123]."], ["flagged"], False),
        ("flag", ["Policy [1]."], ["accepted"], True),
    ],
)
async def test_check_decisions(policy, responses, actions, grounded):
    run = await harness(responses, HybridRetriever([POLICY]), on_ungrounded=policy).run(QUESTION)
    checks = events_of(run, AnswerChecked)
    assert [e.action for e in checks] == actions
    if responses[0].startswith("One"):
        assert checks[0].citations == [2, 1] and checks[0].unknown == [2]
        assert checks[1].unknown == [0, 98]
    if actions[0] == "retry":
        assert events_of(run, ContextBuilt)[1].messages[-1] == Message.user_text(REWRITE)
    assert events_of(run, RunFinished)[0].grounded is grounded
    assert run.answer == responses[-1]


@pytest.mark.parametrize(
    ("loop", "status"),
    [(LoopConfig(max_turns=1), "max_turns"), (LoopConfig(token_budget=1), "token_budget")],
)
async def test_limits_stop_retry(loop, status):
    run = await harness(["No citation."], HybridRetriever([POLICY]), loop=loop).run(QUESTION)
    assert (run.status, run.turns) == (status, 1)
    assert [e.action for e in events_of(run, AnswerChecked)] == ["retry"]
    assert events_of(run, RunFinished)[0].grounded is False


async def test_node_order_with_both_parts():
    run = await harness(["Uncited.", "Policy [1]."], HybridRetriever([POLICY]), voice=True).run(
        QUESTION
    )
    assert [e.node for e in events_of(run, NodeStarted)] == [
        "listen",
        "retrieve",
        "build_context",
        "call_model",
        "check_answer",
        "loop_control",
        "build_context",
        "call_model",
        "check_answer",
        "loop_control",
        "speak",
    ]
    assert [e.type for e in run.events[-2:]] == ["speech_spoken", "run_finished"]
    assert events_of(run, RunFinished)[0].spoken == "Policy."


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("top_k", 0),
        ("top_k", 51),
        ("keep", 0),
        ("keep", 21),
        ("min_score", -0.1),
        ("min_score", 1.1),
    ],
)
def test_search_bounds(field, value):
    with pytest.raises(ValidationError):
        RetrievalConfig.model_validate({field: value})
