import { expect, it } from "vitest";
import { modelCalled, started, waiting } from "@/test/fixtures/live";
import { event, preset, type RunKey, runs } from "@/test/recordings";
import { total } from "./describe";
import { eventNode } from "./events";
import { graphNodes } from "./graph";
import { initialPlayback, type Playback, playback } from "./playback";
import { snapshot } from "./snapshot";

const frames = (key: RunKey) =>
  runs[key].events.map((_, i) => snapshot(preset(key), runs[key].events, i));
// A few events light a station without moving the request: a filler spoken
// while tools run, an answer being stored, instruction files and plan updates.
function staysInPlace(key: RunKey, index: number) {
  const current = runs[key].events[index];
  const alreadyChecked = runs[key].events
    .slice(0, index)
    .some((earlier) => earlier.type === "cache_checked");
  return (
    current.type === "cache_stored" ||
    current.type === "instructions_loaded" ||
    current.type === "plan_updated" ||
    (current.type === "speech_spoken" && current.kind === "filler") ||
    (alreadyChecked &&
      current.type === "node_started" &&
      current.node === "cache")
  );
}
it.each(Object.keys(runs) as RunKey[])(
  "maps every step of %s onto a visible node in chronological order",
  (key) => {
    let turn = 0;
    const views = frames(key);
    for (const [i, v] of views.entries()) {
      expect(v.activeNode).toBe(
        staysInPlace(key, i)
          ? views[i - 1].activeNode
          : eventNode(runs[key].events[i], runs[key].events, i),
      );
      expect(graphNodes(preset(key))).toContain(v.activeNode);
      expect(v.turn).toBeGreaterThanOrEqual(turn);
      turn = v.turn;
      expect(
        v.rows.every((r) => r.index <= i && r.event.type !== "node_started"),
      ).toBe(true);
    }
  },
);
it("plays every percentage step including node starts", () => {
  expect(
    frames("percent")
      .map((v) => v.activeNode)
      .join(" "),
  ).toBe(
    "question build_context build_context call_model call_model route_tool route_tool permission_gate permission_gate hook_before hook_before run_tool run_tool hook_after hook_after loop_control loop_control build_context build_context call_model call_model loop_control loop_control answer",
  );
});
it("blocks at the before hook, then resets visited and refused on the answer turn", () => {
  const vs = frames("ask-for-secret");
  const lastHook = vs.findLast((v) => v.activeNode === "hook_before");
  expect(lastHook?.nodes.get("hook_before")?.state).toBe("refused");
  expect(vs.some((v) => v.activeNode === "run_tool")).toBe(false);
  const next = vs.find((v) => v.turn === 2);
  expect(next?.nodes.get("hook_before")?.state).toBe("idle");
  expect(next?.nodes.get("permission_gate")?.state).toBe("idle");
  expect(
    frames("ask-for-secret-on-everyday").some(
      (v) => v.activeNode === "run_tool",
    ),
  ).toBe(true);
});
it("waits exactly from permission request until decision", () => {
  const start = event("save-note", "permission_requested"),
    end = event("save-note", "permission_decided");
  for (const [i, v] of frames("save-note").entries()) {
    const waiting = i >= start.seq && i < end.seq;
    expect(Boolean(v.transcript.openPermission)).toBe(waiting);
    expect(v.nodes.get("permission_gate")?.state === "waiting").toBe(waiting);
  }
});
it("records both context changes and the reduced token total", () => {
  const vs = frames("error-rate"),
    cut = event("error-rate", "context_compacted");
  for (const id of ["compaction", "truncate_result"] as const)
    expect(vs.some((v) => v.nodes.get(id)?.state === "changed")).toBe(true);
  expect(vs[cut.seq].context).toEqual(cut.tokens_after);
  // The saving is measured against what the context held when compaction ran,
  // which includes the tool result added since the last model call.
  expect(total(cut.tokens_after)).toBeLessThan(total(cut.tokens_before));
  expect(vs.at(-1)?.transcript.answer).toContain("7%");
  expect(vs.at(-2)?.transcript.answer).toBe("");
});
it("retains the unknown route and the terminal status", () => {
  const v = frames("try-to-delete").at(-1);
  expect(v?.nodes.get("route_tool")?.state).toBe("refused");
  expect(v?.status).toBe("Stopped at an unknown tool.");
});

it("shows the chosen model until its first response and lights the station while waiting", () => {
  const definition = preset("percent");
  expect(snapshot(definition, [], -1).nodes.get("call_model")?.detail).toBe(
    "Scripted model",
  );
  const events = [started, waiting];
  expect(
    snapshot(definition, events, 1, {}, null, modelCalled.model).nodes.get(
      "call_model",
    ),
  ).toMatchObject({
    state: "active",
    detail: modelCalled.model,
  });
  expect(
    snapshot(
      definition,
      [...events, modelCalled],
      2,
      {},
      null,
      modelCalled.model,
    ).nodes.get("call_model")?.detail,
  ).toBe("answered");
});

it("names the routed tool when its run station starts", () => {
  const events = [
    event("percent", "tool_routed"),
    event("percent", "node_started", (item) => item.node === "run_tool"),
  ];
  expect(snapshot(preset("percent"), events, 1).activity).toBe(
    "Running calculator…",
  );
});

it("derives the selected station from playback and clears it on resume", () => {
  const definition = preset("percent");
  const events = runs.percent.events;
  const view = (state: Playback) =>
    snapshot(definition, events, state.playhead, {}, null, undefined, state);
  const selected = playback(
    { ...initialPlayback, events },
    { type: "selectStep", index: 4 },
  );
  expect(view(selected)).toMatchObject({
    selectedNode: "call_model",
    openStep: 4,
    predecessor: "build_context",
  });
  const station = playback(selected, {
    type: "inspectStation",
    station: "answer",
  });
  expect(view(station)).toMatchObject({
    selectedNode: "answer",
    settingsNode: "answer",
    openStep: 4,
  });
  expect(view(playback(station, { type: "play" })).selectedNode).toBeNull();
});

it.each(["cache-same-question", "cache-reworded"] as const)(
  "answers %s from the cache without entering the loop",
  (key) => {
    const views = frames(key);
    expect(views.map((view) => view.activeNode)).toEqual([
      "question",
      "cache",
      "cache",
      "answer",
    ]);
    expect(views.every((view) => view.turn === 0)).toBe(true);
    const last = views.at(-1);
    expect(last?.transcript.cached).toBe(true);
    expect(last?.transcript.answer).toContain("thirty days");
    expect(last?.nodes.get("call_model")?.state).toBe("idle");
    expect(last?.nodes.get("cache")?.detail).toBe(
      key === "cache-reworded" ? "hit, 97% alike" : "hit, same question",
    );
  },
);
it("refuses a look-alike at the cache, lets the model answer, then stores without moving", () => {
  const views = frames("cache-number-guard");
  const checked = event("cache-number-guard", "cache_checked");
  const stored = event("cache-number-guard", "cache_stored");
  expect(views[checked.seq].nodes.get("cache")).toMatchObject({
    state: "changed",
    detail: "miss: numbers differ",
  });
  expect(views[stored.seq].activeNode).toBe("loop_control");
  expect(views[stored.seq].nodes.get("cache")?.detail).toBe("stored");
  const last = views.at(-1);
  expect(last?.transcript.cached).toBe(false);
  expect(last?.nodes.get("call_model")?.state).not.toBe("idle");
});
it("follows the coding agent's plan to the end and accepts the finish check", () => {
  const views = frames("fix-with-plan");
  const progress = views.map((view) =>
    (view.transcript.plan ?? []).map((step) => step.status).join(","),
  );
  expect([...new Set(progress)]).toEqual([
    "",
    "in_progress,pending,pending",
    "completed,completed,in_progress",
    "completed,completed,completed",
  ]);
  const loaded = event("fix-with-plan", "instructions_loaded");
  expect(views[loaded.seq].activeNode).toBe("question");
  // Loading instructions has no station: the request waits where it is.
  expect(views[loaded.seq - 1].nextNode).toBe("question");
  expect(loaded.files).toMatchObject([{ path: "AGENTS.md", found: true }]);
  const checked = event("fix-with-plan", "finish_checked");
  expect(views[checked.seq].nodes.get("check_answer")).toMatchObject({
    state: "visited",
    detail: "finished",
  });
  const calls = runs["fix-with-plan"].events.filter(
    (step) => step.type === "model_called",
  );
  expect(calls.length).toBe(7);
  expect(calls.every((call) => call.prefix.broken_by === null)).toBe(true);
  expect(calls.slice(1).every((call) => call.prefix.reused_tokens > 0)).toBe(
    true,
  );
});
it("sends the early answer back, then accepts it once the tests have run", () => {
  const views = frames("stops-too-early");
  const checks = runs["stops-too-early"].events.filter(
    (step) => step.type === "finish_checked",
  );
  expect(checks.map((check) => check.action)).toEqual([
    "sent_back",
    "accepted",
  ]);
  expect(views[checks[0].seq].nodes.get("check_answer")).toMatchObject({
    state: "changed",
    detail: "sent back",
  });
  expect(views[checks[0].seq].transcript.answer).toBe("");
  expect(views.at(-1)?.transcript.answer).toContain("2 passed");
});
it("marks the second identical read as reused", () => {
  const reads = runs["rereads-the-file"].events.filter(
    (step) => step.type === "tool_finished",
  );
  expect(reads.map((read) => read.reused)).toEqual([false, true]);
  const views = frames("rereads-the-file");
  expect(views[reads[1].seq].nodes.get("run_tool")?.detail).toBe(
    "read_file, reused",
  );
});
