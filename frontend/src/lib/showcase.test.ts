import { expect, it } from "vitest";
import type { HarnessEvent, ToolRouted } from "@/generated/harness-builder";
import {
  accepted,
  filler,
  heard,
  receptionist,
  researcher,
  retrievalRun,
  retrieved,
  retry,
  routed,
  spoken,
  unclear,
  unclearRun,
  voiceRun,
} from "@/test/fixtures/showcase";
import { describe as sentence, statusText } from "./describe";
import { parseServerMessage } from "./session";
import { snapshot } from "./snapshot";

it.each([retrievalRun, voiceRun, unclearRun].map((events) => ({ events })))(
  "validates each fixture frame against the generated schema",
  ({ events }) => {
    for (const event of events)
      expect(
        parseServerMessage(JSON.stringify({ type: "event", event })),
      ).toEqual({ type: "event", event });
  },
);
it("describes the four optional stations at rest", () => {
  const view = snapshot({ ...researcher, voice: receptionist.voice }, [], -1);
  for (const [id, detail] of [
    ["listen", "needs 60% or more"],
    ["retrieve", "hybrid, keep 4"],
    ["check_answer", "citations required"],
    ["speak", "300 characters"],
  ] as const)
    expect(view.nodes.get(id)).toMatchObject({ state: "idle", detail });
});
it("follows the rail, shortcut, retry and exit in order", () => {
  const events = [
    voiceRun[0],
    heard,
    retrieved,
    voiceRun[3],
    voiceRun[4],
    retry,
    retrievalRun[8],
    retrievalRun[10],
    voiceRun[4],
    accepted,
    retrievalRun[15],
    spoken,
    voiceRun.at(-1) ?? spoken,
  ];
  const frames = events.map((_, index) =>
    snapshot({ ...researcher, voice: receptionist.voice }, events, index),
  );
  expect(frames.map((frame) => frame.activeNode)).toEqual([
    "question",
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
    "answer",
  ]);
  expect(frames[1].nodes.get("listen")).toMatchObject({
    state: "visited",
    detail: "heard, 93%",
  });
  expect(frames[2].nodes.get("retrieve")).toMatchObject({
    state: "visited",
    detail: "4 of 9 sources",
  });
  expect(frames[5].nodes.get("check_answer")).toMatchObject({
    state: "changed",
    detail: "sent back",
  });
  expect(frames[9].nodes.get("check_answer")).toMatchObject({
    state: "visited",
    detail: "cited [1] [3]",
  });
  expect(frames[11].nodes.get("speak")).toMatchObject({
    state: "visited",
    detail: "spoken, about 6 s",
  });
  expect(frames[12].nodes.get("retrieve")?.state).toBe("visited");
  expect(frames[12].nodes.get("listen")?.state).toBe("visited");
});
it("shows missing sources, an ungrounded answer, and unclear speech", () => {
  const view = snapshot(
    researcher,
    [
      { ...retrieved, passages: [] },
      { ...retry, action: "flagged" },
    ],
    1,
  );
  expect(view.nodes.get("retrieve")).toMatchObject({
    state: "changed",
    detail: "no sources",
  });
  expect(view.nodes.get("check_answer")).toMatchObject({
    state: "refused",
    detail: "not cited",
  });
  const stopped = snapshot(receptionist, unclearRun, unclearRun.length - 1);
  expect(stopped.nodes.get("listen")).toMatchObject({
    state: "refused",
    detail: "not understood, 41%",
  });
  expect(stopped.nodes.get("call_model")?.latest).toBe(-1);
});
it("lights Speak briefly for a filler, leaving the packet on its route", () => {
  const index = voiceRun.findIndex((event) => event.type === "speech_spoken");
  const view = snapshot(receptionist, voiceRun, index);
  expect(view.nodes.get("speak")?.state).toBe("active");
  expect(view.activeNode).toBe("route_tool");
  const next = snapshot(receptionist, voiceRun, index + 1);
  expect(next.nodes.get("speak")?.state).toBe("idle");
  expect(next.previousNode).toBe("route_tool");
});
const tools: [ToolRouted["kind"], string | null, string, string, string][] = [
  ["function", null, "calculator", "calculator", "Routed to calculator."],
  [
    "mcp",
    "crm",
    "mcp__crm__lookup_customer",
    "MCP crm: lookup_customer",
    "Routed to lookup_customer on the crm MCP server.",
  ],
  [
    "api",
    "clinic-api",
    "find_slots",
    "API clinic-api: find_slots",
    "Routed to find_slots on clinic-api.",
  ],
  [
    "skill",
    "booking-calls",
    "load_skill",
    "skill: booking-calls",
    "Loading the booking-calls skill.",
  ],
  [
    null,
    null,
    "missing",
    "unknown tool",
    "missing is not a tool this harness offers.",
  ],
];
it.each(tools)(
  "shows a %s route",
  (kind, source, tool_name, detail, description) => {
    const event = { ...routed, kind, source, tool_name, known: kind !== null };
    expect(
      snapshot(receptionist, [event], 0).nodes.get("route_tool")?.detail,
    ).toBe(detail);
    expect(sentence(event)).toBe(description);
  },
);
const sentences: [HarnessEvent, string][] = [
  [heard, "Heard the caller, 93% confident."],
  [unclear, "Too unclear to act on (41%). Asking the caller to repeat."],
  [retrieved, "Found 9 passages and kept 4."],
  [{ ...retrieved, passages: [] }, "No passage was close enough to keep."],
  [accepted, "The answer cites its sources."],
  [retry, "The answer had no citation, so it was sent back."],
  [
    { ...retry, action: "flagged", citations: [8], unknown: [8] },
    "The answer cited a source it was not given, so it was flagged.",
  ],
  [filler, "Said: One moment while I check."],
  [spoken, "Spoke the answer, about 6 seconds."],
];
it.each(sentences)("describes $type", (event, description) =>
  expect(sentence(event)).toBe(description),
);
it("explains the unclear speech ending", () =>
  expect(statusText.unclear_speech).toBe(
    "Stopped to ask the caller to repeat.",
  ));
