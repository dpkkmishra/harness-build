import { Check, ChevronDown, Download, Monitor, Moon, Sun } from "lucide-react";
import { Select } from "radix-ui";
import { useEffect, useState } from "react";
import type { HarnessDefinition } from "@/generated/harness-builder";
import {
  connection,
  cycleTheme,
  edited,
  loadCatalog,
  selectHarness,
  update,
  useWorkbench,
} from "@/lib/store";
import { DiscardDialog, NewHarnessDialog } from "./editor/HarnessDialogs";
import { Button, IconButton } from "./ui/controls";
export function Mark() {
  return (
    <svg viewBox="0 0 32 32" aria-hidden="true" className="mark">
      <rect width="32" height="32" rx="9" fill="var(--blue)" />
      <g fill="none" stroke="var(--on-blue)" strokeWidth="2.4">
        <rect x="7" y="8" width="13" height="12" rx="4" />
        <rect x="12" y="13" width="13" height="12" rx="4" />
      </g>
    </svg>
  );
}
function MenuGroup({
  label,
  items,
}: {
  label: string;
  items: HarnessDefinition[];
}) {
  if (!items.length) return null;
  return (
    <Select.Group>
      <Select.Label className="menu-label">{label}</Select.Label>
      {items.map((item) => (
        <Select.Item key={item.id} value={item.id}>
          <Select.ItemText>{item.name}</Select.ItemText>
          <small>{item.description}</small>
          <Select.ItemIndicator>
            <Check size={14} />
          </Select.ItemIndicator>
        </Select.Item>
      ))}
    </Select.Group>
  );
}
export function TopBar() {
  const catalog = useWorkbench((state) => state.catalog);
  const definition = useWorkbench((state) => state.definition);
  const status = useWorkbench((state) => state.connection);
  const hello = useWorkbench((state) => state.hello);
  const theme = useWorkbench((state) => state.theme);
  const origin = useWorkbench((state) => state.origin);
  const saved = useWorkbench((state) => state.saved);
  const dirty = useWorkbench(edited);
  const [creating, setCreating] = useState(false);
  useEffect(() => {
    if (!dirty) return;
    // Browsers supply their own text and button labels for tab-close confirmation.
    const beforeUnload = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = true;
    };
    window.addEventListener("beforeunload", beforeUnload);
    return () => window.removeEventListener("beforeunload", beforeUnload);
  }, [dirty]);
  const ThemeIcon = { system: Monitor, light: Sun, dark: Moon }[theme];
  return (
    <header className="topbar">
      <h1>
        <Mark />
        Harness Builder
      </h1>
      <div className="harness-picker">
        <span>Harness</span>
        <Select.Root
          value={origin?.definition.id ?? "unsaved-draft"}
          onValueChange={selectHarness}
        >
          <Select.Trigger aria-label="Harness" className="select-trigger">
            <Select.Value placeholder="Choose harness">
              {definition?.name}
            </Select.Value>
            {dirty && <small className="edited-mark">Edited</small>}
            <ChevronDown size={14} />
          </Select.Trigger>
          <Select.Portal>
            <Select.Content className="menu" position="popper" sideOffset={6}>
              <Select.Viewport>
                <MenuGroup label="Showcase" items={catalog?.presets ?? []} />
                <MenuGroup
                  label="Yours"
                  items={saved.map((entry) => entry.definition)}
                />
              </Select.Viewport>
            </Select.Content>
          </Select.Portal>
        </Select.Root>
        <Button disabled={!definition} onClick={() => setCreating(true)}>
          New
        </Button>
        {creating && <NewHarnessDialog close={() => setCreating(false)} />}
        <DiscardDialog />
      </div>
      <div className="session-status">
        <div className="connection">
          <span className={`dot ${status === "Connected" ? "ok" : ""}`} />
          {status}
          {status === "Offline" && (
            <button
              type="button"
              onClick={() =>
                definition ? connection.connect() : void loadCatalog()
              }
            >
              Reconnect
            </button>
          )}
        </div>
        {hello && (
          <span className="quota">{hello.runs_left} questions left</span>
        )}
      </div>
      <Button
        onClick={() => update({ exportOpen: true })}
        disabled={!definition}
      >
        <Download size={14} />
        Export
      </Button>
      <IconButton label={`Theme: ${theme}. Change theme`} onClick={cycleTheme}>
        <ThemeIcon size={17} />
      </IconButton>
    </header>
  );
}
