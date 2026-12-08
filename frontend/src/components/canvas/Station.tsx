import type { Node, NodeProps } from "@xyflow/react";
import {
  BookOpen,
  Braces,
  CheckCheck,
  CircuitBoard,
  CornerDownLeft,
  Database,
  FileStack,
  Filter,
  GitBranch,
  GitFork,
  ListChecks,
  LogIn,
  LogOut,
  Mic,
  Repeat2,
  ShieldCheck,
  Volume2,
  Wrench,
} from "lucide-react";
import { type NodeId, stations } from "@/lib/graph";
import type { StationView } from "@/lib/snapshot";
import { dispatch, inspectStation } from "@/lib/store";
export const icons = {
  question: CornerDownLeft,
  listen: Mic,
  cache: Database,
  retrieve: BookOpen,
  check_answer: ListChecks,
  speak: Volume2,
  answer: CheckCheck,
  compaction: FileStack,
  build_context: Braces,
  call_model: CircuitBoard,
  route_tool: GitBranch,
  permission_gate: ShieldCheck,
  hook_before: LogIn,
  run_tool: Wrench,
  sub_agent: GitFork,
  hook_after: LogOut,
  truncate_result: Filter,
  loop_control: Repeat2,
};
export type FlowStation = Node<
  {
    station: NodeId;
    view: StationView;
    selected: boolean;
    selectedStep: number | null;
    enterAgent?: boolean;
  },
  "station"
>;
export function Station({ data }: { data: NodeProps<FlowStation>["data"] }) {
  const { station: id, view } = data;
  const station = stations[id];
  const Icon = icons[id];
  return (
    <button
      type="button"
      className={`station ${station.kind} station-${id}`}
      data-state={view.state}
      data-selected={data.selected || undefined}
      onClick={() =>
        data.enterAgent
          ? dispatch({ type: "chooseLoop", mainLoop: false })
          : inspectStation(id, view.latest)
      }
      aria-label={[station.name, view.detail].filter(Boolean).join(" ")}
      title={[station.name, view.detail].filter(Boolean).join(": ")}
    >
      {data.selected && (
        <span
          key={data.selectedStep ?? id}
          className="selection-pulse"
          aria-hidden="true"
        />
      )}
      <span className="station-name">
        <Icon size={station.kind === "slot" ? 16 : 19} />
        {station.name}
      </span>
      {view.detail && <span className="station-detail">{view.detail}</span>}
    </button>
  );
}
