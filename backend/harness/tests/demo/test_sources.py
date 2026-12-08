"""Service tools use real workspace state and the original demo retains its trace."""

import json
from pathlib import Path

import pytest

from harness_builder import EVENT_ADAPTER, ContextBuilt, ModelRequest, ToolError, prefix_report
from harness_builder.demo import (
    DEMO_SKILLS,
    DEMO_TOOL_SPECS,
    DemoWorkspace,
    demo_skills,
    demo_tools,
    run_scenario,
)

from .test_tools import _run


def extend_legacy_events(events):
    """Fill only fields introduced after these fixture traces were recorded."""
    previous = current = None
    specs = {spec.name: spec for spec in DEMO_TOOL_SPECS}
    for event in events:
        if event["type"] == "context_built":
            for tool in event["tools"]:
                tool["read_only"] = specs[tool["name"]].read_only
            context = ContextBuilt.model_validate(event)
            previous, current = (
                current,
                ModelRequest(
                    system=context.system_prompt,
                    tools=context.tools,
                    messages=context.messages,
                    max_output_tokens=1024,
                ),
            )
        elif event["type"] in {"model_called", "model_failed"}:
            assert current is not None
            event["prefix"] = prefix_report(previous, current).model_dump()
        elif event["type"] == "tool_finished":
            event["reused"] = False
        elif event["type"] == "run_finished":
            event.update(grounded=None, spoken=None, cached=False, plan=[], finish_passed=None)
    return events


def original_scripted_events():
    """Read the trace captured before source metadata was added."""
    previous = json.loads((Path(__file__).parent / "fixtures" / "ask-for-secret.json").read_text())
    return [EVENT_ADAPTER.validate_python(event) for event in extend_legacy_events(previous)]


async def test_original_scripted_trace():
    run = await run_scenario("ask-for-secret", clock=lambda: 0.0, run_id_factory=lambda: "fixed")
    assert run.events == original_scripted_events()


def test_inventory():
    catalog = {s.name: s for s in DEMO_TOOL_SPECS}
    assert len(catalog) == 17
    assert demo_tools(DemoWorkspace()).specs(list(catalog)) == list(DEMO_TOOL_SPECS)
    assert [s.name for s in catalog.values() if s.kind == "api" and s.source == "clinic-api"] == [
        "find_slots",
        "book_appointment",
        "get_appointment",
        "cancel_appointment",
    ]
    assert [s.name for s in catalog.values() if s.kind == "mcp" and s.source == "crm"] == [
        "mcp__crm__lookup_customer",
        "mcp__crm__recent_visits",
        "mcp__crm__add_note",
    ]
    assert demo_skills() == DEMO_SKILLS
    assert [s.name for s in DEMO_SKILLS] == ["booking-calls", "cite-sources", "plain-speech"]
    assert all(100 <= len(skill.instructions.split()) <= 250 for skill in DEMO_SKILLS)


async def test_crm_and_clinic_share_only_their_workspace():
    workspace = DemoWorkspace()
    tools, fresh = demo_tools(workspace), demo_tools(DemoWorkspace())
    lookup = "mcp__crm__lookup_customer"
    customers = [json.loads(await _run(tools, lookup, phone=f"555-010{i}")) for i in range(1, 4)]
    assert len({item["name"] for item in customers}) == 3
    customer = customers[0]["customer_id"]
    assert json.loads(await _run(tools, "mcp__crm__recent_visits", customer_id=customer))
    await _run(tools, "mcp__crm__add_note", customer_id=customer, text="Prefers mornings.")
    assert json.loads(await _run(demo_tools(workspace), lookup, phone="555-0101"))["notes"] == [
        "Prefers mornings."
    ]
    assert json.loads(await _run(fresh, lookup, phone="555-0101"))["notes"] == []
    for name, args in [
        (lookup, {"phone": "555-0199"}),
        ("mcp__crm__recent_visits", {"customer_id": "xx"}),
        ("mcp__crm__add_note", {"customer_id": "xx", "text": "note"}),
    ]:
        with pytest.raises(ToolError, match="Unknown customer"):
            await _run(tools, name, **args)

    async def slots(registry, day):
        status, body = (await _run(registry, "find_slots", day=day)).splitlines()
        assert status == "HTTP 200"
        return json.loads(body)["slots"]

    for day in ["mon", "tue", "wed", "thu", "fri"]:
        assert 2 <= len(await slots(tools, day)) <= 3
    time = (await slots(tools, "mon"))[0]
    booking = {"day": "mon", "time": time, "customer_id": customer, "reason": "Follow up"}
    status, response = (await _run(tools, "book_appointment", **booking)).splitlines()
    assert status == "HTTP 201"
    identifier = json.loads(response)["appointment_id"]
    tools = demo_tools(workspace)
    assert (
        await _run(tools, "get_appointment", appointment_id=identifier) == f"HTTP 200\n{response}"
    )
    assert time not in await slots(tools, "mon") and time in await slots(fresh, "mon")
    for overrides, code in [
        ({}, 409),
        ({"customer_id": "xx"}, 404),
        ({"day": "sat"}, 422),
        ({"time": "26:00"}, 422),
    ]:
        with pytest.raises(ToolError, match=f"^HTTP {code}"):
            await _run(tools, "book_appointment", **{**booking, **overrides})
    assert await _run(tools, "cancel_appointment", appointment_id=identifier) == "HTTP 204"
    assert time in await slots(tools, "mon")
    for registry in (tools, fresh):
        for name in ("get_appointment", "cancel_appointment"):
            with pytest.raises(ToolError, match=r"^HTTP 404"):
                await _run(registry, name, appointment_id=identifier)
