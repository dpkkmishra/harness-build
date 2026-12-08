import type {
  HarnessDefinition,
  HookOutput,
  NodeKind,
} from "@/generated/harness-builder";

/** A count with its noun: "1 rule", "2 rules", "4,000 tokens". */
export const quantity = (count: number, noun: string) =>
  `${count.toLocaleString("en-US")} ${noun}${count === 1 ? "" : "s"}`;

export type NodeId =
  | Exclude<NodeKind, "hook">
  | "hook_before"
  | "hook_after"
  | "sub_agent"
  | "question"
  | "answer";
export type Kind = "terminal" | "backbone" | "slot";
type Station = {
  name: string;
  kind: Kind;
  width?: number;
};
export const stations = {
  question: { name: "Question", kind: "terminal" },
  listen: { name: "Listen", kind: "slot" },
  cache: { name: "Cache", kind: "slot" },
  retrieve: { name: "Retrieve", kind: "slot" },
  compaction: { name: "Compaction", kind: "slot", width: 160 },
  build_context: { name: "Build context", kind: "backbone" },
  call_model: { name: "Call model", kind: "backbone" },
  route_tool: { name: "Route tool", kind: "backbone" },
  permission_gate: { name: "Permission gate", kind: "backbone" },
  hook_before: { name: "Before hooks", kind: "slot" },
  run_tool: { name: "Run tool", kind: "backbone" },
  sub_agent: { name: "Sub-agent", kind: "slot", width: 160 },
  hook_after: { name: "After hooks", kind: "slot" },
  truncate_result: { name: "Truncation", kind: "slot", width: 160 },
  check_answer: { name: "Check answer", kind: "slot" },
  loop_control: { name: "Loop control", kind: "backbone" },
  speak: { name: "Speak", kind: "slot" },
  answer: { name: "Answer", kind: "terminal" },
} as const satisfies Record<NodeId, Station>;

type Point = { x: number; y: number };
export const layouts = {
  wide: {
    rail: 76,
    track: { left: 270, top: 70, right: 990, bottom: 430, radius: 36 },
    artSize: { width: 1092, height: 480 },
    label: { left: 443, top: 253, width: 390 },
    positions: {
      compaction: { x: 388, y: 70 },
      build_context: { x: 570, y: 70 },
      call_model: { x: 810, y: 70 },
      route_tool: { x: 990, y: 250 },
      permission_gate: { x: 880, y: 430 },
      hook_before: { x: 710, y: 430 },
      run_tool: { x: 545, y: 430 },
      hook_after: { x: 380, y: 430 },
      truncate_result: { x: 270, y: 350 },
      loop_control: { x: 270, y: 262 },
    },
  },
  tall: {
    rail: 76,
    track: { left: 270, top: 70, right: 750, bottom: 590, radius: 36 },
    artSize: { width: 860, height: 660 },
    label: { left: 365, top: 433, width: 290 },
    positions: {
      compaction: { x: 388, y: 70 },
      build_context: { x: 610, y: 70 },
      call_model: { x: 750, y: 200 },
      route_tool: { x: 750, y: 330 },
      permission_gate: { x: 750, y: 460 },
      hook_before: { x: 620, y: 590 },
      run_tool: { x: 430, y: 590 },
      hook_after: { x: 270, y: 500 },
      truncate_result: { x: 270, y: 410 },
      loop_control: { x: 270, y: 300 },
    },
  },
};
type Arrangement = (typeof layouts)[keyof typeof layouts];
const midpoint = (first: Point, second: Point): Point => ({
  x: (first.x + second.x) / 2,
  y: (first.y + second.y) / 2,
});
const coordinates = (point: Point) => `${point.x} ${point.y}`;

export function stationLayout(base: Arrangement, enabled: ReadonlySet<NodeId>) {
  const { rail } = base;
  let entrance = base.track.top;
  const entrySlot = (id: NodeId) => {
    if (enabled.has(id)) entrance += 60;
    return { x: rail, y: entrance };
  };
  const listen = entrySlot("listen");
  const cache = entrySlot("cache");
  const retrieve = entrySlot("retrieve");
  // Leave a six-unit gap between the input and output slots.
  const offset = Math.max(0, entrance + 50 - base.positions.loop_control.y);
  const track = {
    ...base.track,
    top: base.track.top + offset,
    bottom: base.track.bottom + offset,
  };
  const positions = { ...base.positions };
  for (const id of Object.keys(positions) as (keyof typeof positions)[]) {
    const point = positions[id];
    positions[id] = { ...point, y: point.y + offset };
  }
  const model = positions.call_model;
  const control = positions.loop_control;
  const onTop = model.y === track.top;
  const bend = {
    x: onTop ? model.x : model.x - (model.x - control.x) / 3,
    y: onTop ? model.y + 125 : model.y,
  };
  const approach = { x: control.x + 150, y: track.top + 30 };
  // Split the original cubic at its midpoint so both trips follow the same shortcut.
  const first = midpoint(model, bend);
  const middle = midpoint(bend, approach);
  const last = midpoint(approach, control);
  const before = midpoint(first, middle);
  const after = midpoint(middle, last);
  const check = midpoint(before, after);
  const curve = (
    start: Point,
    firstControl: Point,
    secondControl: Point,
    end: Point,
  ) =>
    `M${coordinates(start)} C${coordinates(firstControl)} ${coordinates(secondControl)} ${coordinates(end)}`;
  return {
    ...base,
    track,
    artSize: {
      ...base.artSize,
      height:
        base.artSize.height + offset + (enabled.has("sub_agent") ? 80 : 0),
    },
    label: { ...base.label, top: base.label.top + offset },
    entrance,
    enabled,
    shortcut: curve(model, bend, approach, control),
    toCheck: curve(model, first, before, check),
    fromCheck: curve(check, after, last, control),
    positions: {
      ...positions,
      sub_agent: { x: positions.run_tool.x, y: positions.run_tool.y + 80 },
      question: { x: rail, y: base.track.top },
      listen,
      cache,
      retrieve,
      check_answer: check,
      speak: { x: rail, y: control.y },
      answer: { x: rail, y: control.y + (enabled.has("speak") ? 60 : 0) },
    },
  };
}
export type Layout = ReturnType<typeof stationLayout>;
export const sizes = {
  terminal: [104, 36],
  slot: [132, 44],
  backbone: [176, 64],
} as const;
export function stationSize(id: NodeId): readonly [number, number] {
  const spec: Station = stations[id];
  const [width, height] = sizes[spec.kind];
  return [spec.width ?? width, height];
}
export function hookSlot(h: HookOutput) {
  return h.type === "block" || (h.type === "log" && h.when === "before_tool")
    ? "hook_before"
    : "hook_after";
}
export function hasCitationCheck(definition: HarnessDefinition) {
  return definition.retrieval.enabled && definition.retrieval.require_citations;
}
export function graphNodes(definition: HarnessDefinition) {
  const slots = definition.tools.hooks.map(hookSlot);
  return (Object.keys(stations) as NodeId[]).filter((id) => {
    switch (id) {
      case "sub_agent":
        return definition.sub_agents.offered.length > 0;
      case "listen":
      case "speak":
        return definition.voice.enabled;
      case "cache":
        return definition.cache.enabled;
      case "retrieve":
        return definition.retrieval.enabled;
      case "check_answer":
        return (
          hasCitationCheck(definition) ||
          definition.finish.require_plan_done ||
          definition.finish.require_tools.length > 0
        );
      case "hook_before":
      case "hook_after":
        return slots.includes(id);
      case "compaction":
        return definition.context.compaction.enabled;
      case "truncate_result":
        return definition.context.truncation.enabled;
      default:
        return true;
    }
  });
}
export function setting(id: NodeId, definition: HarnessDefinition): string {
  switch (id) {
    case "cache":
      return definition.cache.match === "exact"
        ? "exact match"
        : `by meaning, ${Math.round(definition.cache.min_similarity * 100)}%`;
    case "listen":
      return `needs ${Math.round(definition.voice.min_confidence * 100)}% or more`;
    case "retrieve":
      return `${definition.retrieval.mode}, keep ${definition.retrieval.keep}`;
    case "check_answer":
      return hasCitationCheck(definition)
        ? "citations required"
        : "finish checks";
    case "speak":
      return `${definition.voice.max_spoken_chars} characters`;
    case "sub_agent": {
      const agents = definition.sub_agents.offered;
      const names = agents.map((agent) => agent.name).join(", ");
      return names.length <= 22 ? names : quantity(agents.length, "sub-agent");
    }
    case "build_context":
      return [
        "System",
        "tools",
        "history",
        ...definition.context.instruction_files.slice(0, 1),
      ].join(", ");
    case "call_model":
      return "Scripted model";
    case "route_tool":
      return quantity(definition.tools.enabled.length, "enabled tool");
    case "permission_gate":
      return `${quantity(definition.permissions.rules.length, "rule")}, ${definition.permissions.default} default`;
    case "run_tool":
      return "Execute tool call";
    case "loop_control":
      return `Up to ${quantity(definition.loop.max_turns, "turn")}`;
    case "compaction":
      return `over ${quantity(definition.context.compaction.trigger_tokens, "token")}`;
    case "truncate_result":
      return `over ${quantity(definition.context.truncation.max_result_chars, "character")}`;
    case "hook_before":
    case "hook_after":
      return definition.tools.hooks
        .filter((h) => hookSlot(h) === id)
        .map((h) => h.type)
        .filter((t, i, a) => a.indexOf(t) === i)
        .join(", ");
    default:
      return "";
  }
}
