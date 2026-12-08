import { type Layout, type NodeId, stations } from "@/lib/graph";

const visitingOrder = Object.keys(stations);

export function segment(
  layout: Layout,
  from: NodeId | null,
  to: NodeId | null,
): string {
  if (!from || !to || from === to) return "";
  const { positions, track } = layout;
  const { left, top, right, bottom, radius } = track;
  const start = positions[from];
  const end = positions[to];
  let path = `M${start.x} ${start.y}`;
  if (from === "sub_agent") {
    if (to === "run_tool") return `${path} V${end.y}`;
    return `${segment(layout, from, "run_tool")} ${segment(layout, "run_tool", to)}`;
  }
  if (to === "sub_agent") {
    if (from === "run_tool") return `${path} V${end.y}`;
    return `${segment(layout, from, "run_tool")} ${segment(layout, "run_tool", to)}`;
  }
  if (from === "call_model" && to === "loop_control") return layout.shortcut;
  if (from === "call_model" && to === "check_answer") return layout.toCheck;
  if (from === "check_answer" && to === "loop_control") return layout.fromCheck;
  if (
    from === "cache" &&
    (to === "speak" || to === "answer") &&
    layout.enabled.has("retrieve")
  )
    return `${path} H${layout.rail + 82} V${end.y} H${end.x}`;
  if (from === "listen" && to === "speak")
    return `${path} V${layout.entrance} H${left} V${end.y} H${end.x}`;
  if (start.x === layout.rail && end.x === layout.rail)
    return `${path} V${end.y}`;
  if (start.x === layout.rail) {
    if (layout.entrance !== top)
      path += ` V${layout.entrance} H${left} V${top + radius} Q${left} ${top} ${left + radius} ${top}`;
    return `${path} H${end.x}`;
  }
  if (end.x === layout.rail) {
    if (from !== "loop_control") path = segment(layout, from, "loop_control");
    return `${path} H${end.x} V${end.y}`;
  }
  // Walk clockwise through any corners between the two enabled stations.
  const edge = ({ x, y }: typeof start) => {
    if (y === top) return 0;
    if (x === right) return 1;
    if (y === bottom) return 2;
    return 3;
  };
  const corners = [
    `H${right - radius} Q${right} ${top} ${right} ${top + radius}`,
    `V${bottom - radius} Q${right} ${bottom} ${right - radius} ${bottom}`,
    `H${left + radius} Q${left} ${bottom} ${left} ${bottom - radius}`,
    `V${top + radius} Q${left} ${top} ${left + radius} ${top}`,
  ];
  const wraps = visitingOrder.indexOf(to) < visitingOrder.indexOf(from);
  const lastSide = edge(end) + (wraps ? 4 : 0);
  for (let side = edge(start); side < lastSide; side++) {
    path += ` ${corners[side % 4]}`;
  }
  return `${path} L${end.x} ${end.y}`;
}

export function Track({
  layout,
  from,
  to,
  next,
  selected,
  predecessor,
  duration,
}: {
  layout: Layout;
  from: NodeId | null;
  to: NodeId | null;
  next: NodeId | null;
  selected: NodeId | null;
  predecessor: NodeId | null;
  duration: number;
}) {
  const { artSize, track, positions } = layout;
  const { left, top, right, bottom, radius } = track;
  const traveled = segment(layout, from, to);
  const travel = segment(layout, to, next);
  const questionSpur = `M${layout.rail} ${positions.question.y} V${layout.entrance} H${layout.entrance === top ? left + radius : left}`;
  const highlight =
    selected === "question"
      ? questionSpur
      : segment(layout, predecessor, selected);
  return (
    <svg
      width={artSize.width}
      height={artSize.height}
      className="track-art"
      aria-hidden="true"
    >
      <g fill="none" stroke="var(--track)" strokeWidth="2">
        <rect
          x={left}
          y={top}
          width={right - left}
          height={bottom - top}
          rx={radius}
        />
        <path
          d={`${questionSpur} M${left} ${positions.loop_control.y} H${layout.rail} V${positions.answer.y}`}
        />
        {layout.enabled.has("sub_agent") && (
          <path d={segment(layout, "run_tool", "sub_agent")} />
        )}
        <path d={layout.shortcut} strokeDasharray="6 6" />
        {layout.enabled.has("cache") && (
          <path
            d={segment(
              layout,
              "cache",
              layout.enabled.has("speak") ? "speak" : "answer",
            )}
            strokeDasharray="6 6"
          />
        )}
      </g>
      <text
        x={positions.check_answer.x}
        y={
          positions.check_answer.y +
          (layout.enabled.has("check_answer") ? 39 : 22)
        }
        textAnchor="middle"
        className="shortcut-label"
      >
        no tool call
      </text>
      <g fill="none" stroke="var(--blue)" strokeWidth="3">
        {traveled && <path d={traveled} />}
        {highlight && highlight !== traveled && <path d={highlight} />}
      </g>
      {travel && (
        <circle
          key={travel + duration}
          r="5"
          fill="var(--blue)"
          className="packet"
          style={{
            offsetPath: `path("${travel}")`,
            animationDuration: `${duration * 0.7}ms`,
            animationDelay: `${duration * 0.3}ms`,
          }}
        />
      )}
    </svg>
  );
}
