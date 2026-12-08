"use client";
import { useEffect, useMemo, useState } from "react";
import { snapshot } from "@/lib/snapshot";
import { loadCatalog, shutdown, update, useWorkbench } from "@/lib/store";
import { usePlaybackClock } from "@/lib/use-playback";
import { AskPanel, Unreachable } from "./AskPanel";
import { LoopCanvas } from "./canvas/LoopCanvas";
import { ExportDialog } from "./ExportDialog";
import { Inspector } from "./Inspector";
import { PlaybackBar } from "./PlaybackBar";
import { RunLog } from "./RunLog";
import { TopBar } from "./TopBar";
export function Workbench() {
  const definition = useWorkbench((state) => state.definition);
  const playback = useWorkbench((state) => state.playback);
  const answers = useWorkbench((state) => state.answers);
  const announced = useWorkbench(
    (state) => state.pending?.request ?? state.announcedPermission,
  );
  const panel = useWorkbench((state) => state.panel);
  const error = useWorkbench((state) => state.catalogError);
  const modelLabel = useWorkbench((state) => {
    const source = state.playback.receiving ? state.run?.source : state.source;
    if (source !== "live") return "Scripted model";
    return state.hello?.live_available ? (state.hello.live_model ?? "") : "";
  });
  const [collapsed, setCollapsed] = useState(true);
  const clock = usePlaybackClock();
  useEffect(() => {
    const theme = document.documentElement.dataset.theme;
    update({ theme: theme === "dark" || theme === "light" ? theme : "system" });
    void loadCatalog();
    return shutdown;
  }, []);
  const view = useMemo(
    () =>
      definition
        ? snapshot(
            definition,
            playback.events,
            playback.playhead,
            answers,
            announced,
            modelLabel,
            playback,
          )
        : null,
    [definition, playback, answers, announced, modelLabel],
  );
  return (
    <>
      <TopBar />
      {view && definition ? (
        <main
          className="workbench"
          data-panel={panel}
          data-collapsed={collapsed}
        >
          <AskPanel view={view} />
          <LoopCanvas key={`canvas-${definition.id}`} view={view} {...clock} />
          <PlaybackBar />
          <nav className="mobile-tabs" aria-label="Workbench panels">
            {(["ask", "log", "steps"] as const).map((id) => (
              <button
                type="button"
                key={id}
                // "Ask" is also the name of the main action, so the tab says more.
                aria-label={`${id[0].toUpperCase() + id.slice(1)} panel`}
                aria-pressed={panel === id}
                onClick={() => update({ panel: id })}
              >
                {id[0].toUpperCase() + id.slice(1)}
              </button>
            ))}
          </nav>
          <Inspector view={view} />
          <RunLog
            view={view}
            collapsed={collapsed}
            toggle={() => setCollapsed((c) => !c)}
          />
          <ExportDialog
            key={`export-${definition.id}`}
            definition={definition}
          />
        </main>
      ) : (
        <main className="startup">
          {error ? <Unreachable /> : <p>Loading harnesses…</p>}
        </main>
      )}
    </>
  );
}
