import { expect, it } from "vitest";
import { catalog, event, preset, runs } from "@/test/recordings";
import { localProblems } from "./checks";
import { describe as describeEvent } from "./describe";
import {
  blankHarness,
  changeList,
  permissionShortcut,
  shortcuts,
} from "./draft";
import { setting } from "./graph";
import { initialPlayback, playback } from "./playback";
import { snapshot } from "./snapshot";

const key = "delegate-log-count";
const lead = preset(key);
const events = runs[key].events;
const start = event(key, "agent_started");
const finish = event(key, "agent_finished");
const viewAt = (index: number) => snapshot(lead, events, index);

it("moves the caller out along the spur and back while the child follows its own turns", () => {
  const route = event(key, "tool_routed");
  expect(viewAt(route.seq).nodes.get("route_tool")?.detail).toBe(
    "sub-agent: explorer",
  );
  expect(
    snapshot(lead, [{ ...route, source: null }], 0).nodes.get("route_tool")
      ?.detail,
  ).toBe("delegate");
  expect(describeEvent(route)).toBe("Routed to the sub-agent explorer.");
  expect(setting("sub_agent", lead)).toBe("explorer, checker");
  expect(viewAt(start.seq - 1).nextNode).toBe("sub_agent");
  const working = viewAt(start.seq);
  expect(working.previousNode).toBe("run_tool");
  expect(working.nodes.get("sub_agent")).toMatchObject({
    state: "active",
    detail: "explorer, working",
  });
  expect(working.center).toBe("explorer · Turn 1");
  const inner = event(
    key,
    "agent_event",
    (wrapper) =>
      wrapper.event.type === "context_built" && wrapper.event.turn === 2,
  );
  const second = viewAt(inner.seq);
  expect(second.nodes.get("sub_agent")).toMatchObject({
    state: "active",
    detail: "explorer, turn 2",
  });
  expect(second.center).toBe("explorer · Turn 2");
  expect(second.canvas.definition).toEqual(start.definition);
  expect(second.canvas.nodes.has("sub_agent")).toBe(false);
  expect(second.canvas.context).toEqual(
    inner.event.type === "context_built" && inner.event.tokens,
  );
  expect(second.canvas.rows.map((row) => row.event)).toEqual(
    events
      .slice(start.seq + 1, inner.seq + 1)
      .flatMap((wrapper) =>
        wrapper.type === "agent_event" && wrapper.event.type !== "node_started"
          ? [wrapper.event]
          : [],
      ),
  );
  expect(viewAt(finish.seq).nodes.get("sub_agent")).toMatchObject({
    state: "visited",
    detail: "explorer, reported",
  });
  expect(viewAt(finish.seq + 1)).toMatchObject({
    activeNode: "run_tool",
    previousNode: "sub_agent",
    nested: false,
  });
});

it("keeps a refused read inside a completed delegation and a stopped child on the caller's station", () => {
  const secret = runs["delegate-secret"].events;
  const denied = event(
    "delegate-secret",
    "agent_event",
    (wrapper) =>
      wrapper.event.type === "permission_decided" &&
      wrapper.event.decision === "deny",
  );
  expect(
    snapshot(lead, secret, denied.seq).canvas.nodes.get("permission_gate")
      ?.state,
  ).toBe("refused");
  const report = event("delegate-secret", "agent_finished");
  expect(
    snapshot(lead, secret, report.seq).nodes.get("sub_agent")?.detail,
  ).toBe("explorer, reported");
  const limit = runs["delegate-turn-limit"].events;
  expect(
    snapshot(lead, limit, limit.length - 1).nodes.get("sub_agent"),
  ).toMatchObject({ state: "refused", detail: "explorer, stopped" });
});

it("defaults to the child, keeps the switch within one delegation and resets on leaving or selecting an inner step", () => {
  let state = playback(
    { ...initialPlayback, events },
    { type: "seek", index: start.seq },
  );
  const current = () =>
    snapshot(lead, events, state.playhead, {}, null, "Scripted model", state);
  expect(current().nested).toBe(true);
  state = playback(state, { type: "chooseLoop", mainLoop: true });
  state = playback(state, { type: "forward" });
  expect(current().canvas.activeNode).toBe("sub_agent");
  state = playback(state, { type: "seek", index: finish.seq + 1 });
  expect(current().currentDelegation).toBeUndefined();
  state = playback(state, { type: "back" });
  expect(current().nested).toBe(true);
  state = playback(state, { type: "chooseLoop", mainLoop: true });
  const tool = event(
    key,
    "agent_event",
    (wrapper) => wrapper.event.type === "tool_finished",
  );
  state = playback(state, { type: "selectStep", index: tool.seq });
  expect(current().canvas.selectedNode).toBe("run_tool");
  expect(current().canvas.nodes.get("run_tool")?.latest).toBe(tool.seq);
});
it("describes the handoff, reports and each possible ending", () => {
  expect(describeEvent(start)).toBe("Handed a task to explorer.");
  expect(describeEvent(finish)).toBe("explorer reported back after 2 turns.");
  expect(describeEvent({ ...finish, turns: 1 })).toBe(
    "explorer reported back after 1 turn.",
  );
  for (const [status, reason] of [
    ["max_turns", "it reached its limit of 4 turns"],
    ["token_budget", "the token budget ran out"],
    ["model_error", "the model call failed"],
    ["refused", "the model refused the task"],
    ["max_output_tokens", "its reply was cut off"],
    ["unknown_tool", "it asked for a tool it does not have"],
    ["unclear_speech", "the speech was too unclear"],
  ] as const)
    expect(describeEvent({ ...finish, status }, {}, 4)).toBe(
      `explorer stopped before finishing: ${reason}.`,
    );
  expect(describeEvent({ ...finish, status: "max_turns" }, {}, 1)).toContain(
    "its limit of 1 turn.",
  );
});
it("adds only five unique helpers and builds the permission shortcuts over both tool lists", () => {
  let definition = blankHarness("Helpers");
  expect(definition.sub_agents).toEqual({ offered: [], max_runs: 3 });
  expect(localProblems(definition)).toEqual([]);
  for (let index = 0; index < 5; index++)
    definition = changeList(definition, "sub_agents.offered", "add");
  expect(definition.sub_agents.offered.map((agent) => agent.name)).toEqual([
    "helper",
    "helper-2",
    "helper-3",
    "helper-4",
    "helper-5",
  ]);
  expect(changeList(definition, "sub_agents.offered", "add")).toBe(definition);
  expect(setting("sub_agent", definition)).toBe("5 sub-agents");
  for (const shortcut of shortcuts) {
    const { rules } = permissionShortcut(lead, catalog, shortcut).permissions;
    const decisionFor = (tool: string) =>
      rules.filter((rule) => rule.tool === tool).map((rule) => rule.decision);
    expect(decisionFor("delegate")).toEqual(["allow"]);
    for (const name of new Set([
      ...lead.tools.enabled,
      ...lead.sub_agents.offered.flatMap((agent) => agent.tools),
    ])) {
      const readOnly = catalog.tools.find(
        (tool) => tool.name === name,
      )?.read_only;
      expect(decisionFor(name)).toEqual([
        readOnly || shortcut.startsWith("Allow")
          ? "allow"
          : shortcut === "Read only"
            ? "deny"
            : "ask",
      ]);
    }
  }
});

it("uses the child's recorded definition for the stopping reason and the caller's actual result text", () => {
  const key = "delegate-turn-limit";
  const recorded = runs[key].events;
  const stopped = event(key, "agent_finished");
  const differentLimit = recorded.map((item) =>
    item.type !== "agent_started"
      ? item
      : {
          ...item,
          definition: {
            ...item.definition,
            loop: { ...item.definition.loop, max_turns: 7 },
          },
        },
  );
  expect(snapshot(lead, differentLimit, stopped.seq).sentence).toBe(
    "explorer stopped before finishing: it reached its limit of 7 turns.",
  );
  expect(event(key, "tool_finished").result.content).toContain(
    "its limit of 4 turns.",
  );
});

it("rejects invalid sub-agent fields locally", () => {
  const agent = lead.sub_agents.offered[0];
  for (const [field, value] of [
    ["name", "Not valid"],
    ["description", ""],
    ["description", "a".repeat(301)],
    ["system_prompt", "a".repeat(8001)],
    ["tools", ["read_file", "read_file"]],
    ["tools", ["delegate"]],
    ["tools", Array(31).fill("read_file")],
    ["max_turns", 0],
    ["max_turns", 31],
  ] as const) {
    expect(
      localProblems({
        ...lead,
        sub_agents: {
          ...lead.sub_agents,
          offered: [{ ...agent, [field]: value }],
        },
      }).some((issue) => issue.path === `sub_agents.offered.0.${field}`),
    ).toBe(true);
  }
  for (const max_runs of [0, 11])
    expect(
      localProblems({ ...lead, sub_agents: { ...lead.sub_agents, max_runs } }),
    ).toContainEqual(expect.objectContaining({ path: "sub_agents.max_runs" }));
});
