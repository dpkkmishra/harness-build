import { ChevronDown, PanelRight, X } from "lucide-react";
import { Tabs } from "radix-ui";
import { useEffect, useRef } from "react";
import type { Catalog, HarnessEvent } from "@/generated/harness-builder";
import { sectionForStation } from "@/lib/checks";
import { stations } from "@/lib/graph";
import type { LogRow, Snapshot } from "@/lib/snapshot";
import {
  dispatch,
  inspectStep,
  openSection,
  update,
  useWorkbench,
} from "@/lib/store";
import { HarnessDetails } from "./HarnessDetails";
import { Settings } from "./StationSettings";
import { StepDetails } from "./StepDetails";
import { Button, Chip, IconButton, TabList } from "./ui/controls";

function groupSteps(rows: LogRow[]) {
  const groups: { agent?: string; offset: number; rows: LogRow[] }[] = [];
  for (const [position, row] of rows.entries()) {
    const agent =
      row.childIndex === undefined ? undefined : row.delegation?.start.agent;
    const group = groups.at(-1);
    if (group && group.agent === agent) group.rows.push(row);
    else groups.push({ agent, offset: position, rows: [row] });
  }
  return groups;
}

function StepRow({
  row,
  view,
  events,
  moveFocus,
}: {
  row: LogRow;
  view: Snapshot;
  events: HarnessEvent[];
  moveFocus: (direction: number) => void;
}) {
  const child = row.childIndex !== undefined ? row.delegation : undefined;
  const open = row.index === view.openStep;
  return (
    <div>
      {row.heading && <h3 className="turn-heading">{row.heading}</h3>}
      <div className="step-row">
        <button
          type="button"
          className="step-header"
          data-step-index={row.index}
          data-node={row.node}
          aria-expanded={open}
          onClick={() =>
            open &&
            !(child && (!view.nested || view.canvas.selectedNode !== row.node))
              ? dispatch({ type: "closeStep", index: row.index })
              : inspectStep(row.index)
          }
          onKeyDown={(event) => {
            if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
            event.preventDefault();
            moveFocus(event.key === "ArrowDown" ? 1 : -1);
          }}
        >
          <span className="step-number">{row.index + 1}</span>
          <Chip tone={row.tone}>
            {row.node ? stations[row.node].name : "Instructions"}
          </Chip>
          <small>{row.event.elapsed_ms} ms</small>
          <ChevronDown size={14} aria-hidden="true" />
          <span className="step-sentence">{row.sentence}</span>
        </button>
        {open && (
          <>
            <Button
              className="step-edit"
              onClick={() =>
                openSection(
                  row.event.type === "finish_checked"
                    ? "Finish checks"
                    : row.event.type === "plan_updated"
                      ? "Plan"
                      : row.node
                        ? sectionForStation(
                            row.node,
                            child?.start.definition ?? view.definition,
                            !!child,
                          )
                        : "Instructions",
                )
              }
            >
              Edit settings
            </Button>
            <StepDetails
              events={child?.events ?? events}
              index={row.childIndex ?? row.index}
              definition={child?.start.definition ?? view.definition}
              delegation={row.delegation}
            />
          </>
        )}
      </div>
    </div>
  );
}

function Steps({ view, catalog }: { view: Snapshot; catalog: Catalog }) {
  const list = useRef<HTMLDivElement>(null);
  const playback = useWorkbench((state) => state.playback);
  const panel = useWorkbench((state) => state.panel);
  const { openStep, settingsNode, earlierRetrieval } = view;
  const selection = playback.selection;
  useEffect(() => {
    const container = list.current;
    if (!container || (panel !== "steps" && !container.getClientRects().length))
      return;
    if (openStep === null && !settingsNode && !earlierRetrieval) return;
    const index =
      selection && "index" in selection ? selection.index : openStep;
    const target =
      settingsNode || earlierRetrieval
        ? container.firstElementChild
        : container.querySelector(`[data-step-index="${index}"]`)
            ?.parentElement;
    if (!target) return;
    // A long context window may exceed the panel height. Keep its header visible.
    const visible =
      target.clientHeight > container.clientHeight
        ? target.firstElementChild
        : target;
    visible?.scrollIntoView?.({ block: "nearest", inline: "nearest" });
  }, [openStep, settingsNode, earlierRetrieval, selection, panel]);
  return (
    <Tabs.Content value="steps" ref={list}>
      {earlierRetrieval && (
        <section className="settings-card inspector-content">
          <div className="settings-heading">
            <h3>Retrieve · earlier question</h3>
            <IconButton
              label="Close earlier sources"
              onClick={() => dispatch({ type: "closeSettings" })}
            >
              <X />
            </IconButton>
          </div>
          <StepDetails
            events={[earlierRetrieval]}
            index={0}
            definition={view.definition}
          />
        </section>
      )}
      {settingsNode && (
        <div className="settings-card inspector-content">
          <div className="settings-heading">
            <h3>{stations[settingsNode].name}</h3>
            <IconButton
              label="Close station settings"
              onClick={() => dispatch({ type: "closeSettings" })}
            >
              <X />
            </IconButton>
          </div>
          <Button
            onClick={() =>
              openSection(
                sectionForStation(
                  settingsNode,
                  view.canvas.definition,
                  view.nested,
                ),
              )
            }
          >
            Edit settings
          </Button>
          <Settings
            id={settingsNode}
            d={view.canvas.definition}
            catalog={catalog}
          />
        </div>
      )}
      {view.rows.length === 0 && (
        <p className="inspector-content muted">
          Nothing has run yet. Pick a question and press Ask.
        </p>
      )}
      {groupSteps(view.rows).map((group) => {
        const children = group.rows.map((row, offset) => (
          <StepRow
            key={row.index}
            row={row}
            view={view}
            events={playback.events}
            moveFocus={(direction) => {
              const adjacent = view.rows[group.offset + offset + direction];
              if (adjacent)
                list.current
                  ?.querySelector<HTMLButtonElement>(
                    `[data-step-index="${adjacent.index}"]`,
                  )
                  ?.focus();
            }}
          />
        ));
        return group.agent ? (
          <section
            aria-label={`${group.agent} steps`}
            className="nested-step"
            key={group.offset}
          >
            {children}
          </section>
        ) : (
          <div key={group.offset}>{children}</div>
        );
      })}
    </Tabs.Content>
  );
}

export function Inspector({ view }: { view: Snapshot }) {
  const tab = useWorkbench((state) => state.inspectorTab);
  const catalog = useWorkbench((state) => state.catalog);
  if (!catalog) return null;
  return (
    <aside className="sheet inspector" aria-label="Steps">
      <div className="panel-title">
        <PanelRight size={17} />
        <h2>Steps</h2>
      </div>
      <Tabs.Root
        value={tab}
        onValueChange={(value) =>
          update({ inspectorTab: value === "steps" ? "steps" : "harness" })
        }
      >
        <TabList
          label="Step and harness details"
          items={[
            ["steps", "Steps"],
            ["harness", "Harness"],
          ]}
        />
        {tab === "steps" && <Steps view={view} catalog={catalog} />}
        <Tabs.Content value="harness">
          <HarnessDetails definition={view.definition} catalog={catalog} />
        </Tabs.Content>
      </Tabs.Root>
    </aside>
  );
}
