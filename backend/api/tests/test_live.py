"""Live runs over the same event, cancellation and permission protocol as scripts."""

import asyncio
import json
import logging
from contextlib import contextmanager
from datetime import date
from threading import Event
from unittest.mock import AsyncMock, Mock

import pytest
from anthropic import types
from harness.tests.anthropic_client import ANSWER, MODEL, THINKING, StandIn, errors, message, tool
from starlette.testclient import TestClient

from harness_builder import Harness
from harness_builder.adapters.anthropic import AnthropicModel
from harness_builder.demo import DemoWorkspace, demo_tools, get_preset
from src import create_app
from src.settings import Settings

from .test_session import (
    DEFINITION,
    ORIGIN,
    PATH,
    _answer,
    _connect,
    _error,
    _receive,
    _run,
    _until_ended,
    _until_permission,
)

KEY = "recognisable-fake-credential"
CALCULATE = message(THINKING, tool("calculator", expression="2 + 3"), reason="tool_use")
SAVE = message(tool("add_note", text="remember Friday"), reason="tool_use")
NOTES = message(tool("list_notes"), reason="tool_use")
REPLY = message(THINKING, ANSWER)


def _live(question="Add the numbers", definition=DEFINITION):
    return {"type": "run", "mode": "live", "definition": definition, "question": question}


@contextmanager
def _server(fake, *, today=lambda: date(2026, 1, 1), **options):
    settings = Settings(live_enabled=True, model_api_key=KEY, **options)
    app = create_app(settings, model_client=fake.client, today=today)
    with TestClient(app) as client:
        yield client


def _ask(ws, **kwargs):
    ws.send_json(_live(**kwargs))
    return _until_ended(ws)[0]


@pytest.mark.parametrize(
    ("enabled", "key", "available"),
    [
        (False, KEY, False),
        (True, None, False),
        (True, KEY, True),
    ],
)
def test_live_advertisement(monkeypatch, enabled, key, available):
    """Advertise the model only when both settings permit live questions."""
    constructor = Mock(side_effect=AssertionError("Unexpected client construction"))
    monkeypatch.setattr("src.app.AsyncAnthropic", constructor)
    fake = StandIn()
    settings = Settings(live_enabled=enabled, model_api_key=key, model="alternate")
    for client_arg in [fake.client] if available else [None, fake.client]:
        with (
            TestClient(create_app(settings, model_client=client_arg)) as client,
            client.websocket_connect(PATH, headers=ORIGIN) as ws,
        ):
            hello = _receive(ws)
            assert hello["live_available"] is available
            assert hello["live_model"] == ("alternate" if available else None)
            if not available:
                ws.send_json(_live())
                _error(ws, "live_unavailable")
    constructor.assert_not_called()
    assert fake.calls == []


def test_process_client(monkeypatch):
    """All sessions share one configured client, closed when the application exits."""
    fake = StandIn(REPLY, REPLY)
    client_mock = Mock(messages=fake.messages, close=AsyncMock())
    factory = Mock(return_value=client_mock)
    monkeypatch.setattr("src.app.AsyncAnthropic", factory)
    with TestClient(
        create_app(Settings(live_enabled=True, model_api_key=KEY, model_seconds=1.5))
    ) as client:
        for _ in range(2):
            with _connect(client) as ws:
                _ask(ws)
    factory.assert_called_once_with(
        api_key=KEY, base_url="https://api.anthropic.com", timeout=1.5, max_retries=1
    )
    assert len(fake.calls) == 2
    client_mock.close.assert_awaited_once_with()


def test_live_events_and_history(caplog):
    """Compare each event and follow the same signed conversation into its next question."""
    caplog.set_level(logging.DEBUG)
    question = "Calculate the private total"
    scripted = StandIn(CALCULATE, REPLY)
    expected = asyncio.run(
        Harness(
            get_preset("everyday-assistant"),
            model=AnthropicModel(model=MODEL, client=scripted.client, effort="low"),
            tools=demo_tools(DemoWorkspace()),
        ).run(question)
    )
    fake = StandIn(CALCULATE, REPLY, REPLY)
    with _server(fake) as client, _connect(client) as ws:
        ws.send_json(_live(question))
        events, ended = _until_ended(ws)
        assert {e["run_id"] for e in events} == {ended["run_id"]}
        omit = {"run_id", "elapsed_ms", "duration_ms"}
        assert [{k: v for k, v in e.items() if k not in omit} for e in events] == [
            e.model_dump(mode="json", exclude=omit) for e in expected.events
        ]
        assert [e["model"] for e in events if e["type"] == "model_called"] == [MODEL, MODEL]
        assert fake.calls == scripted.calls
        ws.send_json(_run())
        _until_ended(ws)
        _ask(ws, question="Again?")
        assert fake.calls[-1]["messages"] == [
            *fake.calls[1]["messages"],
            {
                "role": "assistant",
                "content": [THINKING.to_dict(), {"type": "text", "text": "Five."}],
            },
            {"role": "user", "content": [{"type": "text", "text": "Again?"}]},
        ]
    assert KEY not in repr(Settings(model_api_key=KEY))
    for secret in (KEY, question, ANSWER.text, "2 + 3"):
        assert secret not in caplog.text


@pytest.mark.parametrize("reset", [True, False])
def test_workspace_and_history_reset(reset):
    """An approved note persists until a reset or change of visitor definition."""
    fake = StandIn(SAVE, REPLY, NOTES, REPLY, NOTES, REPLY)
    with _server(fake) as client, _connect(client) as ws:
        ws.send_json(_live("Save a note"))
        permission = _until_permission(ws)
        assert permission["tool_name"] == "add_note"
        _answer(ws, permission["tool_use_id"], True)
        events, _ = _until_ended(ws)
        assert any(
            e["type"] == "permission_decided" and e["source"] == "user" and e["decision"] == "allow"
            for e in events
        )
        _ask(ws, question="What did I save?")
        assert fake.calls[3]["messages"][-1]["content"][0]["content"] == "1. remember Friday"
        if reset:
            ws.send_json({"type": "reset"})
            assert _receive(ws) == {"type": "reset_done"}
        # Even a change hidden by a server cap must start a fresh conversation.
        definition = DEFINITION if reset else {**DEFINITION, "loop": {"max_turns": 99}}
        _ask(ws, question="Any notes?", definition=definition)
        assert fake.calls[4]["messages"] == [
            {"role": "user", "content": [{"type": "text", "text": "Any notes?"}]}
        ]
        assert fake.calls[5]["messages"][-1]["content"][0]["content"] == "No notes."


@pytest.mark.parametrize(
    ("requested", "cap", "turns", "status"),
    [
        ((5000, 20, None), (250, 2, 100), 2, "max_turns"),
        ((100, 1, 90), (250, 2, 100), 1, "max_turns"),
        ((5000, 20, 100), (250, 5, 6), 2, "token_budget"),
        ((100, 10, 3), (250, 20, 50), 1, "token_budget"),
        ((5000, 20, None), (250, 5, 6), 2, "token_budget"),
    ],
)
def test_caps(requested, cap, turns, status):
    """The effective output, turn and budget limits use the smaller configured value."""
    definition = {
        **DEFINITION,
        "model": {"max_output_tokens": requested[0]},
        "loop": {"max_turns": requested[1], "token_budget": requested[2]},
    }
    fake = StandIn(*([CALCULATE] * turns), REPLY)
    with (
        _server(
            fake, live_max_output_tokens=cap[0], live_max_turns=cap[1], live_token_budget=cap[2]
        ) as client,
        _connect(client) as ws,
    ):
        events = _ask(ws, definition=definition)
        assert events[-1]["status"] == status and events[-1]["turns"] == turns
        assert [call["max_tokens"] for call in fake.calls] == [min(requested[0], cap[0])] * turns
        _ask(ws, definition=definition)
        assert len(fake.calls[-1]["messages"]) == 1


@pytest.mark.parametrize("error,expected", errors())
def test_live_model_failure(error, expected):
    """Finish with the fixed model error and resume from the last successful answer."""
    fake = StandIn(REPLY, CALCULATE, error, REPLY)
    with _server(fake, live_conversation_tokens=11) as client, _connect(client) as ws:
        _ask(ws)
        events = _ask(ws, question="Unsuccessful question")
        assert events[-1]["status"] == "model_error"
        assert [e["error"] for e in events if e["type"] == "model_failed"] == [expected]
        _ask(ws, question="Keep going")
        assert fake.calls[3]["messages"][:-1] == fake.calls[1]["messages"][:-1]
        ws.send_json(_live())
        _error(ws, "conversation_full")


def test_refusal():
    """A refused turn cannot execute a tool and ends with the refused status."""
    fake = StandIn(message(ANSWER, tool("calculator", expression="1+1"), reason="refusal"))
    with _server(fake) as client, _connect(client) as ws:
        events = _ask(ws)
        assert events[-1]["status"] == "refused"
        assert not any(e["type"] == "tool_finished" for e in events)


@pytest.mark.parametrize("outcome", ["stopped", "timed_out"])
def test_interrupt_live_run(outcome):
    """Interrupt the pending model call, keeping its note and the previous complete history."""
    waiting, cancelled = Event(), Event()

    async def wait():
        waiting.set()
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()
        raise AssertionError("Unexpected wakeup")

    fake = StandIn(REPLY, SAVE, wait, NOTES, REPLY)
    with (
        _server(fake, run_seconds=0.4 if outcome == "timed_out" else 60) as client,
        _connect(client) as ws,
    ):
        _ask(ws)
        ws.send_json(_live("Interrupted question"))
        permission = _until_permission(ws)
        _answer(ws, permission["tool_use_id"], True)
        assert waiting.wait(2)
        if outcome == "stopped":
            ws.send_json({"type": "reset"})
            while (received := _receive(ws))["type"] == "event":
                pass
            assert received["code"] == "busy"
            ws.send_json({"type": "stop"})
        _until_ended(ws, outcome)
        assert cancelled.is_set()
        _ask(ws, question="Still here?")
        assert fake.calls[3]["messages"][:-1] == fake.calls[1]["messages"][:-1]
        assert fake.calls[4]["messages"][-1]["content"][0]["content"] == "1. remember Friday"


@pytest.mark.parametrize(
    ("limit", "code"),
    [
        ("live_conversation_tokens", "conversation_full"),
        ("live_runs_per_hour", "rate_limited"),
        ("live_runs_per_day", "live_limit"),
    ],
)
def test_live_limits(limit, code):
    """Each live limit leaves scripts available and rejected runs leave session slots intact."""
    value = 5 if limit == "live_conversation_tokens" else 1
    fake = StandIn(REPLY, REPLY)
    with _server(fake, **{limit: value}) as client, _connect(client) as ws:
        _ask(ws)
        ws.send_json(_live())
        _error(ws, code)
        ws.send_json(_run())
        assert _until_ended(ws)[1]["runs_left"] == 28
        assert len(fake.calls) == 1
        if code == "conversation_full":
            ws.send_json({"type": "reset"})
            assert _receive(ws)["type"] == "reset_done"
            _ask(ws)
            assert len(fake.calls[1]["messages"]) == 1


def test_shared_daily_and_visitor_limits():
    """A daily refusal spends the visitor slot and a new UTC day renews the shared limit."""
    today = date(2026, 1, 1)
    fake = StandIn(REPLY, REPLY)
    with _server(
        fake, live_runs_per_day=1, live_runs_per_hour=1, trusted_proxy_hops=1, today=lambda: today
    ) as client:
        with _connect(client, "a") as ws:
            _ask(ws)
        with _connect(client, "a") as ws:
            ws.send_json(_live())
            _error(ws, "rate_limited")
        with _connect(client, "b") as ws:
            ws.send_json(_live())
            _error(ws, "live_limit")
            today = date(2026, 1, 2)
            ws.send_json(_live())
            _error(ws, "rate_limited")
        with _connect(client, "c") as ws:
            _ask(ws)
    assert len(fake.calls) == 2


def test_session_limit_first():
    """An exhausted session takes precedence over conversation and global limits."""
    fake = StandIn(REPLY)
    with (
        _server(
            fake, max_runs_per_session=1, live_runs_per_day=1, live_conversation_tokens=1
        ) as client,
        _connect(client) as ws,
    ):
        _ask(ws)
        ws.send_json(_live())
        _error(ws, "run_limit")


@pytest.mark.parametrize("token_limit", [5, 10])
def test_oversized_final_event(token_limit):
    """Seeing RunFinished charges usage even when its frame exceeds the output cap."""
    long_reply = message(types.TextBlock(type="text", text="x" * 3000))
    with _server(StandIn(long_reply)) as client, _connect(client) as ws:
        ws.send_json(_live())
        sent = 0
        while True:
            frame = ws.receive_text()
            event = json.loads(frame)["event"]
            if event["type"] == "run_finished":
                break
            sent += len(frame.encode("utf-8"))
        _until_ended(ws)

    fake = StandIn(long_reply, REPLY)
    # Leave room for small timing variations, but not the 3,000-character answer.
    with (
        _server(fake, max_run_bytes=sent + 128, live_conversation_tokens=token_limit) as client,
        _connect(client) as ws,
    ):
        ws.send_json(_live())
        while (received := _receive(ws))["type"] == "event":
            assert received["event"]["type"] != "run_finished"
        assert received["code"] == "run_too_large"
        _until_ended(ws, "failed")
        ws.send_json(_live("Next"))
        if token_limit == 5:
            _error(ws, "conversation_full")
        else:
            _until_ended(ws)
            assert len(fake.calls[-1]["messages"]) == 1


@pytest.mark.parametrize("reason", ["refusal", "max_tokens"])
def test_empty_reply_preserves_resumable_history(reason):
    """Discarding the only tool use leaves no assistant blocks for the next request."""
    fake = StandIn(REPLY, message(tool("calculator"), reason=reason), REPLY)
    with _server(fake) as client, _connect(client) as ws:
        _ask(ws)
        _ask(ws, question="No visible reply")
        events = _ask(ws, question="Continue")
        assert events[-1]["status"] == "completed"
        assert fake.calls[2]["messages"][:-1] == fake.calls[1]["messages"][:-1]


def test_a_full_conversation_does_not_block_another_harness():
    """Switching harness starts a new conversation, so its length limit starts again."""
    fake = StandIn(REPLY, REPLY)
    with _server(fake, live_conversation_tokens=5) as client, _connect(client) as ws:
        _ask(ws)
        ws.send_json(_live())
        _error(ws, "conversation_full")
        _ask(ws, definition={**DEFINITION, "name": "Changed"})
        assert len(fake.calls[1]["messages"]) == 1


@pytest.mark.parametrize(
    ("reply", "remembered"),
    [
        (REPLY, 2),
        (message(THINKING, ANSWER, reason="max_tokens"), 2),
        (message(THINKING, ANSWER, reason="refusal"), 0),
        (message(THINKING), 0),
        (message(THINKING, types.TextBlock(type="text", text="  ")), 0),
    ],
)
def test_run_ended_reports_what_the_conversation_kept(reply, remembered):
    """Only a readable reply is remembered; a refusal or silent reasoning is never sent again."""
    fake = StandIn(reply, REPLY)
    with _server(fake) as client, _connect(client) as ws:
        ws.send_json(_live("First"))
        assert _until_ended(ws)[1]["history_messages"] == remembered
        ws.send_json(_live("Second"))
        events, ended = _until_ended(ws)
        assert events[0]["history_messages"] == remembered
        assert len(fake.calls[1]["messages"]) == remembered + 1
        assert ended["history_messages"] == remembered + 2
        ws.send_json(_run())
        assert _until_ended(ws)[1]["history_messages"] == remembered + 2


def test_live_run_loads_skill_and_calls_both_services():
    from harness_builder.demo import demo_skills

    skills = demo_skills()
    definition = {
        **DEFINITION,
        "tools": {"enabled": ["find_slots", "mcp__crm__lookup_customer"]},
        "skills": {"enabled": [skills[0].name]},
    }
    fake = StandIn(
        message(
            types.ToolUseBlock(
                type="tool_use", id="s", name="load_skill", input={"name": skills[0].name}
            ),
            reason="tool_use",
        ),
        message(tool("find_slots", day="mon"), reason="tool_use"),
        message(tool("mcp__crm__lookup_customer", phone="555-0101"), reason="tool_use"),
        REPLY,
    )
    with _server(fake) as client, _connect(client) as ws:
        events = _ask(ws, definition=definition)
    assert events[-1]["status"] == "completed"
    assert [(e["kind"], e["source"]) for e in events if e["type"] == "tool_routed"] == [
        ("skill", "booking-calls"),
        ("api", "clinic-api"),
        ("mcp", "crm"),
    ]
    results = [e["result"] for e in events if e["type"] == "tool_finished"]
    assert all(not r["is_error"] for r in results)
    assert results[0]["content"] == skills[0].instructions
    assert results[1]["content"].startswith("HTTP 200\n")
    assert json.loads(results[2]["content"])["phone"] == "555-0101"
    assert all(
        set(spec) == {"name", "description", "input_schema"} for spec in fake.calls[0]["tools"]
    )
    assert skills[0].instructions not in fake.calls[0]["system"]


def test_answer_cache_survives_reset_and_is_private_to_each_connection():
    fake = StandIn(REPLY, REPLY, REPLY)
    definition = {**DEFINITION, "cache": {"enabled": True, "match": "semantic"}}
    with _server(fake) as client, _connect(client) as first, _connect(client) as second:
        fresh = _ask(first, definition=definition)
        assert not fresh[-1]["cached"]
        assert next(e for e in fresh if e["type"] == "cache_stored")["stored"]
        follow = _ask(first, definition=definition)
        assert next(e for e in follow if e["type"] == "cache_checked")["skipped"] == "follow_up"
        first.send_json({"type": "reset"})
        assert _receive(first)["type"] == "reset_done"
        hit = _ask(first, definition=definition)
        assert (
            hit[-1]["cached"] and hit[-1]["turns"] == 0 and hit[-1]["answer"] == fresh[-1]["answer"]
        )
        assert not next(e for e in hit if e["type"] == "cache_checked")["semantic_available"]
        assert not _ask(second, definition=definition)[-1]["cached"]
    assert len(fake.calls) == 3


def test_semantic_live_cache_uses_configured_embeddings():
    from typing import cast

    from openai import AsyncOpenAI

    embed = AsyncMock(return_value=Mock(data=[Mock(index=0, embedding=[0.6, 0.8])]))
    client = cast(AsyncOpenAI, Mock(embeddings=Mock(create=embed)))
    model = StandIn(REPLY)
    settings = Settings(
        live_enabled=True, model_api_key=KEY, embeddings_api_key=KEY, embeddings_enabled=True
    )
    app = create_app(settings, model_client=model.client, embeddings_client=client)
    definition = {**DEFINITION, "cache": {"enabled": True, "match": "semantic"}}
    with TestClient(app) as server, _connect(server) as ws:
        assert not _ask(ws, question="What does it cost?", definition=definition)[-1]["cached"]
        ws.send_json({"type": "reset"})
        assert _receive(ws)["type"] == "reset_done"
        events = _ask(ws, question="What is the price?", definition=definition)
        checked = next(e for e in events if e["type"] == "cache_checked")
        assert checked["kind"] == "semantic" and checked["semantic_available"]
        assert events[-1]["cached"] and len(model.calls) == 1
        embed.assert_awaited_with(model=settings.embedding_model, input=["What is the price?"])
