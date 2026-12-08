import {
  Background,
  Controls,
  ReactFlow,
  ReactFlowProvider,
  useNodesInitialized,
  useReactFlow,
  ViewportPortal,
} from "@xyflow/react";
import { GitFork } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { graphNodes, layouts, stationLayout, stationSize } from "@/lib/graph";
import type { LoopView, Snapshot } from "@/lib/snapshot";
import { dispatch, useWorkbench } from "@/lib/store";
import { type FlowStation, Station } from "./Station";
import { Track } from "./Track";

const nodeTypes = { station: Station };
// React Flow treats a unitless number as pixels.
const fit = { padding: "28px", minZoom: 0.12, maxZoom: 1.25 } as const;
function Diagram({
  center,
  view,
  canTick,
  delay,
}: {
  view: LoopView;
  center: string;
  canTick: boolean;
  delay: number;
}) {
  const playback = useWorkbench((state) => state.playback);
  const outcome = useWorkbench((state) => state.outcome);
  const container = useRef<HTMLDivElement>(null);
  const { fitView, setCenter } = useReactFlow();
  const [size, setSize] = useState({ width: 0, height: 0 });
  useEffect(() => {
    const element = container.current;
    if (!element) return;
    const observer = new ResizeObserver(([entry]) => {
      const { width, height } = entry.contentRect;
      setSize({ width, height });
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  const arrangement = size.width >= 980 ? "wide" : "tall";
  const layout = useMemo(
    () =>
      stationLayout(layouts[arrangement], new Set(graphNodes(view.definition))),
    [arrangement, view.definition],
  );
  const nodes = useMemo(
    () =>
      Array.from(view.nodes, ([id, station]): FlowStation => {
        const position = layout.positions[id];
        const [width, height] = stationSize(id);
        return {
          id,
          type: "station",
          position: { x: position.x - width / 2, y: position.y - height / 2 },
          width,
          height,
          data: {
            station: id,
            view: station,
            selected: id === view.selectedNode,
            selectedStep: view.selectedStep,
            enterAgent: id === "sub_agent" && !!view.currentDelegation,
          },
        };
      }),
    [view, layout],
  );
  const followed = view.selectedNode ?? view.activeNode;
  const measured = useNodesInitialized();
  useEffect(() => {
    if (!measured || !size.width || !size.height) return;
    if (size.width >= 640 || !followed) {
      void fitView(fit);
      return;
    }
    const position = layout.positions[followed];
    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    void setCenter(position.x, position.y, {
      zoom: 0.9,
      duration: still ? 0 : 260,
    });
  }, [followed, layout, measured, size, fitView, setCenter]);
  const budget = view.definition.loop.token_budget;
  const ended =
    view.status ||
    (!playback.receiving &&
    playback.playhead === playback.events.length - 1 &&
    outcome &&
    outcome !== "finished"
      ? { stopped: "Stopped", timed_out: "Timed out", failed: "Run failed" }[
          outcome
        ]
      : "");
  return (
    <div className="diagram" data-layout={arrangement} ref={container}>
      <ReactFlow<FlowStation>
        nodes={nodes}
        edges={[]}
        nodeTypes={nodeTypes}
        fitView
        fitViewOptions={fit}
        minZoom={0.12}
        maxZoom={2.5}
        nodesDraggable={false}
        nodesConnectable={false}
        elementsSelectable={false}
        nodesFocusable={false}
        panOnDrag
        zoomOnScroll
        attributionPosition="bottom-left"
        panActivationKeyCode={null}
      >
        <Background gap={20} size={1.4} color="var(--track)" />
        <ViewportPortal>
          <Track
            key={playback.playhead}
            layout={layout}
            selected={view.selectedNode}
            predecessor={view.predecessor}
            from={view.previousNode}
            to={view.activeNode}
            next={canTick ? view.nextNode : null}
            duration={delay}
          />
          <div className="loop-center" style={layout.label}>
            <strong className={view.activeNode ? "turn" : ""}>{center}</strong>
            <p title={view.sentence}>{view.sentence}</p>
            {ended && ended !== view.sentence && <small>{ended}</small>}
            {budget !== null && (
              <small className="budget">
                {view.usedTokens.toLocaleString("en-US")} of{" "}
                {budget.toLocaleString("en-US")} tokens used
              </small>
            )}
          </div>
        </ViewportPortal>
        <Controls
          position="bottom-right"
          orientation="horizontal"
          showInteractive={false}
          fitViewOptions={fit}
        />
      </ReactFlow>
    </div>
  );
}
export function LoopCanvas({
  view,
  canTick,
  delay,
}: {
  view: Snapshot;
  canTick: boolean;
  delay: number;
}) {
  const playback = useWorkbench((state) => state.playback);
  const pending = useWorkbench((s) => s.pending);
  return (
    <section
      className="sheet canvas-panel"
      aria-label="Harness loop"
      data-active-node={view.canvas.activeNode ?? ""}
      data-selected-node={view.canvas.selectedNode ?? undefined}
      data-turn={view.canvas.turn}
      data-nested={view.nested || undefined}
    >
      <div className="panel-title">
        <GitFork size={18} />
        <h2>Harness loop</h2>
        {view.currentDelegation && (
          <div
            className="question-source loop-switch"
            role="radiogroup"
            aria-label="Displayed loop"
          >
            {[true, false].map((mainLoop) => (
              <label key={String(mainLoop)}>
                <input
                  type="radio"
                  name="displayed-loop"
                  checked={mainLoop === !view.nested}
                  onChange={() => dispatch({ type: "chooseLoop", mainLoop })}
                />
                <span>
                  {mainLoop ? "Main loop" : view.currentDelegation?.start.agent}
                </span>
              </label>
            ))}
          </div>
        )}
        <span className="canvas-status">
          <i className={`dot ${playback.mode === "playing" ? "blue" : ""}`} />
          {pending
            ? "Awaiting permission"
            : {
                idle: "Ready to run",
                playing: "Playing",
                paused: "Paused",
                ended: "Ended",
              }[playback.mode]}
        </span>
      </div>
      {view.nested && (
        <p className="nested-caption">
          {view.currentDelegation?.start.agent} works in its own context. Only
          its final message returns.
        </p>
      )}
      <ReactFlowProvider>
        <Diagram
          view={view.canvas}
          center={view.center}
          canTick={canTick}
          delay={delay}
        />
      </ReactFlowProvider>
      <div className="legend">
        <span>
          <i className="legend-node" />
          Harness step
        </span>
        <span>
          <i className="legend-slot" />
          Optional slot
        </span>
        <span>
          <i className="legend-active" />
          Active step
        </span>
      </div>
    </section>
  );
}
