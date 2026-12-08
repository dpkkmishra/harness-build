import { describe, expect, it } from "vitest";
import type { HarnessEvent } from "@/generated/harness-builder";
import { eventNode } from "./events";

const base = { run_id: "run-1", seq: 0, elapsed_ms: 0 };

describe("eventNode", () => {
  it("maps a node start to its own node", () => {
    const event: HarnessEvent = {
      ...base,
      type: "node_started",
      node: "permission_gate",
      turn: 1,
      tool_use_id: "a",
    };
    expect(eventNode(event)).toBe("permission_gate");
  });

  it("maps a tool result to the run_tool node", () => {
    const event: HarnessEvent = {
      ...base,
      type: "tool_finished",
      reused: false,
      turn: 1,
      tool_use_id: "a",
      tool_name: "add",
      result: {
        type: "tool_result",
        tool_use_id: "a",
        content: "5",
        is_error: false,
      },
      duration_ms: 10,
    };
    expect(eventNode(event)).toBe("run_tool");
  });

  it("maps slot node events to their own nodes", () => {
    const hook: HarnessEvent = {
      ...base,
      type: "hook_ran",
      turn: 1,
      tool_use_id: "a",
      tool_name: "read_file",
      hook_index: 0,
      hook_type: "block",
      when: "before_tool",
      outcome: "blocked",
      message: "Secret files are off limits.",
      replacements: 0,
      result: null,
      duration_ms: 10,
    };
    expect(eventNode(hook)).toBe("hook_before");
  });

  it("maps run start to the question terminal", () => {
    const event: HarnessEvent = {
      ...base,
      type: "run_started",
      harness_id: "math",
      harness_name: "Math",
      question: "2 + 3?",
      history_messages: 0,
    };
    expect(eventNode(event)).toBe("question");
  });
});
