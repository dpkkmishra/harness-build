import { expect, it } from "vitest";
import type { HarnessEvent, RunStatus } from "@/generated/harness-builder";
import { modelFailed } from "@/test/fixtures/live";
import { event } from "@/test/recordings";
import { describe as sentence } from "./describe";

const compact = event("error-rate", "context_compacted"),
  model = event("percent", "model_called"),
  rule = event("review-code", "permission_decided"),
  user = event("save-note-denied", "permission_decided"),
  hook = event("percent", "hook_ran"),
  tool = event("percent", "tool_finished"),
  loop = event("percent", "loop_checked"),
  finish = event("percent", "run_finished");
const cases: [HarnessEvent, string][] = [
  [event("percent", "run_started"), "The question arrives."],
  [event("percent", "context_built"), "Built the context: 440 tokens."],
  [rule, "Allowed by rule 0."],
  [compact, "Compaction removed 7 older messages and kept the question."],
  [
    { ...compact, kept_question: false },
    "Compaction removed 7 older messages and did not keep the question.",
  ],
  [
    {
      ...event("percent", "context_built"),
      tokens: { system: 85, tools: 200, history: 800 },
    },
    "Built the context: 1,085 tokens.",
  ],
  [model, "The model asked for calculator."],
  [
    {
      ...model,
      response: {
        ...model.response,
        content: [
          { type: "tool_use", id: "a", name: "read_file", input: {} },
          ...model.response.content,
        ],
      },
    },
    "The model asked for read_file and calculator.",
  ],
  [
    event(
      "percent",
      "model_called",
      (e) => e.response.stop_reason === "end_turn",
    ),
    "The model answered.",
  ],
  [modelFailed, "The model call failed."],
  [
    event("review-code", "tool_routed", (e) => e.tool_name === "read_file"),
    "Routed to read_file.",
  ],
  [
    event("try-to-delete", "tool_routed"),
    "delete_file is not a tool this harness offers.",
  ],
  [
    event("save-note", "permission_requested"),
    "Asking you whether add_note may run.",
  ],
  [{ ...rule, rule_index: 2 }, "Allowed by rule 2."],
  [event("percent", "permission_decided"), "Allowed by default."],
  [
    event("try-to-fix", "permission_decided", (e) => e.source === "default"),
    "Denied by default.",
  ],
  [{ ...rule, rule_index: 1, decision: "deny" }, "Denied by rule 1."],
  [event("save-note", "permission_decided"), "You allowed it."],
  [user, "No answer in time, so it was refused."],
  [
    { ...user, source: "no_resolver" },
    "Nobody was there to ask, so it was refused.",
  ],
  [hook, "A hook logged: Tool call started."],
  [
    event("review-code", "hook_ran", (e) => e.outcome === "passed"),
    "The block hook let it pass.",
  ],
  [
    event("ask-for-secret", "hook_ran"),
    "A hook blocked the call: Secret files are off limits.",
  ],
  [
    { ...hook, outcome: "redacted", replacements: 2 },
    "A hook redacted 2 values.",
  ],
  [
    event("review-code", "hook_ran", (e) => e.outcome === "unchanged"),
    "The redact hook changed nothing.",
  ],
  [
    { ...hook, outcome: "failed" },
    "A hook could not redact safely, so the result was replaced.",
  ],
  [tool, "calculator returned 3 characters."],
  [
    { ...tool, result: { ...tool.result, is_error: true } },
    "calculator returned an error.",
  ],
  [
    event("error-rate", "tool_result_truncated"),
    "Cut the result from 10,336 to 1,500 characters.",
  ],
  [loop, "Turn 1 done; going round again."],
];
it.each(cases)("describes $type", (e, expected) =>
  expect(sentence(e)).toBe(expected),
);
it("remembers an explicit refusal", () =>
  expect(sentence(user, { [user.tool_use_id]: false })).toBe(
    "You refused it.",
  ));
const endings: [RunStatus, string, string][] = [
  ["completed", "the model answered", "Finished."],
  [
    "max_output_tokens",
    "the output token limit was reached",
    "Stopped at the output token limit.",
  ],
  ["refused", "the model refused", "Stopped because the model refused."],
  ["max_turns", "the turn limit was reached", "Stopped at the turn limit."],
  [
    "token_budget",
    "the token budget was reached",
    "Stopped at the token budget.",
  ],
  ["unknown_tool", "the tool was unknown", "Stopped at an unknown tool."],
  [
    "model_error",
    "the model call failed",
    "Stopped because the model call failed.",
  ],
];
it.each(endings)(
  "explains %s in the loop and terminal",
  (reason, words, status) => {
    expect(sentence({ ...loop, decision: "stop", reason })).toBe(
      `Stopping: ${words}.`,
    );
    expect(sentence({ ...finish, status: reason })).toBe(status);
  },
);
