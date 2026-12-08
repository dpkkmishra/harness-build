import type {
  ChildEvent,
  HarnessEvent,
  PermissionRequested,
  SubAgentStarted,
} from "@/generated/harness-builder";
import { type Answers, total } from "./describe";

export type PermissionNotice = PermissionRequested & {
  agent?: string;
  callerId?: string;
  outerSeq?: number;
};

export function permissionNotice(event: HarnessEvent): PermissionNotice | null {
  if (event.type === "permission_requested") return event;
  if (
    event.type !== "agent_event" ||
    event.event.type !== "permission_requested"
  )
    return null;
  return {
    ...event.event,
    outerSeq: event.seq,
    agent: event.agent,
    callerId: event.tool_use_id,
  };
}
export function permissionKey(request: {
  tool_use_id: string;
  callerId?: string;
}) {
  return request.callerId === undefined
    ? request.tool_use_id
    : JSON.stringify([request.callerId, request.tool_use_id]);
}
export function delegationId(event?: HarnessEvent) {
  return event && "agent" in event ? event.tool_use_id : null;
}
export type Delegation = {
  start: SubAgentStarted;
  events: ChildEvent[];
  indices: number[];
  answers: Record<string, boolean>;
  mainContext: number;
};
type Position = { delegation: Delegation; playhead: number; turn: number };

// Keep the caller's playback indices alongside the child's independent timeline.
export function delegationPositions(
  events: readonly HarnessEvent[],
  answers: Answers,
) {
  const positions = new Map<number, Position>();
  let delegation: Delegation | undefined;
  let mainContext = 0;
  let turn = 1;
  for (const [index, event] of events.entries()) {
    if (event.type === "context_built") mainContext = total(event.tokens);
    if (event.type === "agent_started") {
      delegation = {
        start: event,
        events: [],
        indices: [],
        answers: {},
        mainContext,
      };
      turn = 1;
    }
    if (!delegation || delegationId(event) !== delegation.start.tool_use_id)
      continue;
    if (event.type === "agent_event") {
      const inner = event.event;
      delegation.events.push(inner);
      delegation.indices.push(index);
      if ("turn" in inner && inner.turn !== null) turn = inner.turn;
      if (inner.type === "permission_requested") {
        const key = permissionKey({
          callerId: event.tool_use_id,
          tool_use_id: inner.tool_use_id,
        });
        if (Object.hasOwn(answers, key))
          delegation.answers[inner.tool_use_id] = answers[key];
      }
    }
    positions.set(index, {
      delegation,
      playhead: delegation.events.length - 1,
      turn,
    });
    if (event.type === "agent_finished") delegation = undefined;
  }
  return positions;
}
