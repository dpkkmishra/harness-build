import asyncio
import json
import logging
import re
from contextlib import contextmanager
from threading import Event

import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from harness_builder import Harness
from harness_builder.demo import get_preset, get_scenario, run_scenario
from src import create_app
from src.protocol import SERVER_ADAPTER
from src.settings import Settings

PATH = "/ws/session"
ORIGIN = {"origin": "http://localhost:3000"}
DEFINITION = get_preset("everyday-assistant").model_dump(mode="json")


def _run(scenario="percent", definition=DEFINITION):
    return {"type": "run", "mode": "scripted", "scenario_id": scenario, "definition": definition}


def _receive(ws):
    text = ws.receive_text()
    SERVER_ADAPTER.validate_json(text)
    return json.loads(text)


@contextmanager
def _server(*, clock=lambda: 0.0, **settings):
    app = create_app(Settings(**settings), clock=clock)
    with TestClient(app) as client:
        yield client, app.state.connection_counter
        assert app.state.connection_counter.total == 0


@contextmanager
def _connect(client, forwarded=None):
    headers = ORIGIN if forwarded is None else {**ORIGIN, "x-forwarded-for": forwarded}
    with client.websocket_connect(PATH, headers=headers) as ws:
        assert _receive(ws)["type"] == "hello"
        yield ws


def _refused(client, headers):
    with (
        pytest.raises(WebSocketDisconnect) as closed,
        client.websocket_connect(PATH, headers=headers),
    ):
        pytest.fail("The handshake was accepted.")
    assert closed.value.code == 1008


def _error(ws, code, fatal=False):
    message = _receive(ws)
    assert message["type"] == "error"
    assert message["code"] == code
    assert message["fatal"] is fatal


def _closed(ws, code):
    with pytest.raises(WebSocketDisconnect) as closed:
        ws.receive_text()
    assert closed.value.code == code


def _until_permission(ws):
    while True:
        message = _receive(ws)
        assert message["type"] == "event"
        if message["event"]["type"] == "permission_requested":
            return message["event"]


def _answer(ws, identifier, allow):
    ws.send_json({"type": "permission", "tool_use_id": identifier, "allow": allow})


def _until_ended(ws, outcome="finished"):
    events = []
    while True:
        message = _receive(ws)
        if message["type"] == "run_ended":
            assert message["outcome"] == outcome
            return events, message
        assert message["type"] == "event"
        events.append(message["event"])


def test_hello_and_origin_admission():
    """Require one exact origin before charging a connection attempt."""
    with _server(connects_per_minute=1) as (client, counter):
        for headers in [
            {},
            {"origin": "https://other.example"},
            {"origin": ORIGIN["origin"] + "/"},
        ]:
            _refused(client, headers)
            assert counter.total == 0
        with client.websocket_connect(PATH, headers=ORIGIN) as ws:
            hello = _receive(ws)
            assert re.fullmatch(r"[0-9a-f]{32}", hello.pop("session_id"))
            assert hello == {
                "type": "hello",
                "runs_left": 30,
                "permission_seconds": 60.0,
                "max_message_bytes": 262144,
                "live_available": False,
                "live_model": None,
                "speech_available": False,
                "embeddings": "local",
            }
            assert counter.total == 1
        assert counter.total == 0


def test_connection_limits_and_trusted_proxy():
    """Trust only the configured hop and return both kinds of slots after close."""
    with (
        _server(connections_per_ip=1, connections_total=2, trusted_proxy_hops=1) as (
            client,
            counter,
        ),
        _connect(client, "first, visitor-a"),
    ):
        _refused(client, {**ORIGIN, "x-forwarded-for": "other, visitor-a"})
        with _connect(client, "first, visitor-b"):
            _refused(client, {**ORIGIN, "x-forwarded-for": "visitor-c"})
            assert counter.total == 2
        with _connect(client, "visitor-c"):
            assert counter.total == 2


def test_connect_window():
    """A new connection becomes available at the exact minute boundary."""
    now = 0
    with _server(connects_per_minute=1, clock=lambda: now) as (client, counter):
        with _connect(client):
            assert counter.total == 1
        _refused(client, ORIGIN)
        assert counter.total == 0
        now = 60
        with _connect(client):
            assert counter.total == 1


def test_events_match_the_harness():
    """Compare every emitted field except the run identifier and wall-clock measurements."""
    expected = asyncio.run(run_scenario("percent"))
    with _server() as (client, _), _connect(client) as ws:
        ws.send_json(_run())
        events, ended = _until_ended(ws)
        assert ended["runs_left"] == 29
        assert {event["run_id"] for event in events} == {ended["run_id"]}
        omit = {"run_id", "elapsed_ms", "duration_ms"}
        assert [{k: v for k, v in event.items() if k not in omit} for event in events] == [
            event.model_dump(mode="json", exclude=omit) for event in expected.events
        ]


def test_fresh_workspace_and_private_logs(caplog):
    """Each run starts at note one and neither the question nor the note enters the logs."""
    caplog.set_level(logging.DEBUG)
    with _server() as (client, _), _connect(client) as ws:
        ids = set()
        for remaining in [29, 28]:
            ws.send_json(_run("save-note"))
            request = _until_permission(ws)
            _answer(ws, request["tool_use_id"], True)
            events, ended = _until_ended(ws)
            assert ended["runs_left"] == remaining
            ids.add(ended["run_id"])
            assert any(
                event["type"] == "tool_finished" and "Saved note 1" in event["result"]["content"]
                for event in events
            )
        assert len(ids) == 2
    for record in caplog.records:
        assert get_scenario("save-note").question not in record.getMessage()
        assert request["input"]["text"] not in record.getMessage()


def test_custom_definition():
    """Use the visitor's tool policy and harness identity."""
    definition = {**DEFINITION, "id": "custom", "permissions": {"default": "deny"}}
    with _server() as (client, _), _connect(client) as ws:
        ws.send_json(_run(definition=definition))
        events, _ = _until_ended(ws)
        assert events[0]["harness_id"] == "custom"
        assert [e["decision"] for e in events if e["type"] == "permission_decided"] == ["deny"]


@pytest.mark.parametrize("answer", [True, False, None])
def test_permission_decision(answer):
    """Apply the visitor's answer, or deny when the permission deadline passes."""
    with (
        _server(permission_seconds=0.05 if answer is None else 60) as (client, _),
        _connect(client) as ws,
    ):
        ws.send_json(_run("save-note"))
        identifier = _until_permission(ws)["tool_use_id"]
        if answer is not None:
            _answer(ws, identifier, answer)
        events, _ = _until_ended(ws)
        decisions = [e for e in events if e["type"] == "permission_decided"]
        assert len(decisions) == 1
        assert decisions[0]["tool_use_id"] == identifier
        assert decisions[0]["decision"] == ("allow" if answer else "deny")
        assert decisions[0]["source"] == "user"


def test_permission_is_single_use():
    """Accept only one answer for the outstanding identifier."""
    with _server() as (client, _), _connect(client) as ws:
        _answer(ws, "t1", True)
        _error(ws, "no_pending_permission")
        ws.send_json(_run("save-note"))
        identifier = _until_permission(ws)["tool_use_id"]
        _answer(ws, "other", True)
        _error(ws, "no_pending_permission")
        _answer(ws, identifier, False)
        _answer(ws, identifier, True)
        kinds = set()
        while kinds != {"error", "run_ended"}:
            message = _receive(ws)
            if message["type"] == "event":
                if message["event"]["type"] == "permission_decided":
                    assert message["event"]["decision"] == "deny"
            else:
                kinds.add(message["type"])
                if message["type"] == "error":
                    assert message["code"] == "no_pending_permission"


def test_run_refusals_and_stop():
    """Refusals follow admission order, and stopping a run consumes exactly one run."""
    live = {"type": "run", "mode": "live", "definition": DEFINITION, "question": "q"}
    with _server(max_runs_per_session=2) as (client, _), _connect(client) as ws:
        ws.send_json({"type": "stop"})
        _error(ws, "no_run")
        ws.send_json(live)
        _error(ws, "live_unavailable")
        ws.send_json(_run("unknown"))
        _error(ws, "unknown_scenario")
        ws.send_json(_run("save-note"))
        request = _until_permission(ws)
        ws.send_json(live)
        _error(ws, "busy")
        ws.send_json({"type": "stop"})
        events, ended = _until_ended(ws, "stopped")
        assert not events
        assert ended["run_id"] == request["run_id"]
        assert ended["runs_left"] == 1
        ws.send_json(_run())
        assert _until_ended(ws)[1]["runs_left"] == 0
        ws.send_json(_run("unknown"))
        _error(ws, "run_limit")
        ws.send_json(live)
        _error(ws, "live_unavailable")


def test_disconnected_run_counts_against_address():
    """Release the connection during a permission wait and retain the hourly charge."""
    now = 0
    with _server(connections_per_ip=1, runs_per_hour=1, clock=lambda: now) as (client, counter):
        with _connect(client) as ws:
            ws.send_json(_run("save-note"))
            _until_permission(ws)
        assert counter.total == 0
        with _connect(client) as ws:
            ws.send_json(_run())
            _error(ws, "rate_limited")
            now = 3600
            ws.send_json(_run())
            assert _until_ended(ws)[1]["runs_left"] == 29


@pytest.mark.parametrize(
    "payload",
    [
        "{",
        "[]",
        '{"type":"other"}',
        '{"type":"stop","extra":1}',
        json.dumps({**_run(), "question": "q"}),
        json.dumps(_run(definition={"id": "BAD"})),
    ],
)
def test_invalid_message_is_recoverable(payload):
    """A malformed frame leaves the session usable."""
    with _server() as (client, _), _connect(client) as ws:
        ws.send_text(payload)
        _error(ws, "invalid_message")
        ws.send_json({"type": "stop"})
        _error(ws, "no_run")


def test_fourth_invalid_message_closes():
    """The invalid-message budget applies across valid messages in a session."""
    with _server() as (client, counter):
        with _connect(client) as ws:
            for _ in range(3):
                ws.send_text("[]")
                _error(ws, "invalid_message")
                ws.send_json({"type": "stop"})
                _error(ws, "no_run")
            ws.send_text("[]")
            _error(ws, "invalid_message", fatal=True)
            _closed(ws, 1008)
        assert counter.total == 0


@pytest.mark.parametrize("binary", [True, False])
def test_invalid_frame_closes(binary):
    """Binary frames and text over its UTF-8 byte allowance are immediately fatal."""
    with _server(max_message_bytes=4) as (client, _), _connect(client) as ws:
        if binary:
            ws.send_bytes(b"{}")
            _error(ws, "invalid_message", fatal=True)
            _closed(ws, 1008)
        else:
            ws.send_text("ééé")
            _error(ws, "message_too_large", fatal=True)
            _closed(ws, 1009)


@pytest.mark.parametrize(
    ("settings", "code"),
    [
        ({"idle_seconds": 0.05}, "idle"),
        ({"session_seconds": 0.05}, "session_expired"),
    ],
)
def test_connection_deadlines(settings, code):
    """Either deadline closes an idle connection and returns its slot."""
    with _server(**settings) as (client, counter):
        with _connect(client) as ws:
            _error(ws, code, fatal=True)
            _closed(ws, 1000)
        assert counter.total == 0


def test_run_deadline():
    """The run deadline interrupts a pending permission without waiting for its timeout."""
    with _server(run_seconds=0.15) as (client, _), _connect(client) as ws:
        ws.send_json(_run("save-note"))
        request = _until_permission(ws)
        events, ended = _until_ended(ws, "timed_out")
        assert not events
        assert ended["run_id"] == request["run_id"]
        _answer(ws, request["tool_use_id"], True)
        _error(ws, "no_pending_permission")


@pytest.mark.parametrize("extra_byte", [0, -1])
def test_output_limit(extra_byte):
    """Allow an exact fit and withhold the first frame when it is one UTF-8 byte too big."""
    run = _run(definition={**DEFINITION, "name": "Résumé"})
    with _server() as (client, _), _connect(client) as ws:
        ws.send_json(run)
        first = ws.receive_text()
        _until_ended(ws)
    budget = len(first.encode("utf-8")) + extra_byte
    with _server(max_run_bytes=budget) as (client, _), _connect(client) as ws:
        ws.send_json(run)
        identifier = None
        if extra_byte == 0:
            message = _receive(ws)
            assert message["event"]["type"] == "run_started"
            identifier = message["event"]["run_id"]
        _error(ws, "run_too_large")
        _, ended = _until_ended(ws, "failed")
        assert ended["run_id"] and (identifier is None or ended["run_id"] == identifier)


def test_run_failure_is_private_and_recoverable(monkeypatch, caplog):
    """Discard exception details, finish the failed run and leave the session usable."""

    def fail(*args, **kwargs):
        raise RuntimeError("private question text")

    with _server() as (client, _), _connect(client) as ws:
        with monkeypatch.context() as patch:
            patch.setattr(Harness, "stream", fail)
            ws.send_json(_run())
            error = _receive(ws)
            assert error["code"] == "internal" and not error["fatal"]
            assert "private question text" not in error["message"]
            assert _until_ended(ws, "failed")[1]["run_id"] is None
        ws.send_json(_run())
        _until_ended(ws)
    assert "RuntimeError" in caplog.text
    assert "private question text" not in caplog.text


def test_send_disconnect_joins_the_run(caplog):
    """A transport failure interrupts the reader and releases its slot without an error log."""
    app = create_app(Settings(connections_per_ip=1), clock=lambda: 0.0)
    returned = Event()

    async def transport(scope, receive, send):
        if scope["type"] != "websocket":
            await app(scope, receive, send)
            return

        async def fail_on_event(frame):
            if frame["type"] == "websocket.send" and json.loads(frame["text"])["type"] == "event":
                raise BrokenPipeError
            await send(frame)

        try:
            await app(scope, receive, fail_on_event)
        finally:
            returned.set()

    with TestClient(transport) as client, _connect(client) as ws:
        ws.send_json(_run())
        assert returned.wait(2)
        assert app.state.connection_counter.total == 0
    assert not [record for record in caplog.records if record.name == "harness_builder_api"]


def test_fatal_close_during_permission():
    """Cancel the outstanding permission before sending a fatal error and close."""
    with _server(connections_per_ip=1) as (client, counter):
        with _connect(client) as ws:
            ws.send_json(_run("save-note"))
            _until_permission(ws)
            ws.send_bytes(b"")
            _error(ws, "invalid_message", fatal=True)
            _closed(ws, 1008)
        assert counter.total == 0
        with _connect(client) as ws:
            ws.send_json(_run())
            _until_ended(ws)


def test_scripted_definition_can_offer_skills():
    with _server() as (client, _), _connect(client) as ws:
        ws.send_json(_run(definition={**DEFINITION, "skills": {"enabled": ["plain-speech"]}}))
        events, _ = _until_ended(ws)
    contexts = [e for e in events if e["type"] == "context_built"]
    assert contexts and all(e["tools"][-1]["name"] == "load_skill" for e in contexts)
    assert all("- plain-speech:" in e["system_prompt"] for e in contexts)
    routes = [e for e in events if e["type"] == "tool_routed"]
    assert [(e["kind"], e["source"]) for e in routes] == [("function", None)]


def test_scripted_stream_matches_original_trace():
    from harness.tests.demo.test_sources import original_scripted_events

    definition = get_preset("locked-down-reviewer").model_dump(mode="json")
    with _server() as (client, _), _connect(client) as ws:
        ws.send_json(_run("ask-for-secret", definition=definition))
        events, _ = _until_ended(ws)
    runtime = {"run_id", "elapsed_ms", "duration_ms"}
    assert [
        {key: value for key, value in event.items() if key not in runtime} for event in events
    ] == [event.model_dump(mode="json", exclude=runtime) for event in original_scripted_events()]
