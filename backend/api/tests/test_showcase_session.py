"""Drive retrieval and speech through the public session protocol."""

import pytest
from harness.tests.anthropic_client import StandIn

from harness_builder.demo import get_preset, get_scenario
from src.protocol import SERVER_ADAPTER
from src.settings import Settings

from .test_live import REPLY, _live
from .test_live import _server as live_server
from .test_session import _answer, _connect, _error, _run, _server, _until_ended


@pytest.mark.parametrize(
    ("scenario_id", "checks", "status"),
    [
        ("refund-window", ["accepted"], "completed"),
        ("uncited-answer", ["retry", "accepted"], "completed"),
        ("not-in-handbook", [], "completed"),
        ("book-visit", [], "completed"),
        ("mumbled", [], "unclear_speech"),
    ],
)
def test_scripted_showcase_and_wire_size(scenario_id, checks, status):
    scenario = get_scenario(scenario_id)
    definition = get_preset(scenario.preset_id)
    with _server() as (client, _), _connect(client) as ws:
        ws.send_json(_run(scenario_id, definition.model_dump(mode="json")))
        total_bytes = 0
        events = []
        while True:
            text = ws.receive_text()
            message = SERVER_ADAPTER.validate_json(text)
            if message.type == "run_ended":
                assert message.outcome == "finished"
                break
            assert message.type == "event"
            total_bytes += len(text.encode())
            event = message.event
            events.append(event)
            if event.type == "permission_requested":
                _answer(ws, event.tool_use_id, True)
    assert total_bytes < Settings().max_run_bytes // 10
    assert [e.action for e in events if e.type == "answer_checked"] == checks
    assert events[-1].type == "run_finished" and events[-1].status == status
    if definition.retrieval.enabled:
        assert [e.embedder for e in events if e.type == "context_retrieved"] == ["local-hash"]
    if scenario.heard:
        assert [e.confidence for e in events if e.type == "speech_heard"] == [
            scenario.heard.confidence
        ]
        assert events[-1].spoken == events[-1].answer


def test_live_heard_and_retrieval():
    definition = get_preset("grounded-researcher").model_dump(mode="json")
    definition["retrieval"]["require_citations"] = False
    definition["voice"]["enabled"] = True
    fake = StandIn(REPLY)
    with live_server(fake) as client, _connect(client) as ws:
        ws.send_json(
            {
                **_live("What is the hardware warranty?", definition),
                "heard": {"confidence": 0.8, "duration_ms": 2300, "source": "deepgram"},
            }
        )
        events, _ = _until_ended(ws)
    (heard,) = [e for e in events if e["type"] == "speech_heard"]
    assert (heard["source"], heard["confidence"], heard["duration_ms"]) == ("deepgram", 0.8, 2300)
    (search,) = [e for e in events if e["type"] == "context_retrieved"]
    assert search["embedder"] == "local-hash" and search["passages"][0]["id"] == "hardware-warranty"
    assert events[-1]["spoken"] == "Five."
    assert len(fake.calls) == 1


@pytest.mark.parametrize(
    "message",
    [
        {**_run(), "heard": {"confidence": 1, "duration_ms": 10, "source": "typed"}},
        *[
            {
                **_live(),
                "heard": {"confidence": 1, "duration_ms": 10, "source": "browser"} | invalid,
            }
            for invalid in ({"source": "scripted"}, {"confidence": 1.1}, {"duration_ms": 120001})
        ],
    ],
)
def test_reject_invalid_heard(message):
    with _server() as (client, _), _connect(client) as ws:
        ws.send_json(message)
        _error(ws, "invalid_message")


def test_scripted_cache_is_seeded_afresh_for_each_run():
    definition = get_preset("cached-helpdesk").model_dump(mode="json")
    with _server() as (client, _), _connect(client) as ws:
        for scenario, cached in [
            ("cache-reworded", True),
            ("cache-lookalike", False),
            ("cache-lookalike", False),
        ]:
            ws.send_json(_run(scenario, definition))
            events, _ = _until_ended(ws)
            check = next(e for e in events if e["type"] == "cache_checked")
            assert events[-1]["cached"] is cached
            assert check["similarity"] == pytest.approx(0.969 if cached else 0.931, abs=0.005)


def test_coding_session_checks_the_edit_before_finishing():
    definition = get_preset("coding-agent").model_dump(mode="json")
    with _server() as (client, _), _connect(client) as ws:
        ws.send_json(_run("stops-too-early", definition))
        events = []
        while True:
            message = ws.receive_json()
            if message["type"] == "run_ended":
                assert message["outcome"] == "finished"
                break
            event = message["event"]
            events.append(event)
            if event["type"] == "permission_requested":
                _answer(ws, event["tool_use_id"], True)
    assert events[1]["type"] == "instructions_loaded"
    assert events[1]["files"][0]["found"] is True
    assert [e["action"] for e in events if e["type"] == "finish_checked"] == [
        "sent_back",
        "accepted",
    ]
    assert events[-1]["finish_passed"] is True


def test_live_coding_context_reads_workspace_instructions():
    fake = StandIn(REPLY, REPLY)
    definition = get_preset("coding-agent").model_dump(mode="json")
    with live_server(fake) as client, _connect(client) as ws:
        ws.send_json(_live("What project am I working on?", definition))
        events, _ = _until_ended(ws)
        ws.send_json(_live("What did I just ask?", definition))
        _until_ended(ws)
    assert events[1]["type"] == "instructions_loaded" and events[1]["files"][0]["found"]
    context = next(e for e in events if e["type"] == "context_built")
    assert "Project instructions from AGENTS.md:\nRead the current file" in context["system_prompt"]
    assert fake.calls[0]["system"] == context["system_prompt"]
    assert fake.calls[1]["messages"][1] == {
        "role": "assistant",
        "content": [{"type": "text", "text": "Five."}],
    }
