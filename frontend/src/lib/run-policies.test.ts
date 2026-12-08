import { expect, it } from "vitest";
import type {
  CacheChecked,
  CacheStored,
  HarnessEvent,
} from "@/generated/harness-builder";
import { finished, modelCalled } from "@/test/fixtures/live";
import {
  accepted,
  coding,
  codingRun,
  guard,
  guardedRun,
  helpdesk,
  hit,
  hitRun,
  loaded,
  passed,
  plan,
  reused,
  sendBack,
  stored,
} from "@/test/fixtures/showcase";
import { describe as sentence } from "./describe";
import { parseServerMessage } from "./session";
import { snapshot } from "./snapshot";

it.each([hitRun, guardedRun, codingRun].map((events) => ({ events })))(
  "accepts each new recording on the wire",
  ({ events }) => {
    for (const event of events)
      expect(
        parseServerMessage(JSON.stringify({ type: "event", event })),
      ).toEqual({ type: "event", event });
  },
);
const outcomes: [Partial<CacheChecked>, string, string, string][] = [
  [
    { kind: "exact", similarity: null },
    "hit, same question",
    "visited",
    "Answered from the cache: the same question was asked before.",
  ],
  [
    {},
    "hit, 97% alike",
    "visited",
    "Answered from the cache: 97% alike to an earlier question.",
  ],
  [
    { hit: false, kind: null, similarity: null },
    "miss",
    "visited",
    "Not in the cache.",
  ],
  [
    { hit: false, kind: null, similarity: 0.931, rejected: "below_threshold" },
    "miss, 93% alike",
    "visited",
    "Not in the cache. The closest question was 93% alike.",
  ],
  [
    { hit: false, kind: null, skipped: "follow_up" },
    "not used: follow-up",
    "visited",
    "A follow-up question is never answered from the cache.",
  ],
  [
    guard,
    "miss: numbers differ",
    "changed",
    "Close to an earlier question, but the numbers differ, so it was not reused.",
  ],
  [
    { ...guard, rejected: "different_negation" },
    "miss: negation differs",
    "changed",
    "Close to an earlier question, but the negation differs, so it was not reused.",
  ],
];
it.each(outcomes)(
  "renders the cache outcome %j",
  (fields, detail, state, description) => {
    const event = { ...hit, ...fields };
    expect(snapshot(helpdesk, [event], 0).nodes.get("cache")).toMatchObject({
      detail,
      state,
    });
    expect(sentence(event)).toBe(description);
  },
);
const reasons: [CacheStored["reason"], string][] = [
  ["stored", "Stored the answer for next time."],
  ["used_a_tool", "Not stored: the answer used a tool."],
  ["not_completed", "Not stored: the run did not complete."],
  ["not_grounded", "Not stored: the answer did not cite its sources."],
  ["follow_up", "Not stored: this was a follow-up question."],
  ["too_long", "Not stored: the question or answer was too long."],
];
it.each(reasons)("explains cache storage for %s", (reason, description) => {
  const event = { ...stored, reason, stored: reason === "stored" };
  expect(sentence(event)).toBe(description);
  expect(snapshot(helpdesk, [event], 0).nodes.get("cache")?.detail).toBe(
    event.stored ? "stored" : "not stored",
  );
});
it("bypasses the loop on every frame of a cache hit", () => {
  expect(snapshot(helpdesk, [], -1).nodes.get("cache")?.detail).toBe(
    "by meaning, 94%",
  );
  expect(
    snapshot(
      { ...helpdesk, cache: { ...helpdesk.cache, match: "exact" } },
      [],
      -1,
    ).nodes.get("cache")?.detail,
  ).toBe("exact match");
  for (const [index] of hitRun.entries()) {
    const frame = snapshot(helpdesk, hitRun, index);
    for (const [node, view] of frame.nodes)
      if (!["question", "cache", "answer"].includes(node))
        expect(view.state).toBe("idle");
  }
  expect(snapshot(helpdesk, hitRun, hitRun.length - 1)).toMatchObject({
    previousNode: "cache",
    activeNode: "answer",
    transcript: { cached: true },
  });
});
it("pulses Cache without diverting the packet on a store or its node start", () => {
  const index = guardedRun.findIndex((event) => event.type === "cache_stored");
  for (const position of [index - 1, index]) {
    const frame = snapshot(helpdesk, guardedRun, position);
    expect(frame.activeNode).toBe("loop_control");
    expect(frame.nodes.get("cache")?.state).toBe("active");
  }
  const next = snapshot(helpdesk, guardedRun, index + 1);
  expect(next.previousNode).toBe("loop_control");
  expect(next.nodes.get("cache")).toMatchObject({
    state: "changed",
    detail: "stored",
  });
});
it("keeps instruction loading off the track and reports plan and tool progress", () => {
  const frame = snapshot(coding, codingRun, 1);
  expect(frame.activeNode).toBe("question");
  expect(frame.rows.at(-1)?.node).toBeNull();
  expect(frame.nodes.get("build_context")).toMatchObject({
    state: "idle",
    detail: "System, tools, history, AGENTS.md",
  });
  expect(sentence(loaded)).toBe(
    "Loaded project instructions from AGENTS.md and notes.md.",
  );
  expect(sentence({ ...loaded, files: [] })).toBe(
    "No project instruction files were found.",
  );
  expect(sentence(plan)).toBe("Updated the plan: 1 of 3 steps done.");
  expect(snapshot(coding, [plan], 0).nodes.get("route_tool")?.detail).toBe(
    "plan: 1 of 3 done",
  );
  expect(sentence(reused)).toBe("read_file was reused from an earlier call.");
  expect(snapshot(coding, [reused], 0).nodes.get("run_tool")?.detail).toBe(
    "read_file, reused",
  );
});
it("preserves the worse check for an answer and evaluates the next answer afresh", () => {
  const both = { ...helpdesk, finish: coding.finish };
  const flagged = { ...sendBack, action: "flagged" as const };
  const failedCitation = {
    ...accepted,
    turn: sendBack.turn,
    action: "flagged" as const,
  };
  const check = (events: HarnessEvent[]) =>
    snapshot(both, events, events.length - 1).nodes.get("check_answer");
  expect(
    check([failedCitation, { ...passed, turn: sendBack.turn }]),
  ).toMatchObject({ state: "refused", detail: "not cited" });
  expect(check([{ ...accepted, turn: sendBack.turn }, sendBack])).toMatchObject(
    { state: "changed", detail: "sent back" },
  );
  expect(check([flagged, finished])).toMatchObject({
    state: "refused",
    detail: "not finished",
  });
  expect(check([sendBack, passed])).toMatchObject({
    state: "visited",
    detail: "finished",
  });
  expect(sentence(sendBack)).toBe(
    "The plan still had unfinished steps, so the answer was sent back.",
  );
  expect(sentence({ ...sendBack, unfinished_steps: [] })).toBe(
    "The tests had not passed, so the answer was sent back.",
  );
  expect(
    sentence({ ...flagged, unfinished_steps: [], missing_tools: ["lint"] }),
  ).toBe("Required tools had not passed (lint), so the answer was flagged.");
  expect(sentence(passed)).toBe("All finish checks passed.");
});
it("reports only the latest model call's prefix reset", () => {
  const prefix = { ...modelCalled.prefix, broken_by: "history" as const };
  const failed = {
    type: "model_failed" as const,
    run_id: "example",
    turn: 1,
    seq: 1,
    elapsed_ms: 1,
    duration_ms: 1,
    model: "scripted",
    error: "Unavailable",
    prefix,
  };
  const model = (events: HarnessEvent[]) =>
    snapshot(coding, events, events.length - 1).nodes.get("call_model")?.detail;
  expect(model([{ ...modelCalled, prefix }])).toBe("answered, prefix reset");
  expect(model([failed])).toBe("failed, prefix reset");
  expect(model([failed, modelCalled])).toBe("answered");
});

it("shows proposed plan progress at the router and waits for the update before displaying the checklist", () => {
  const request: HarnessEvent = {
    ...modelCalled,
    response: {
      ...modelCalled.response,
      stop_reason: "tool_use",
      content: [
        {
          type: "tool_use",
          id: plan.tool_use_id,
          name: "update_plan",
          input: { steps: plan.steps },
        },
      ],
    },
  };
  const route: HarnessEvent = {
    type: "tool_routed",
    tool_name: "update_plan",
    kind: "plan",
    source: null,
    known: true,
    tool_use_id: plan.tool_use_id,
    run_id: "example",
    turn: 1,
    seq: 1,
    elapsed_ms: 1,
    duration_ms: 1,
  };
  const frame = snapshot(coding, [request, route, plan], 1);
  expect(frame.nodes.get("route_tool")?.detail).toBe("plan: 1 of 3 done");
  expect(frame.transcript.plan).toEqual([]);
});
