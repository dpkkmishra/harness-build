import type {
  ContextTokens,
  HarnessDefinition,
  HarnessEvent,
  PermissionDecided,
  PlanStep,
  SpeechHeard,
} from "@/generated/harness-builder";
import {
  type Delegation,
  delegationPositions,
  type PermissionNotice,
  permissionKey,
  permissionNotice,
} from "./delegation";
import {
  type Answers,
  decision,
  describe as describeEvent,
  guardMismatch,
  num,
  percentage,
  planProgress,
  routedName,
  seconds,
  total,
} from "./describe";
import { eventNode, proposedPlan } from "./events";
import { graphNodes, type NodeId, setting, stations } from "./graph";
import type { Playback } from "./playback";

export type NodeState =
  | "idle"
  | "visited"
  | "active"
  | "waiting"
  | "refused"
  | "changed";
export type StationView = { state: NodeState; detail: string; latest: number };
export type LogRow = {
  index: number;
  node: NodeId | null;
  event: HarnessEvent;
  sentence: string;
  tone: string;
  turn: number;
  heading?: string;
  delegation?: Delegation;
  childIndex?: number;
};
export type PermissionEntry = {
  request: PermissionNotice;
  decision: PermissionDecided | null;
};
function effect(event: HarnessEvent): NodeState {
  switch (event.type) {
    case "agent_finished":
      return event.status === "completed" ? "visited" : "refused";
    case "cache_checked":
      return guardMismatch(event) ? "changed" : "visited";
    case "finish_checked":
      return { accepted: "visited", sent_back: "changed", flagged: "refused" }[
        event.action
      ] as NodeState;
    case "speech_heard":
      return event.understood ? "visited" : "refused";
    case "context_retrieved":
      return event.passages.length ? "visited" : "changed";
    case "answer_checked":
      return (
        { accepted: "visited", retry: "changed", flagged: "refused" } as const
      )[event.action];
    case "model_failed":
      return "refused";
    case "tool_routed":
      return event.known ? "visited" : "refused";
    case "permission_requested":
      return "waiting";
    case "permission_decided":
      return event.decision === "deny" ? "refused" : "visited";
    case "hook_ran":
      return event.outcome === "failed" || event.outcome === "blocked"
        ? "refused"
        : event.outcome === "redacted"
          ? "changed"
          : "visited";
    case "tool_finished":
      return event.result.is_error ? "refused" : "visited";
    case "tool_result_truncated":
    case "context_compacted":
      return "changed";
    case "run_finished":
      return [
        "unknown_tool",
        "model_error",
        "refused",
        "unclear_speech",
      ].includes(event.status)
        ? "refused"
        : "visited";
    default:
      return "visited";
  }
}
function detail(
  event: HarnessEvent,
  definition: HarnessDefinition,
  answers: Answers,
  events: readonly HarnessEvent[],
  index: number,
) {
  switch (event.type) {
    case "agent_started":
      return `${event.agent}, working`;
    case "agent_finished":
      return `${event.agent}, ${event.status === "completed" ? "reported" : "stopped"}`;
    case "cache_checked": {
      if (event.skipped) return "not used: follow-up";
      const mismatch = guardMismatch(event);
      if (mismatch) return `miss: ${mismatch}`;
      if (event.hit && event.kind === "exact") return "hit, same question";
      const outcome = event.hit ? "hit" : "miss";
      return event.similarity === null
        ? outcome
        : `${outcome}, ${percentage(event.similarity)} alike`;
    }
    case "cache_stored":
      return event.stored ? "stored" : "not stored";
    case "plan_updated":
      return `plan: ${planProgress(event.steps)} done`;
    case "finish_checked":
      return {
        accepted: "finished",
        sent_back: "sent back",
        flagged: "not finished",
      }[event.action];
    case "context_compacted":
      return `removed ${num(event.removed_messages)} messages`;
    case "context_built":
      return `${num(total(event.tokens))} tokens`;
    case "model_called":
      return (
        describeEvent(event).replace("The model ", "").slice(0, -1) +
        (event.prefix.broken_by ? ", prefix reset" : "")
      );
    case "model_failed":
      return event.prefix.broken_by ? "failed, prefix reset" : "failed";
    case "tool_routed":
      if (event.kind === "agent")
        return event.source ? `sub-agent: ${event.source}` : "delegate";
      if (event.kind === "plan") {
        const steps = proposedPlan(event, events, index);
        return steps
          ? `plan: ${planProgress(steps)} done`
          : "plan: update_plan";
      }
      if (event.kind === "skill") return `skill: ${event.source}`;
      if (event.kind === "mcp" || event.kind === "api")
        return `${event.kind.toUpperCase()} ${event.source}: ${routedName(event)}`;
      return event.known ? event.tool_name : "unknown tool";
    case "speech_heard":
      return `${event.understood ? "heard" : "not understood"}, ${percentage(event.confidence)}`;
    case "context_retrieved":
      return event.passages.length
        ? `${event.passages.length} of ${event.candidates} sources`
        : "no sources";
    case "answer_checked":
      return event.action === "accepted"
        ? `cited ${event.citations.map((number) => `[${number}]`).join(" ")}`
        : event.action === "retry"
          ? "sent back"
          : "not cited";
    case "speech_spoken":
      return `spoken, about ${seconds(event.estimated_ms)} s`;
    case "permission_requested":
      return "waiting for you";
    case "permission_decided":
      return decision(event, answers)
        .toLowerCase()
        .split(",")[0]
        .replace(/\.$/, "");
    case "hook_ran":
      return event.outcome === "redacted"
        ? `redacted ${event.replacements}`
        : event.outcome;
    case "tool_finished":
      return `${event.tool_name}, ${event.reused ? "reused" : event.result.is_error ? "error" : "ok"}`;
    case "tool_result_truncated":
      return `cut to ${num(event.kept_chars)}`;
    case "loop_checked":
      return `turn ${event.turn} of ${definition.loop.max_turns}`;
    default:
      return null;
  }
}
function cacheWrite(event: HarnessEvent, checked: boolean) {
  return (
    event.type === "cache_stored" ||
    (checked && event.type === "node_started" && event.node === "cache")
  );
}
function keepsRequestInPlace(event: HarnessEvent, checked: boolean) {
  return (
    cacheWrite(event, checked) ||
    event.type === "instructions_loaded" ||
    event.type === "plan_updated" ||
    (event.type === "speech_spoken" && event.kind === "filler")
  );
}
function tone(node: NodeId | null, event: HarnessEvent, state: NodeState) {
  if (state === "refused") return "stop";
  if (
    state === "waiting" ||
    state === "changed" ||
    (event.type === "run_finished" && event.status !== "completed")
  )
    return "wait";
  if (
    event.type === "permission_decided" ||
    event.type === "tool_finished" ||
    event.type === "run_finished"
  )
    return "ok";
  if (node === "call_model") return "blue";
  if (node === "build_context" || node === "compaction") return "context";
  return "neutral";
}
function stationActivity(node: NodeId, toolName?: string) {
  switch (node) {
    case "call_model":
      return "Calling the model…";
    case "run_tool":
      return toolName ? `Running ${toolName}…` : "Running the tool…";
    case "build_context":
      return "Building context…";
    case "permission_gate":
      return "Checking permission…";
    case "route_tool":
      return "Routing the tool call…";
    case "loop_control":
      return "Checking the loop…";
    default:
      return `${stations[node].name}…`;
  }
}

type Inspection = Pick<Playback, "furthestStep" | "closedStep" | "selection"> &
  Partial<Pick<Playback, "mainLoop">>;
function snapshotLoop(
  definition: HarnessDefinition,
  events: readonly HarnessEvent[],
  playhead: number,
  answers: Answers = {},
  announcedPermission: PermissionNotice | null = null,
  modelLabel = "Scripted model",
  inspection?: Inspection,
) {
  const positions = delegationPositions(events, answers);
  const current = positions.get(playhead);
  const delegations: { index: number; sentence: string }[] = [];
  const nodes = new Map<NodeId, StationView>(
    graphNodes(definition).map((id) => [
      id,
      {
        state: "idle",
        detail: id === "call_model" ? modelLabel : setting(id, definition),
        latest: -1,
      },
    ]),
  );
  let activity = "";
  let usedTokens = 0;
  const toolNames = new Map<string, string>();
  const rows: LogRow[] = [];
  const permissions: PermissionEntry[] = [];
  let activeNode: NodeId | null = null;
  let previousNode: NodeId | null = null;
  let turn = 0;
  let rowTurn = 0;
  let mainHeadingTurn = 0;
  let reachedRowCount = 0;
  let sentence = definition.description;
  let status = "";
  let heard: SpeechHeard | null = null;
  let cached = false;
  let plan: PlanStep[] = [];
  let cacheChecked = false;
  let checkTurn = 0;
  let worstCheck: NodeState = "idle";
  let retrievalStep: number | null = null;
  let spoken: string | null = null;
  let question = "";
  let answer = "";
  let context: ContextTokens | null = null;
  let openPermission: PermissionNotice | null = null;
  // Rewinding keeps previously reached steps available in the disclosure list.
  const furthestStep = Math.max(playhead, inspection?.furthestStep ?? -1);
  for (let index = 0; index <= furthestStep && index < events.length; index++) {
    const event = events[index];
    const node = eventNode(event, events, index);
    if ("turn" in event && event.turn !== null) rowTurn = event.turn;
    const position = positions.get(index);
    const delegation = position?.delegation;
    const inner = event.type === "agent_event" ? event.event : null;
    const childIndex = inner ? position?.playhead : undefined;
    const childTurn = position?.turn ?? 1;
    const rowEvent = inner ?? event;
    const rowNode = inner
      ? eventNode(inner, delegation?.events, childIndex)
      : node;
    const description = inner
      ? describeEvent(inner, delegation?.answers)
      : event.type === "node_started" && node
        ? stations[node].name
        : describeEvent(
            event,
            answers,
            delegation?.start.definition.loop.max_turns,
          );
    if (rowEvent.type !== "node_started") {
      const heading = inner
        ? childIndex === 0 || rows.at(-1)?.turn !== childTurn
          ? `${delegation?.start.agent} · Turn ${childTurn}`
          : undefined
        : rowTurn > 0 && rowTurn !== mainHeadingTurn
          ? `Turn ${rowTurn}`
          : undefined;
      if (!inner) mainHeadingTurn = rowTurn;
      rows.push({
        heading,
        index,
        node: rowNode,
        event: rowEvent,
        sentence: description,
        tone: tone(rowNode, rowEvent, effect(rowEvent)),
        turn: inner ? childTurn : rowTurn,
        delegation,
        childIndex,
      });
    }
    if (index > playhead) continue;
    reachedRowCount = rows.length;
    if (
      event.type === "node_started" &&
      (node === "build_context" || node === "compaction") &&
      event.turn > turn
    ) {
      for (const [id, view] of nodes) {
        if (
          id !== "sub_agent" &&
          id !== "cache" &&
          id !== "listen" &&
          id !== "retrieve" &&
          id !== "speak"
        )
          view.state = "idle";
      }
    }
    if ("turn" in event && event.turn !== null) turn = event.turn;
    const filler = event.type === "speech_spoken" && event.kind === "filler";
    const storing = cacheWrite(event, cacheChecked);
    if (
      node &&
      !keepsRequestInPlace(event, cacheChecked) &&
      node !== activeNode
    ) {
      previousNode = activeNode;
      activeNode = node;
    }
    const view = node && nodes.get(node);
    if (view) {
      const check =
        event.type === "answer_checked" || event.type === "finish_checked";
      if (check && checkTurn !== event.turn) {
        checkTurn = event.turn;
        worstCheck = "idle";
      }
      const state = effect(event);
      const keepCheck =
        check &&
        (worstCheck === "refused" ||
          (worstCheck === "changed" && state === "visited"));
      if (!keepCheck && event.type !== "node_started") view.latest = index;
      if (
        !keepCheck &&
        !storing &&
        (event.type !== "node_started" || view.state === "idle")
      )
        view.state = state;
      if (check && !keepCheck) worstCheck = state;
      if (storing && index === playhead) view.state = "active";
      if (filler) view.state = index === playhead ? "active" : "idle";
      if (!keepCheck && (!filler || index === playhead))
        view.detail =
          inner && event.type === "agent_event"
            ? `${event.agent}, turn ${childTurn}`
            : (detail(event, definition, answers, events, index) ??
              view.detail);
    }
    sentence =
      event.type === "agent_event"
        ? `${event.agent}: ${description}`
        : description;
    if ("tool_name" in event) toolNames.set(event.tool_use_id, event.tool_name);
    activity =
      event.type === "node_started" && node
        ? stationActivity(
            node,
            event.tool_use_id ? toolNames.get(event.tool_use_id) : undefined,
          )
        : sentence;
    const request = permissionNotice(event);
    if (request) {
      openPermission = request;
      permissions.push({ request, decision: null });
    }
    if (rowEvent.type === "permission_decided") {
      const entry = permissions.findLast(
        (item) =>
          item.request.callerId ===
            (inner ? delegation?.start.tool_use_id : undefined) &&
          item.request.tool_use_id === rowEvent.tool_use_id,
      );
      if (entry) {
        entry.decision = rowEvent;
        if (openPermission === entry.request) openPermission = null;
      }
    }
    switch (event.type) {
      case "agent_started":
        delegations.push({ index, sentence: `Handed to ${event.agent}.` });
        break;
      case "agent_finished": {
        const latest = delegations.at(-1);
        if (latest)
          latest.sentence = `${event.agent} ${event.status === "completed" ? "reported back" : "stopped early"}.`;
        break;
      }
      case "instructions_loaded": {
        const first = event.files.find((file) => file.found);
        const contextView = nodes.get("build_context");
        if (contextView)
          contextView.detail = [
            "System",
            "tools",
            "history",
            ...(first ? [first.path] : []),
          ].join(", ");
        break;
      }
      case "cache_checked":
        cacheChecked = true;
        break;
      case "plan_updated":
        plan = event.steps;
        break;
      case "speech_heard":
        heard = event;
        break;
      case "context_retrieved":
        retrievalStep = index;
        break;
      case "run_started":
        turn =
          definition.voice.enabled ||
          definition.cache.enabled ||
          definition.retrieval.enabled
            ? 0
            : 1;
        question = event.question;
        break;
      case "loop_checked":
        usedTokens = event.total_tokens;
        break;
      case "context_built":
        context = event.tokens;
        break;
      case "context_compacted":
        context = event.tokens_after;
        break;
      case "run_finished":
        cached = event.cached;
        spoken = event.spoken ?? null;
        status = sentence;
        answer = event.answer;
        break;
    }
  }
  if (
    announcedPermission &&
    !permissions.some(
      (entry) =>
        permissionKey(entry.request) === permissionKey(announcedPermission),
    )
  ) {
    permissions.push({ request: announcedPermission, decision: null });
  }
  const active = activeNode && nodes.get(activeNode);
  const completedSlot = [
    "agent_finished",
    "cache_checked",
    "finish_checked",
    "speech_heard",
    "context_retrieved",
    "answer_checked",
    "speech_spoken",
  ].includes(events[playhead]?.type);
  if (
    active &&
    !completedSlot &&
    active.state !== "refused" &&
    active.state !== "waiting"
  )
    active.state = "active";
  const selection = inspection?.selection;
  const earlierRetrieval =
    selection && "earlierRetrieval" in selection
      ? selection.earlierRetrieval
      : null;
  const settingsNode =
    selection && "station" in selection ? selection.station : null;
  const selectedStep =
    selection && "index" in selection ? selection.index : null;
  const selectedNode = earlierRetrieval
    ? "retrieve"
    : selectedStep === null
      ? settingsNode
      : events[selectedStep]?.type === "agent_event"
        ? "sub_agent"
        : (rows.find((row) => row.index === selectedStep)?.node ?? null);
  const enabled = Array.from(nodes.keys());
  const selectedEvent = selectedStep === null ? null : events[selectedStep];
  const predecessor =
    selectedEvent?.type === "cache_stored" ||
    (selectedEvent?.type === "speech_spoken" && selectedEvent.kind === "filler")
      ? null
      : selectedNode === activeNode
        ? previousNode
        : selectedNode === "check_answer"
          ? "call_model"
          : selectedNode
            ? (enabled[enabled.indexOf(selectedNode) - 1] ?? null)
            : null;
  const currentStep = rows[reachedRowCount - 1]?.index ?? null;
  const next = events[playhead + 1];
  const nextNode = next
    ? keepsRequestInPlace(next, cacheChecked)
      ? activeNode
      : eventNode(next, events, playhead + 1)
    : null;
  return {
    definition,
    nodes,
    currentDelegation: current?.delegation,
    childPlayhead: current?.playhead ?? -1,
    activeNode,
    nextNode,
    previousNode,
    selectedNode,
    selectedStep,
    settingsNode,
    earlierRetrieval,
    predecessor,
    openStep:
      earlierRetrieval || inspection?.closedStep === currentStep
        ? null
        : currentStep,
    reachedRowCount,
    activity,
    usedTokens,
    turn,
    sentence,
    status,
    rows,
    context,
    transcript: {
      delegations,
      question,
      answer,
      heard,
      spoken,
      cached,
      plan,
      retrievalStep,
      openPermission,
      permissions,
    },
  };
}
export type LoopView = ReturnType<typeof snapshotLoop>;
export function snapshot(
  definition: HarnessDefinition,
  events: readonly HarnessEvent[],
  playhead: number,
  answers: Answers = {},
  announcedPermission: PermissionNotice | null = null,
  modelLabel = "Scripted model",
  inspection?: Inspection,
) {
  const main = snapshotLoop(
    definition,
    events,
    playhead,
    answers,
    announcedPermission,
    modelLabel,
    inspection,
  );
  const delegation = main.currentDelegation;
  let child: LoopView | null = null;
  if (delegation) {
    const index =
      main.selectedStep === null
        ? -1
        : delegation.indices.indexOf(main.selectedStep);
    child = snapshotLoop(
      delegation.start.definition,
      delegation.events,
      main.childPlayhead,
      delegation.answers,
      null,
      modelLabel,
      {
        furthestStep: main.childPlayhead,
        closedStep: null,
        selection:
          index >= 0
            ? { index }
            : main.settingsNode && !inspection?.mainLoop
              ? { station: main.settingsNode }
              : null,
      },
    );
    for (const station of child.nodes.values())
      station.latest = delegation.indices[station.latest] ?? -1;
  }
  const nested = !!child && !inspection?.mainLoop;
  const canvas = nested && child ? child : main;
  const center =
    nested && delegation
      ? `${delegation.start.agent} · Turn ${Math.max(1, canvas.turn)}`
      : canvas.activeNode
        ? canvas.turn > 0
          ? `Turn ${canvas.turn}`
          : "Before the loop"
        : canvas.definition.name;
  return { ...main, child, canvas, nested, center };
}
export type Snapshot = ReturnType<typeof snapshot>;
