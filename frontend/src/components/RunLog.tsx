import { ChevronDown, ChevronUp, List, ListTree } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { type NodeId, stations } from "@/lib/graph";
import type { Snapshot } from "@/lib/snapshot";
import { inspectStep, useWorkbench } from "@/lib/store";
import { Chip, IconButton } from "./ui/controls";

const filters: Record<string, NodeId[]> = {
  All: [],
  "Sub-agents": ["sub_agent"],
  Cache: ["cache"],
  Retrieval: ["retrieve", "check_answer"],
  Voice: ["listen", "speak"],
  Context: ["compaction", "build_context", "truncate_result"],
  Model: ["call_model"],
  Tools: ["run_tool", "route_tool"],
  Permissions: ["permission_gate"],
  Hooks: ["hook_before", "hook_after"],
};
export function RunLog({
  view,
  collapsed,
  toggle,
}: {
  view: Snapshot;
  collapsed: boolean;
  toggle: () => void;
}) {
  const [filter, setFilter] = useState("All");
  const selected = useWorkbench((s) => s.playback.playhead);
  const container = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const row = container.current?.querySelector<HTMLElement>(
      `[data-index="${selected}"]`,
    );
    row?.scrollIntoView?.({ block: "nearest" });
  }, [selected]);
  return (
    <section className="sheet log-panel">
      <div className="panel-title">
        <ListTree size={17} />
        <h2>Run log</h2>
        <span className="counter">{view.reachedRowCount}</span>
        <IconButton
          label={collapsed ? "Expand log" : "Collapse log"}
          aria-expanded={!collapsed}
          onClick={toggle}
        >
          {collapsed ? <ChevronUp /> : <ChevronDown />}
        </IconButton>
      </div>
      {!collapsed && (
        <>
          <div className="filters">
            {Object.keys(filters).map((name) => (
              <button
                type="button"
                key={name}
                aria-pressed={name === filter}
                onClick={() => setFilter(name)}
              >
                {name}
              </button>
            ))}
          </div>
          <div className="log-scroll" ref={container}>
            {view.reachedRowCount ? (
              <table className="log-table">
                <thead>
                  <tr>
                    <th>#</th>
                    <th>Elapsed</th>
                    <th>Node</th>
                    <th>Event</th>
                  </tr>
                </thead>
                <tbody>
                  {view.rows
                    .slice(0, view.reachedRowCount)
                    .filter(
                      (row) =>
                        filter === "All" ||
                        (filter === "Sub-agents" &&
                          row.childIndex !== undefined) ||
                        (row.node
                          ? filters[filter].includes(row.node)
                          : filter === "Context"),
                    )
                    .map((row) => (
                      <tr
                        key={row.index}
                        data-index={row.index}
                        data-node={row.node}
                        data-current={row.index === selected}
                        onClick={() => inspectStep(row.index)}
                      >
                        <td>{row.index + 1}</td>
                        <td>{row.event.elapsed_ms} ms</td>
                        <td>
                          <Chip tone={row.tone}>
                            {row.node
                              ? stations[row.node].name
                              : "Instructions"}
                          </Chip>
                        </td>
                        <td>
                          <button type="button">
                            {row.childIndex !== undefined &&
                              `${row.delegation?.start.agent}: `}
                            {row.sentence}
                          </button>
                        </td>
                      </tr>
                    ))}
                </tbody>
              </table>
            ) : (
              <div className="empty-log">
                <List size={22} />
                <p>Nothing has run yet. Pick a question and press Ask.</p>
              </div>
            )}
          </div>
        </>
      )}
    </section>
  );
}
