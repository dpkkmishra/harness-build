import type {
  Hello,
  HarnessEvent,
  ProviderBlock,
} from "@/generated/harness-builder";

export const liveHello: Hello = {
  type: "hello",
  embeddings: "local",
  speech_available: false,
  live_available: true,
  live_model: "claude-haiku-5-5",
  session_id: "connection-one",
  max_message_bytes: 262144,
  permission_seconds: 60,
  runs_left: 30,
};
export const question = "What did I ask earlier?";
export const thinking: ProviderBlock = {
  type: "provider",
  provider: "anthropic",
  data: { type: "thinking", thinking: "", signature: "private-test-signature" },
};
const usage = {
  input_tokens: 24,
  output_tokens: 6,
  cache_read_input_tokens: 0,
  cache_creation_input_tokens: 0,
};
const run = { run_id: "live-example" };
export const started = {
  ...run,
  type: "run_started",
  elapsed_ms: 0,
  seq: 0,
  history_messages: 0,
  harness_id: "everyday-assistant",
  harness_name: "Everyday assistant",
  question,
} satisfies HarnessEvent;
export const waiting = {
  ...run,
  type: "node_started",
  node: "call_model",
  elapsed_ms: 5,
  seq: 3,
  turn: 1,
  tool_use_id: null,
} satisfies HarnessEvent;
export const modelCalled = {
  ...run,
  type: "model_called",
  prefix: { total_tokens: 24, reused_tokens: 0, broken_by: null },
  duration_ms: 200,
  elapsed_ms: 205,
  seq: 4,
  turn: 1,
  model: "claude-haiku-5-5",
  usage,
  usage_estimated: false,
  response: {
    content: [thinking, { type: "text", text: "Nothing yet." }],
    stop_reason: "end_turn",
    usage,
  },
} satisfies HarnessEvent;
export const finished = {
  ...run,
  type: "run_finished",
  cached: false,
  plan: [],
  finish_passed: null,
  answer: "Nothing yet.",
  grounded: null,
  spoken: null,
  status: "completed",
  turns: 1,
  usage,
  error: null,
  duration_ms: 206,
  elapsed_ms: 206,
  seq: 7,
} satisfies HarnessEvent;

export const modelFailed = {
  ...run,
  type: "model_failed",
  turn: 1,
  seq: 4,
  elapsed_ms: 205,
  duration_ms: 200,
  model: modelCalled.model,
  error: "The model call failed.",
  prefix: modelCalled.prefix,
} satisfies HarnessEvent;
