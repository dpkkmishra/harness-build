import { describe, expect, it } from "vitest";
import type { ClientMessage } from "@/generated/harness-builder";
import { runs } from "@/test/recordings";
import { encodeClientMessage, endsRun, parseServerMessage } from "./session";

describe("parseServerMessage", () => {
  it("returns known messages", () => {
    const hello = parseServerMessage(
      JSON.stringify({
        type: "hello",
        embeddings: "local",
        speech_available: false,
        session_id: "abc",
        runs_left: 30,
        permission_seconds: 60,
        max_message_bytes: 262144,
        live_available: false,
        live_model: null,
      }),
    );
    expect(hello?.type).toBe("hello");
    if (hello?.type === "hello") {
      expect(hello.runs_left).toBe(30);
    }
  });

  it("accepts every real recorded frame and rejects a broken nested payload", () => {
    for (const run of Object.values(runs))
      for (const event of run.events) {
        expect(
          parseServerMessage(JSON.stringify({ type: "event", event })),
        ).toEqual({ type: "event", event });
      }
    expect(parseServerMessage('{"type":"event"}')).toBeNull();
    expect(
      parseServerMessage(
        '{"type":"event","event":{"type":"model_called","response":null}}',
      ),
    ).toBeNull();
  });

  it("returns null for anything else", () => {
    for (const text of ["not json", "[]", "null", '{"type":"dance"}', "{}"]) {
      expect(parseServerMessage(text)).toBeNull();
    }
  });
});

describe("encodeClientMessage", () => {
  it("round-trips a typed message", () => {
    const message: ClientMessage = {
      type: "permission",
      tool_use_id: "t1",
      allow: true,
    };
    expect(JSON.parse(encodeClientMessage(message))).toEqual(message);
  });
});

describe("endsRun", () => {
  it("is true only for run_ended", () => {
    expect(
      endsRun({
        type: "run_ended",
        history_messages: 0,
        run_id: "r",
        outcome: "finished",
        runs_left: 29,
      }),
    ).toBe(true);
    expect(
      endsRun({ type: "error", code: "busy", message: "x", fatal: false }),
    ).toBe(false);
  });
});

it("checks a wrapped event against the ordinary event schema", () => {
  const events = runs["delegate-log-count"].events;
  const wrapper = events.find(
    (event) =>
      event.type === "agent_event" && event.event.type === "model_called",
  );
  if (wrapper?.type !== "agent_event" || wrapper.event.type !== "model_called")
    throw Error("Missing model call");
  const parse = (event: unknown) =>
    parseServerMessage(
      JSON.stringify({ type: "event", event: { ...wrapper, event } }),
    );
  expect(parse(wrapper.event)).toBeTruthy();
  for (const event of events.filter((event) => "agent" in event))
    expect(parse(event)).toBeNull();
  expect(
    parse({
      ...wrapper.event,
      response: {
        ...wrapper.event.response,
        content: [{ type: "tool_use", input: [] }],
      },
    }),
  ).toBeNull();
  expect(parse({ ...wrapper.event, unexpected: true })).toBeNull();
});
