"""Child streams use the session's permission channel and live limits."""

import pytest
from harness.tests.anthropic_client import StandIn, message, tool

from harness_builder.demo import get_preset

from .test_live import _live
from .test_live import _server as live_server
from .test_session import _answer, _connect, _receive, _run, _server, _until_ended


@pytest.mark.parametrize("approve", [True, False])
def test_nested_permission_over_socket(approve):
    definition = get_preset("lead-with-sub-agents").model_dump(mode="json")
    definition["permissions"]["rules"].append({"tool": "read_file", "decision": "ask"})
    with _server() as (client, _), _connect(client) as ws:
        ws.send_json(_run("delegate-log-count", definition))
        while True:
            frame = _receive(ws)
            assert frame["type"] == "event"
            wrapper = frame["event"]
            if (
                wrapper["type"] == "agent_event"
                and wrapper["event"]["type"] == "permission_requested"
            ):
                assert wrapper["tool_use_id"] == "t1" and wrapper["agent"] == "explorer"
                assert wrapper["event"]["tool_use_id"] == "e1"
                _answer(ws, "e1", approve)
                break
        events, ended = _until_ended(ws)
    child = [e["event"] for e in events if e["type"] == "agent_event"]
    verdict = next(e for e in child if e["type"] == "permission_decided")
    assert verdict["source"] == "user" and verdict["decision"] == ("allow" if approve else "deny")
    assert any(e["type"] == "tool_finished" for e in child) == approve
    assert child[-1]["type"] == "run_finished" and events[-1]["status"] == "completed"
    assert ("could not read" in child[-1]["answer"]) != approve
    # The lead answers from what the explorer reported, not from a fixed line.
    assert events[-1]["answer"] == (
        "14 of 200 requests failed, all with status 500."
        if approve
        else "I cannot count the failed requests: the explorer could not read logs/server.log."
    )
    assert ended["run_id"] == child[-1]["run_id"]


def test_live_turn_limit_caps_each_agent():
    definition = get_preset("lead-with-sub-agents").model_dump(mode="json")
    request_child = message(tool("delegate", agent="checker", task="Run tests."), reason="tool_use")
    use_tool = message(tool("run_tests"), reason="tool_use")
    with (
        live_server(StandIn(request_child, use_tool), live_max_turns=1) as client,
        _connect(client) as ws,
    ):
        ws.send_json(_live("Check the tests.", definition))
        events, _ = _until_ended(ws)
    child = next(e["definition"] for e in events if e["type"] == "agent_started")
    assert child["loop"]["max_turns"] == 1
    assert next(e["status"] for e in events if e["type"] == "agent_finished") == "max_turns"
    assert events[-1]["status"] == "max_turns"
