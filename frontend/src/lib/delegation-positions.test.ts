import { expect, it } from "vitest";
import type { HarnessEvent } from "@/generated/harness-builder";
import { event, preset, runs } from "@/test/recordings";
import { sectionForStation } from "./checks";
import {
  delegationPositions,
  permissionKey,
  permissionNotice,
} from "./delegation";
import { describe as describeEvent } from "./describe";
import { initialPlayback, interval, playback } from "./playback";
import { snapshot } from "./snapshot";

const key = "delegate-log-count";
const events = runs[key].events;
const start = event(key, "agent_started");
const finish = event(key, "agent_finished");

// The same delegation again under another call id, as a second `delegate` call
// in one question would record it.
function secondCall(id: string): HarnessEvent[] {
  return events
    .slice(start.seq, finish.seq + 1)
    .map((item, offset) =>
      "agent" in item
        ? { ...item, tool_use_id: id, seq: events.length + offset }
        : item,
    );
}

it("keeps a question asked inside a sub-agent apart from one with the same tool call id", () => {
  const main = permissionKey({ tool_use_id: "e1" });
  const nested = permissionKey({ tool_use_id: "e1", callerId: "t1" });
  expect(main).toBe("e1");
  expect(nested).not.toBe(main);
  expect(permissionKey({ tool_use_id: "e1", callerId: "t2" })).not.toBe(nested);
  expect(permissionKey({ tool_use_id: "t1", callerId: "e1" })).not.toBe(nested);
});

it("says which sub-agent asked and where the question sits in the caller's stream", () => {
  const asked = event(
    "delegate-log-count-asked",
    "agent_event",
    (wrapper) => wrapper.event.type === "permission_requested",
  );
  expect(permissionNotice(asked)).toMatchObject({
    type: "permission_requested",
    tool_use_id: "e1",
    tool_name: "read_file",
    agent: "explorer",
    callerId: "t1",
    outerSeq: asked.seq,
    seq: asked.event.seq,
  });
  expect(asked.seq).not.toBe(asked.event.seq);
  expect(permissionNotice(start)).toBeNull();
});

it("starts every delegation at turn 1 with its own steps and the caller's context at that moment", () => {
  const twice = [...events, ...secondCall("t9")];
  const positions = delegationPositions(twice, {});
  const first = positions.get(finish.seq);
  expect(first?.turn).toBe(2);
  const again = positions.get(events.length);
  expect(again).toMatchObject({ turn: 1, playhead: -1 });
  expect(again?.delegation.start.tool_use_id).toBe("t9");
  expect(again?.delegation).not.toBe(first?.delegation);
  expect(positions.get(events.length + 1)).toMatchObject({
    turn: 1,
    playhead: 0,
  });
  const last = positions.get(twice.length - 1);
  expect(last?.delegation.events).toHaveLength(finish.seq - start.seq - 1);
  expect(last?.delegation.indices[0]).toBe(events.length + 1);
  // 315 tokens when the lead first delegated, 388 by the end of the question.
  expect(first?.delegation.mainContext).toBe(315);
  expect(last?.delegation.mainContext).toBe(388);
  const view = snapshot(preset(key), twice, events.length + 1);
  expect(view.center).toBe("explorer · Turn 1");
  expect(view.rows.at(-1)?.heading).toBe("explorer · Turn 1");
});

it("leaves a step from another call out of the delegation in progress", () => {
  const stray = { ...event(key, "tool_routed"), seq: start.seq + 1 };
  const mixed = [
    ...events.slice(0, start.seq + 1),
    stray,
    ...events.slice(start.seq + 1),
  ];
  const positions = delegationPositions(mixed, {});
  expect(positions.get(start.seq)?.delegation.start).toBe(start);
  expect(positions.has(start.seq + 1)).toBe(false);
  expect(positions.get(start.seq + 2)?.playhead).toBe(0);
  const other = { ...finish, tool_use_id: "t9", seq: start.seq + 1 };
  const early = [
    ...events.slice(0, start.seq + 1),
    other,
    ...events.slice(start.seq + 1),
  ];
  expect(delegationPositions(early, {}).has(start.seq + 1)).toBe(false);
  expect(delegationPositions(early, {}).get(start.seq + 2)?.playhead).toBe(0);
});

it("tells a refusal the visitor gave inside a sub-agent from one that timed out", () => {
  const denied = "delegate-log-count-asked-denied";
  const recorded = runs[denied].events;
  const decided = event(
    denied,
    "agent_event",
    (wrapper) => wrapper.event.type === "permission_decided",
  );
  const viewWith = (answers: Record<string, boolean>) =>
    snapshot(preset(denied), recorded, decided.seq, answers);
  const sentence = (answers: Record<string, boolean>) =>
    viewWith(answers).rows.at(-1)?.sentence;
  const refused = {
    [permissionKey({ tool_use_id: "e1", callerId: "t1" })]: false,
  };
  expect(sentence({})).toBe("No answer in time, so it was refused.");
  expect(sentence(refused)).toBe("You refused it.");
  // The explorer's own loop on the canvas reads the same answer.
  expect(viewWith(refused).nested).toBe(true);
  expect(viewWith(refused).canvas.rows.at(-1)?.sentence).toBe(
    "You refused it.",
  );
  // An answer to the lead's own call with that id is not the explorer's.
  expect(sentence({ e1: false })).toBe("No answer in time, so it was refused.");
});

it("closes a question asked inside a sub-agent when its decision arrives", () => {
  const asked = "delegate-log-count-asked";
  const recorded = runs[asked].events;
  const request = event(
    asked,
    "agent_event",
    (wrapper) => wrapper.event.type === "permission_requested",
  );
  const waiting = snapshot(preset(asked), recorded, request.seq).transcript;
  expect(waiting.openPermission).toMatchObject({
    agent: "explorer",
    callerId: "t1",
    tool_use_id: "e1",
  });
  expect(waiting.permissions).toHaveLength(1);
  expect(waiting.permissions[0].decision).toBeNull();
  const decided = snapshot(preset(asked), recorded, request.seq + 1).transcript;
  expect(decided.openPermission).toBeNull();
  expect(decided.permissions).toHaveLength(1);
  expect(decided.permissions[0]).toMatchObject({
    request: { agent: "explorer", tool_use_id: "e1" },
    decision: { type: "permission_decided", decision: "allow", source: "user" },
  });
});

it("names the sub-agent on the caller's view of a nested step and marks its station when that step is selected", () => {
  const lead = preset(key);
  const inner = event(
    key,
    "agent_event",
    (wrapper) =>
      wrapper.event.type === "context_built" && wrapper.event.turn === 2,
  );
  const view = snapshot(lead, events, inner.seq);
  expect(describeEvent(inner)).toBe(
    "explorer: Built the context: 2,902 tokens.",
  );
  expect(view.sentence).toBe("explorer: Built the context: 2,902 tokens.");
  expect(view.canvas.sentence).toBe("Built the context: 2,902 tokens.");
  const selected = snapshot(lead, events, inner.seq, {}, null, undefined, {
    furthestStep: inner.seq,
    closedStep: null,
    selection: { index: inner.seq },
    mainLoop: true,
  });
  expect(selected.nested).toBe(false);
  expect(selected.canvas.selectedNode).toBe("sub_agent");
  expect(selected.child?.selectedNode).toBe("build_context");
});

it("hurries playback towards a question that is waiting inside a sub-agent", () => {
  const asked = "delegate-log-count-asked";
  const request = event(
    asked,
    "agent_event",
    (wrapper) => wrapper.event.type === "permission_requested",
  );
  const state = {
    ...initialPlayback,
    events: runs[asked].events,
    playhead: start.seq,
  };
  const usual = 480 / state.speed;
  expect(interval(state, "e1")).toBe(60);
  expect(interval({ ...state, playhead: request.seq }, "e1")).toBe(usual);
  expect(interval(state, "another-call")).toBe(usual);
  expect(interval(state)).toBe(usual);
});

it("shows the sub-agent's loop again when a seek crosses into another delegation", () => {
  // The second call is tried under a new id and under the first call's id.
  for (const id of ["t9", start.tool_use_id]) {
    const twice = [...events, ...secondCall(id)];
    let state = playback(
      { ...initialPlayback, events: twice },
      { type: "seek", index: start.seq + 1 },
    );
    state = playback(state, { type: "chooseLoop", mainLoop: true });
    state = playback(state, { type: "seek", index: start.seq + 3 });
    expect(state.mainLoop).toBe(true);
    state = playback(state, { type: "seek", index: events.length + 2 });
    expect(state.mainLoop).toBe(false);
  }
  // Outside a delegation there is no main loop to choose: the next move drops it.
  let outside = playback(
    { ...initialPlayback, events },
    { type: "seek", index: 1 },
  );
  outside = playback(outside, { type: "chooseLoop", mainLoop: true });
  expect(playback(outside, { type: "forward" }).mainLoop).toBe(false);
});

it("opens the settings a step inside a sub-agent is governed by", () => {
  const lead = preset(key);
  const inside = (station: Parameters<typeof sectionForStation>[0]) =>
    sectionForStation(station, start.definition, true);
  // Its own tools, turn limit and instructions are set per sub-agent.
  for (const station of [
    "route_tool",
    "run_tool",
    "loop_control",
    "build_context",
  ] as const) {
    expect(inside(station)).toBe("Sub-agents");
    expect(sectionForStation(station, lead)).not.toBe("Sub-agents");
  }
  // The model, the permission rules, hooks and truncation are the caller's.
  expect(inside("call_model")).toBe("Limits");
  expect(inside("permission_gate")).toBe("Permissions");
  expect(inside("hook_before")).toBe("Hooks");
  expect(inside("truncate_result")).toBe("Truncation");
  expect(sectionForStation("sub_agent", lead)).toBe("Sub-agents");
  expect(sectionForStation("loop_control", lead)).toBe("Limits");
});
