import type {
  CacheChecked,
  ContextTokens,
  HarnessEvent,
  PermissionDecided,
  PlanStep,
  RunStatus,
  ToolRouted,
} from "@/generated/harness-builder";
import { eventNode } from "./events";
import { quantity, stations } from "./graph";
export const num = (n: number) => n.toLocaleString("en-US");
export const total = (t: ContextTokens) => t.system + t.tools + t.history;
export type Answers = Readonly<Record<string, boolean>>;
export const statusText: Record<RunStatus, string> = {
  unclear_speech: "Stopped to ask the caller to repeat.",
  completed: "Finished.",
  max_output_tokens: "Stopped at the output token limit.",
  refused: "Stopped because the model refused.",
  max_turns: "Stopped at the turn limit.",
  token_budget: "Stopped at the token budget.",
  unknown_tool: "Stopped at an unknown tool.",
  model_error: "Stopped because the model call failed.",
};
const reasons: Record<RunStatus, string> = {
  unclear_speech: "the speech was too unclear",
  completed: "the model answered",
  max_output_tokens: "the output token limit was reached",
  refused: "the model refused",
  max_turns: "the turn limit was reached",
  token_budget: "the token budget was reached",
  unknown_tool: "the tool was unknown",
  model_error: "the model call failed",
};
export const percentage = (value: number) => `${Math.round(value * 100)}%`;
export const seconds = (milliseconds: number) =>
  Math.round(milliseconds / 1000);
export function routedName(event: ToolRouted) {
  const prefix = `mcp__${event.source}__`;
  return event.kind === "mcp" && event.tool_name.startsWith(prefix)
    ? event.tool_name.slice(prefix.length)
    : event.tool_name;
}
export function permissionQuestion(toolName: string) {
  return `May ${toolName} run with this input?`;
}
export function decision(event: PermissionDecided, answers: Answers) {
  if (event.source === "user")
    return event.decision === "allow"
      ? "You allowed it."
      : Object.hasOwn(answers, event.tool_use_id)
        ? "You refused it."
        : "No answer in time, so it was refused.";
  if (event.source === "no_resolver")
    return "Nobody was there to ask, so it was refused.";
  return `${event.decision === "allow" ? "Allowed" : "Denied"} by ${event.source === "rule" ? `rule ${event.rule_index}` : "default"}.`;
}
export function planProgress(steps: PlanStep[]) {
  return `${steps.filter((step) => step.status === "completed").length} of ${steps.length}`;
}
export function guardMismatch(event: CacheChecked) {
  if (event.rejected === "different_numbers") return "numbers differ";
  if (event.rejected === "different_negation") return "negation differs";
  return null;
}
export function describe(
  event: HarnessEvent,
  answers: Answers = {},
  turnLimit?: number,
): string {
  switch (event.type) {
    case "agent_started":
      return `Handed a task to ${event.agent}.`;
    case "agent_event":
      return `${event.agent}: ${describe(event.event, answers)}`;
    case "agent_finished": {
      if (event.status === "completed")
        return `${event.agent} reported back after ${quantity(event.turns, "turn")}.`;
      const reason = {
        max_turns: `it reached its limit of ${quantity(turnLimit ?? event.turns, "turn")}`,
        token_budget: "the token budget ran out",
        model_error: "the model call failed",
        refused: "the model refused the task",
        max_output_tokens: "its reply was cut off",
        unknown_tool: "it asked for a tool it does not have",
        unclear_speech: "the speech was too unclear",
      }[event.status];
      return `${event.agent} stopped before finishing: ${reason}.`;
    }
    case "run_started":
      return "The question arrives.";
    case "node_started":
      return stations[eventNode(event)].name;
    case "cache_checked": {
      if (event.skipped)
        return "A follow-up question is never answered from the cache.";
      const mismatch = guardMismatch(event);
      if (mismatch)
        return `Close to an earlier question, but the ${mismatch}, so it was not reused.`;
      if (event.hit)
        return event.kind === "exact"
          ? "Answered from the cache: the same question was asked before."
          : `Answered from the cache: ${percentage(event.similarity ?? 0)} alike to an earlier question.`;
      return event.similarity === null
        ? "Not in the cache."
        : `Not in the cache. The closest question was ${percentage(event.similarity)} alike.`;
    }
    case "cache_stored":
      return {
        stored: "Stored the answer for next time.",
        used_a_tool: "Not stored: the answer used a tool.",
        not_completed: "Not stored: the run did not complete.",
        not_grounded: "Not stored: the answer did not cite its sources.",
        follow_up: "Not stored: this was a follow-up question.",
        too_long: "Not stored: the question or answer was too long.",
      }[event.reason];
    case "instructions_loaded": {
      const paths = event.files
        .filter((file) => file.found)
        .map((file) => file.path);
      return paths.length
        ? `Loaded project instructions from ${new Intl.ListFormat("en").format(paths)}.`
        : "No project instruction files were found.";
    }
    case "plan_updated":
      return `Updated the plan: ${planProgress(event.steps)} steps done.`;
    case "finish_checked": {
      if (event.passed) return "All finish checks passed.";
      const reason = event.unfinished_steps.length
        ? "The plan still had unfinished steps"
        : event.missing_tools.length === 1 &&
            event.missing_tools[0] === "run_tests"
          ? "The tests had not passed"
          : `Required tools had not passed (${event.missing_tools.join(", ")})`;
      return `${reason}, so the answer was ${event.action === "sent_back" ? "sent back" : "flagged"}.`;
    }
    case "context_compacted":
      return `Compaction removed ${num(event.removed_messages)} older messages and ${event.kept_question ? "kept" : "did not keep"} the question.`;
    case "context_built":
      return `Built the context: ${num(total(event.tokens))} tokens.`;
    case "model_called": {
      const tools = event.response.content
        .filter((b) => b.type === "tool_use")
        .map((b) => b.name);
      return tools.length
        ? `The model asked for ${new Intl.ListFormat("en").format(tools)}.`
        : "The model answered.";
    }
    case "model_failed":
      return "The model call failed.";
    case "speech_heard":
      return event.understood
        ? `Heard the caller, ${percentage(event.confidence)} confident.`
        : `Too unclear to act on (${percentage(event.confidence)}). Asking the caller to repeat.`;
    case "context_retrieved":
      return event.passages.length
        ? `Found ${event.candidates} ${event.candidates === 1 ? "passage" : "passages"} and kept ${event.passages.length}.`
        : "No passage was close enough to keep.";
    case "answer_checked":
      if (event.action === "accepted") return "The answer cites its sources.";
      return `The answer ${event.unknown.length ? "cited a source it was not given" : "had no citation"}, so it was ${event.action === "retry" ? "sent back" : "flagged"}.`;
    case "speech_spoken":
      return event.kind === "filler"
        ? `Said: ${event.text}`
        : `Spoke the answer, about ${seconds(event.estimated_ms)} ${seconds(event.estimated_ms) === 1 ? "second" : "seconds"}.`;
    case "tool_routed":
      if (event.kind === "agent" && event.source)
        return `Routed to the sub-agent ${event.source}.`;
      if (event.kind === "mcp")
        return `Routed to ${routedName(event)} on the ${event.source} MCP server.`;
      if (event.kind === "api")
        return `Routed to ${event.tool_name} on ${event.source}.`;
      if (event.kind === "skill") return `Loading the ${event.source} skill.`;
      return event.known
        ? `Routed to ${event.tool_name}.`
        : `${event.tool_name} is not a tool this harness offers.`;
    case "permission_requested":
      return `Asking you whether ${event.tool_name} may run.`;
    case "permission_decided":
      return decision(event, answers);
    case "hook_ran":
      switch (event.outcome) {
        case "logged":
          return `A hook logged: ${event.message.replace(/[.]$/, "")}.`;
        case "passed":
          return "The block hook let it pass.";
        case "blocked":
          return `A hook blocked the call: ${event.message.replace(/[.]$/, "")}.`;
        case "redacted":
          return `A hook redacted ${event.replacements} ${event.replacements === 1 ? "value" : "values"}.`;
        case "unchanged":
          return "The redact hook changed nothing.";
        case "failed":
          return "A hook could not redact safely, so the result was replaced.";
      }
      break;
    case "tool_finished":
      if (event.reused)
        return `${event.tool_name} was reused from an earlier call.`;
      return event.result.is_error
        ? `${event.tool_name} returned an error.`
        : `${event.tool_name} returned ${num(Array.from(event.result.content).length)} characters.`;
    case "tool_result_truncated":
      return `Cut the result from ${num(event.original_chars)} to ${num(event.kept_chars)} characters.`;
    case "loop_checked":
      return event.decision === "continue"
        ? `Turn ${event.turn} done; going round again.`
        : `Stopping: ${event.reason ? reasons[event.reason] : "the run ended"}.`;
    case "run_finished":
      return statusText[event.status];
  }
}
