import type {
  AnswerChecked,
  ContextRetrieved,
  HarnessDefinition,
  HarnessEvent,
  NodeKind,
  SpeechHeard,
  SpeechSpoken,
  ToolRouted,
} from "@/generated/harness-builder";
import { catalog } from "../recordings";
import { finished, modelCalled, started, waiting } from "./live";

function definition(id: string) {
  const preset = catalog.presets.find((item) => item.id === id);
  if (!preset) throw Error(id);
  return preset;
}
export const researcher = definition("grounded-researcher");
export const receptionist = definition("voice-receptionist");
const stamp = { run_id: "example", seq: 0, elapsed_ms: 0 };
const measured = { ...stamp, duration_ms: 5 };
function begin(preset: HarnessDefinition, question: string) {
  return {
    ...started,
    harness_id: preset.id,
    harness_name: preset.name,
    question,
  };
}
const station = (node: NodeKind, turn: number) => ({ ...waiting, node, turn });
const answer = (text: string, turn: number) => ({
  ...modelCalled,
  turn,
  response: {
    ...modelCalled.response,
    content: [{ type: "text" as const, text }],
  },
});
const loop = (turn: number, again: boolean): HarnessEvent => ({
  ...measured,
  type: "loop_checked",
  turn,
  reason: again ? null : "completed",
  decision: again ? "continue" : "stop",
  total_tokens: 30 * turn,
});
function sequence(run_id: string, events: HarnessEvent[]) {
  return events.map((event, seq) => ({
    ...event,
    run_id,
    seq,
    elapsed_ms: seq * 10,
  }));
}

const warranty = "Hardware warranty";
export const retrieved = {
  ...measured,
  type: "context_retrieved",
  queries: ["Is there a warranty?", "warranty"],
  mode_used: "hybrid",
  embedder: "local-hash",
  candidates: 9,
  dropped: 5,
  tokens: 52,
  passages: [
    {
      number: 1,
      id: "warranty",
      source: warranty,
      text: "Hardware is covered for two years.",
      score: 0.92,
      keyword_rank: 2,
      vector_rank: 5,
    },
    {
      number: 2,
      id: "repairs",
      source: "Repairs",
      text: "Contact the repair team.",
      score: 0.6,
      keyword_rank: 1,
      vector_rank: null,
    },
    {
      number: 3,
      id: "claims",
      source: "Claims",
      text: "Keep your receipt.",
      score: 0.51,
      keyword_rank: null,
      vector_rank: 1,
    },
    {
      number: 4,
      id: "returns",
      source: "Returns",
      text: "Returns need a receipt.",
      score: 0.49,
      keyword_rank: 3,
      vector_rank: 4,
    },
  ],
} satisfies ContextRetrieved;
export const retry = {
  ...measured,
  type: "answer_checked",
  action: "retry",
  grounded: false,
  citations: [],
  unknown: [],
  turn: 1,
} satisfies AnswerChecked;
export const accepted = {
  ...retry,
  action: "accepted",
  turn: 2,
  citations: [1, 3],
  grounded: true,
} satisfies AnswerChecked;
const cited = "Covered for two years [1]. Keep your receipt [3].";
export const retrievalRun = sequence("retrieval", [
  begin(researcher, retrieved.queries[0]),
  station("retrieve", 0),
  retrieved,
  station("build_context", 1),
  station("call_model", 1),
  answer("Two years.", 1),
  station("check_answer", 1),
  retry,
  station("loop_control", 1),
  loop(1, true),
  station("build_context", 2),
  station("call_model", 2),
  answer(cited, 2),
  station("check_answer", 2),
  accepted,
  station("loop_control", 2),
  loop(2, false),
  { ...finished, answer: cited, grounded: true, spoken: null, turns: 2 },
]);

export const heard = {
  ...measured,
  type: "speech_heard",
  transcript: "Can I come in Thursday morning?",
  confidence: 0.93,
  source: "scripted",
  duration_ms: 3200,
  understood: true,
} satisfies SpeechHeard;
export const unclear = {
  ...heard,
  transcript: "uh the thursday one",
  confidence: 0.41,
  understood: false,
};
export const filler = {
  ...stamp,
  type: "speech_spoken",
  kind: "filler",
  text: "One moment while I check.",
  estimated_ms: 2000,
  turn: 1,
} satisfies SpeechSpoken;
export const spoken = {
  ...filler,
  kind: "answer",
  text: "Your visit is booked for Thursday.",
  estimated_ms: 5900,
  turn: null,
} satisfies SpeechSpoken;
export const routed = {
  ...measured,
  type: "tool_routed",
  kind: "api",
  source: "clinic-api",
  tool_name: "book_appointment",
  tool_use_id: "booking",
  turn: 1,
  known: true,
} satisfies ToolRouted;
const call = {
  tool_name: routed.tool_name,
  tool_use_id: routed.tool_use_id,
  turn: 1,
};
const input = { day: "thu", time: "11:00" };
export const voiceRun = sequence("voice", [
  begin(receptionist, heard.transcript),
  station("listen", 0),
  heard,
  station("build_context", 1),
  station("call_model", 1),
  {
    ...modelCalled,
    response: {
      ...modelCalled.response,
      stop_reason: "tool_use",
      content: [
        { type: "tool_use", id: call.tool_use_id, name: call.tool_name, input },
      ],
    },
  },
  station("route_tool", 1),
  routed,
  filler,
  station("permission_gate", 1),
  { ...stamp, ...call, type: "permission_requested", input },
  {
    ...measured,
    ...call,
    type: "permission_decided",
    decision: "allow",
    source: "user",
    rule_index: 0,
  },
  station("run_tool", 1),
  {
    ...measured,
    ...call,
    type: "tool_finished",
    reused: false,
    result: {
      type: "tool_result",
      tool_use_id: call.tool_use_id,
      content: "Booked.",
      is_error: false,
    },
  },
  station("loop_control", 1),
  loop(1, true),
  station("build_context", 2),
  station("call_model", 2),
  answer(spoken.text, 2),
  station("loop_control", 2),
  loop(2, false),
  station("speak", 2),
  spoken,
  {
    ...finished,
    spoken: spoken.text,
    answer: spoken.text,
    grounded: null,
    turns: 2,
  },
]);
const repeat = "Could you say it again?";
export const unclearRun = sequence("unclear", [
  begin(receptionist, unclear.transcript),
  station("listen", 0),
  unclear,
  station("speak", 0),
  { ...spoken, text: repeat },
  {
    ...finished,
    answer: repeat,
    spoken: repeat,
    status: "unclear_speech",
    grounded: null,
    turns: 0,
  },
]);

export const helpdesk = definition("cached-helpdesk");
export const coding = definition("coding-agent");
export const hit = {
  ...measured,
  type: "cache_checked",
  hit: true,
  skipped: null,
  kind: "semantic",
  similarity: 0.969,
  matched_question: "Is support open at 9 on weekdays?",
  age_seconds: 32,
  rejected: null,
  semantic_available: true,
} satisfies HarnessEvent;
export const guard = {
  ...hit,
  hit: false,
  kind: null,
  rejected: "different_numbers",
} satisfies HarnessEvent;
export const stored = {
  ...measured,
  type: "cache_stored",
  stored: true,
  reason: "stored",
} satisfies HarnessEvent;
export const hitRun = sequence("cached", [
  begin(helpdesk, "Does support open at 9 on weekdays?"),
  station("cache", 0),
  hit,
  {
    ...finished,
    turns: 0,
    cached: true,
    answer: "Yes, at nine Eastern.",
    usage: { ...finished.usage, input_tokens: 0, output_tokens: 0 },
  },
]);
export const guardedRun = sequence("guarded", [
  begin(helpdesk, "Is support open at 8 on weekdays?"),
  station("cache", 0),
  guard,
  station("retrieve", 0),
  {
    ...retrieved,
    queries: ["Support opening time"],
    candidates: 1,
    dropped: 0,
    passages: [
      {
        ...retrieved.passages[0],
        id: "support",
        source: "Support hours",
        text: "Support opens at nine Eastern.",
      },
    ],
  },
  station("call_model", 1),
  answer("It opens at nine [1].", 1),
  { ...accepted, turn: 1, citations: [1] },
  station("loop_control", 1),
  loop(1, false),
  station("cache", 1),
  stored,
  { ...finished, answer: "It opens at nine [1].", grounded: true },
]);
export const loaded = {
  ...stamp,
  type: "instructions_loaded",
  files: [
    { path: "AGENTS.md", characters: 20, found: true, truncated: false },
    { path: "notes.md", characters: 8100, found: true, truncated: true },
    { path: "missing.md", characters: 0, found: false, truncated: false },
  ],
} satisfies HarnessEvent;
export const plan = {
  ...stamp,
  type: "plan_updated",
  turn: 2,
  tool_use_id: "plan",
  steps: [
    { step: "Read the code", status: "completed" },
    { step: "Edit the file", status: "in_progress" },
    { step: "Run tests", status: "pending" },
  ],
} satisfies HarnessEvent;
export const reused = {
  ...measured,
  type: "tool_finished",
  turn: 3,
  tool_use_id: "read",
  tool_name: "read_file",
  reused: true,
  result: {
    type: "tool_result",
    tool_use_id: "read",
    content: "return 0",
    is_error: false,
  },
} satisfies HarnessEvent;
export const sendBack = {
  ...measured,
  type: "finish_checked",
  turn: 4,
  passed: false,
  action: "sent_back",
  unfinished_steps: ["Edit the file", "Run tests"],
  missing_tools: ["run_tests"],
} satisfies HarnessEvent;
export const completePlan = {
  ...plan,
  tool_use_id: "updated",
  turn: 7,
  steps: plan.steps.map((step) => ({ ...step, status: "completed" as const })),
};
export const passed = {
  ...sendBack,
  turn: 8,
  passed: true,
  action: "accepted",
  unfinished_steps: [],
  missing_tools: [],
} satisfies HarnessEvent;
function toolTurn(
  turn: number,
  name: string,
  id: string,
  input: Record<string, unknown>,
  content: string,
  reused = false,
): HarnessEvent[] {
  const identity = { turn, tool_name: name, tool_use_id: id };
  return [
    station("build_context", turn),
    station("call_model", turn),
    {
      ...modelCalled,
      turn,
      response: {
        ...modelCalled.response,
        stop_reason: "tool_use",
        content: [{ type: "tool_use", name, id, input }],
      },
    },
    station("route_tool", turn),
    {
      ...routed,
      ...identity,
      kind: name === "update_plan" ? "plan" : "function",
      source: null,
    },
    station("permission_gate", turn),
    ...(name === "write_file"
      ? [
          {
            ...stamp,
            ...identity,
            type: "permission_requested" as const,
            input,
          },
        ]
      : []),
    {
      ...measured,
      ...identity,
      type: "permission_decided",
      decision: "allow",
      source: name === "write_file" ? "user" : "default",
      rule_index: name === "write_file" ? 0 : null,
    },
    station("run_tool", turn),
    {
      ...measured,
      ...identity,
      type: "tool_finished",
      reused,
      result: {
        type: "tool_result",
        tool_use_id: id,
        content,
        is_error: false,
      },
    },
  ];
}
export const codingRun = sequence("coding", [
  begin(coding, "Fix the empty-order crash"),
  loaded,
  ...toolTurn(1, "read_file", "first-read", { path: "src/app.py" }, "return 0"),
  loop(1, true),
  ...toolTurn(
    2,
    "update_plan",
    "plan",
    { steps: plan.steps },
    "[x] Read the code\n[>] Edit the file\n[ ] Run tests",
  ),
  plan,
  loop(2, true),
  ...toolTurn(3, "read_file", "read", { path: "src/app.py" }, "return 0", true),
  loop(3, true),
  answer("I fixed it.", 4),
  sendBack,
  loop(4, true),
  ...toolTurn(
    5,
    "write_file",
    "edit",
    { path: "src/app.py", content: "if not orders: return 0" },
    "Saved.",
  ),
  loop(5, true),
  ...toolTurn(6, "run_tests", "tests", {}, "2 passed."),
  loop(6, true),
  ...toolTurn(
    7,
    "update_plan",
    "updated",
    { steps: completePlan.steps },
    "[x] Read the code\n[x] Edit the file\n[x] Run tests",
  ),
  completePlan,
  loop(7, true),
  answer("The tests passed.", 8),
  passed,
  loop(8, false),
  {
    ...finished,
    turns: 8,
    plan: completePlan.steps,
    finish_passed: true,
    answer: "The tests passed.",
  },
]);
