import type { HarnessEvent, PlanStep } from "@/generated/harness-builder";
import type { NodeId } from "./graph";
import { object } from "./wire-shape";
export function eventNode(
  event: Extract<HarnessEvent, { type: "node_started" }>,
  events?: readonly HarnessEvent[],
  index?: number,
): NodeId;
export function eventNode(
  event: HarnessEvent,
  events?: readonly HarnessEvent[],
  index?: number,
): NodeId | null;
export function eventNode(
  event: HarnessEvent,
  events: readonly HarnessEvent[] = [event],
  index = events.indexOf(event),
): NodeId | null {
  switch (event.type) {
    case "agent_started":
    case "agent_event":
    case "agent_finished":
      return "sub_agent";
    case "instructions_loaded":
      return null;
    case "plan_updated":
      return "route_tool";
    case "cache_checked":
    case "cache_stored":
      return "cache";
    case "finish_checked":
      return "check_answer";
    case "speech_heard":
      return "listen";
    case "context_retrieved":
      return "retrieve";
    case "answer_checked":
      return "check_answer";
    case "speech_spoken":
      return "speak";
    case "run_started":
      return "question";
    case "run_finished":
      return "answer";
    case "node_started": {
      if (event.node !== "hook") return event.node;
      const next = events[index + 1];
      if (next?.type === "hook_ran") return eventNode(next);
      // A live hook start may reach the client before its result.
      for (let i = index - 1; i >= 0; i--) {
        const prev = events[i];
        if (prev.type === "tool_finished") return "hook_after";
        if (prev.type === "permission_decided") break;
      }
      return "hook_before";
    }
    case "hook_ran":
      return event.when === "before_tool" ? "hook_before" : "hook_after";
    case "context_compacted":
      return "compaction";
    case "context_built":
      return "build_context";
    case "model_called":
    case "model_failed":
      return "call_model";
    case "tool_routed":
      return "route_tool";
    case "permission_requested":
    case "permission_decided":
      return "permission_gate";
    case "tool_finished":
      return "run_tool";
    case "tool_result_truncated":
      return "truncate_result";
    case "loop_checked":
      return "loop_control";
  }
}

export function toolInput(
  e: HarnessEvent,
  events: readonly HarnessEvent[],
  index: number,
) {
  if (!("tool_use_id" in e)) return null;
  for (let i = index; i >= 0; i--) {
    const item = events[i];
    if (
      item.type === "permission_requested" &&
      item.tool_use_id === e.tool_use_id
    )
      return item.input;
    if (item.type === "model_called") {
      for (const block of item.response.content)
        if (block.type === "tool_use" && block.id === e.tool_use_id)
          return block.input;
    }
  }
  return null;
}

// Model-proposed tool input is untyped until the harness accepts the update.
export function proposedPlan(
  event: Extract<HarnessEvent, { type: "tool_routed" }>,
  events: readonly HarnessEvent[],
  index: number,
) {
  const steps = toolInput(event, events, index)?.steps;
  if (!Array.isArray(steps)) return null;
  const validStep = (step: unknown): step is PlanStep =>
    object(step) &&
    typeof step.step === "string" &&
    (step.status === "completed" ||
      step.status === "pending" ||
      step.status === "in_progress");
  return steps.every(validStep) ? steps : null;
}
