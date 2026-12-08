import { describe, expect, it } from "vitest";
import { segment } from "@/components/canvas/Track";
import { catalog } from "@/test/recordings";
import {
  graphNodes,
  layouts,
  type NodeId,
  quantity,
  setting,
  stationLayout,
  stationSize,
} from "./graph";

const optional = [
  "listen",
  "cache",
  "retrieve",
  "check_answer",
  "speak",
] as const;
const circuit = [
  "compaction",
  "build_context",
  "call_model",
  "route_tool",
  "permission_gate",
  "hook_before",
  "run_tool",
  "hook_after",
  "truncate_result",
  "loop_control",
] as const;
describe.each(Object.entries(layouts))("%s loop", (_name, arrangement) => {
  it.each(Array.from({ length: 2 ** optional.length }, (_, index) => index))(
    "separates stations and follows the track with slot mask %i",
    (mask) => {
      const present = optional.filter((_, bit) => Boolean(mask & (1 << bit)));
      const enabled = new Set<NodeId>([
        "question",
        ...present,
        ...circuit,
        "answer",
      ]);
      const layout = stationLayout(arrangement, enabled);
      const { track, rail, positions } = layout;
      const ids = Array.from(enabled);
      for (const [index, first] of ids.entries()) {
        const [width, height] = stationSize(first);
        for (const second of ids.slice(index + 1)) {
          const [otherWidth, otherHeight] = stationSize(second);
          expect(
            Math.abs(positions[first].x - positions[second].x) >=
              (width + otherWidth) / 2 ||
              Math.abs(positions[first].y - positions[second].y) >=
                (height + otherHeight) / 2,
            `${first} and ${second}`,
          ).toBe(true);
        }
      }
      const inbound = (
        ["question", "listen", "cache", "retrieve"] as const
      ).filter((id) => enabled.has(id));
      for (const [index, id] of inbound.entries()) {
        expect(positions[id]).toEqual({
          x: rail,
          y: arrangement.track.top + index * 60,
        });
        if (index)
          expect(segment(layout, inbound[index - 1], id)).toBe(
            `M${rail} ${positions[inbound[index - 1]].y} V${positions[id].y}`,
          );
      }
      const entrance = positions[inbound[inbound.length - 1]].y;
      expect(layout.entrance).toBe(entrance);
      const join = segment(layout, inbound[inbound.length - 1], "compaction");
      expect(join.endsWith(`H${positions.compaction.x}`)).toBe(true);
      if (entrance !== track.top)
        expect(join).toContain(`H${track.left} V${track.top + track.radius} Q`);
      expect(track.bottom - track.top).toBe(
        arrangement.track.bottom - arrangement.track.top,
      );
      const output = enabled.has("speak") ? "speak" : "answer";
      if (enabled.has("cache")) {
        const bypass = segment(layout, "cache", output);
        expect(bypass).toContain(`V${positions[output].y}`);
        if (enabled.has("retrieve")) expect(bypass).toContain(" H");
      }
      expect(positions[output]).toEqual({
        x: rail,
        y: positions.loop_control.y,
      });
      expect(segment(layout, "loop_control", output)).toContain(`H${rail}`);
      if (output === "speak") {
        expect(positions.answer.y).toBe(positions.speak.y + 60);
        expect(segment(layout, "speak", "answer")).toBe(
          `M${rail} ${positions.speak.y} V${positions.answer.y}`,
        );
      }
      if (enabled.has("check_answer")) {
        // Evaluate the drawn cubic independently of the station placement.
        const [x0, y0, x1, y1, x2, y2, x3, y3] =
          layout.shortcut.match(/[\d.]+/g)?.map(Number) ?? [];
        expect(positions.check_answer).toEqual({
          x: (x0 + 3 * x1 + 3 * x2 + x3) / 8,
          y: (y0 + 3 * y1 + 3 * y2 + y3) / 8,
        });
        const middle = `${positions.check_answer.x} ${positions.check_answer.y}`;
        expect(
          segment(layout, "call_model", "check_answer").endsWith(middle),
        ).toBe(true);
        expect(
          segment(layout, "check_answer", "loop_control").startsWith(
            `M${middle} C`,
          ),
        ).toBe(true);
      }
      expect(segment(layout, "call_model", "loop_control")).toBe(
        layout.shortcut,
      );
      const { left, right, top, bottom, radius } = track;
      const distances = circuit.map((id) => {
        const { x, y } = positions[id];
        const horizontal =
          (y === top || y === bottom) &&
          x >= left + radius &&
          x <= right - radius;
        const vertical =
          (x === left || x === right) &&
          y >= top + radius &&
          y <= bottom - radius;
        expect(horizontal || vertical, id).toBe(true);
        if (y === top) return x - left;
        if (x === right) return right - left + y - top;
        if (y === bottom) return right - left + bottom - top + right - x;
        return 2 * (right - left) + bottom - top + bottom - y;
      });
      expect(distances).toEqual([...distances].sort((a, b) => a - b));
      const lap = circuit
        .map((id, index) =>
          segment(layout, id, circuit[(index + 1) % circuit.length]),
        )
        .join(" ");
      expect(lap.match(/Q/g)).toHaveLength(4);
    },
  );
});

it.each(catalog.presets)(
  "enables the configured stations in order for $name",
  (definition) => {
    const enabled = graphNodes(definition);
    const order: NodeId[] = [
      "question",
      "listen",
      "cache",
      "retrieve",
      ...circuit.slice(0, 7),
      "sub_agent",
      ...circuit.slice(7, -1),
      "check_answer",
      "loop_control",
      "speak",
      "answer",
    ];
    const expected = order.filter((id) => {
      if (id === "listen" || id === "speak") return definition.voice.enabled;
      if (id === "sub_agent") return definition.sub_agents.offered.length > 0;
      if (id === "cache") return definition.cache.enabled;
      if (id === "retrieve") return definition.retrieval.enabled;
      if (id === "check_answer")
        return (
          (definition.retrieval.enabled &&
            definition.retrieval.require_citations) ||
          definition.finish.require_plan_done ||
          definition.finish.require_tools.length > 0
        );
      if (id === "truncate_result")
        return definition.context.truncation.enabled;
      if (id === "compaction") return definition.context.compaction.enabled;
      if (id === "hook_before")
        return definition.tools.hooks.some(
          (hook) =>
            hook.type === "block" ||
            (hook.type === "log" && hook.when === "before_tool"),
        );
      if (id === "hook_after")
        return definition.tools.hooks.some(
          (hook) =>
            hook.type === "redact" ||
            (hook.type === "log" && hook.when === "after_tool"),
        );
      return true;
    });
    expect(enabled).toEqual(expected);
  },
);

it("counts one thing in the singular and groups thousands", () => {
  expect(quantity(1, "rule")).toBe("1 rule");
  expect(quantity(0, "rule")).toBe("0 rules");
  expect(quantity(4000, "token")).toBe("4,000 tokens");
  const [base] = catalog.presets;
  const one = {
    ...base,
    tools: { ...base.tools, enabled: base.tools.enabled.slice(0, 1) },
    permissions: {
      default: "ask" as const,
      rules: base.permissions.rules.slice(0, 1),
    },
    loop: { ...base.loop, max_turns: 1 },
  };
  expect(one.permissions.rules).toHaveLength(1);
  expect(setting("route_tool", one)).toBe("1 enabled tool");
  expect(setting("permission_gate", one)).toBe("1 rule, ask default");
  expect(setting("loop_control", one)).toBe("Up to 1 turn");
  expect(setting("route_tool", base)).toMatch(/^\d+ enabled tools$/);
});

it.each(Object.entries(layouts))(
  "keeps the Sub-agent spur clear with every slot combination in %s",
  (_name, arrangement) => {
    const fixed: NodeId[] = [
      "question",
      "answer",
      "build_context",
      "call_model",
      "route_tool",
      "permission_gate",
      "run_tool",
      "loop_control",
      "sub_agent",
    ];
    const slots = [
      ...optional,
      "hook_before",
      "hook_after",
      "compaction",
      "truncate_result",
    ] as const;
    for (let mask = 0; mask < 2 ** slots.length; mask++) {
      const enabled = new Set<NodeId>([
        ...fixed,
        ...slots.filter((_, bit) => (mask & (1 << bit)) !== 0),
      ]);
      const layout = stationLayout(arrangement, enabled);
      const agent = layout.positions.sub_agent;
      const tool = layout.positions.run_tool;
      expect(segment(layout, "run_tool", "sub_agent")).toBe(
        `M${tool.x} ${tool.y} V${agent.y}`,
      );
      expect(segment(layout, "sub_agent", "run_tool")).toBe(
        `M${agent.x} ${agent.y} V${tool.y}`,
      );
      expect(agent.x).toBe(tool.x);
      const [width, height] = stationSize("sub_agent");
      expect(agent.y - height / 2).toBeGreaterThan(layout.track.bottom);
      expect(agent.y + height / 2).toBeLessThan(layout.artSize.height);
      for (const id of enabled) {
        if (id === "sub_agent") continue;
        const point = layout.positions[id];
        const [otherWidth, otherHeight] = stationSize(id);
        expect(
          Math.abs(agent.x - point.x) >= (width + otherWidth) / 2 ||
            Math.abs(agent.y - point.y) >= (height + otherHeight) / 2,
          id,
        ).toBe(true);
      }
    }
  },
);
