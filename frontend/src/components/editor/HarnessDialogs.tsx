import { Dialog } from "radix-ui";
import { type ReactNode, useEffect, useRef, useState } from "react";
import type {
  DefinitionProblem,
  HarnessDefinition,
} from "@/generated/harness-builder";
import { nameLimit, readExportedDefinition } from "@/lib/checks";
import { blankHarness } from "@/lib/draft";
import {
  checkedProblems,
  confirmSwitch,
  createDraft,
  update,
  useWorkbench,
} from "@/lib/store";
import { Button } from "../ui/controls";

export function Modal({
  title,
  close,
  children,
}: {
  title: string;
  close: () => void;
  children: ReactNode;
}) {
  const opener = useRef<HTMLElement | null>(null);
  return (
    <Dialog.Root
      open
      onOpenChange={(open) => {
        if (!open) close();
      }}
    >
      <Dialog.Portal>
        <Dialog.Overlay className="overlay" />
        <Dialog.Content
          aria-describedby={undefined}
          className="dialog harness-dialog"
          onOpenAutoFocus={() => {
            opener.current =
              document.activeElement instanceof HTMLElement
                ? document.activeElement
                : null;
          }}
          onCloseAutoFocus={(event) => {
            if (opener.current?.isConnected) {
              event.preventDefault();
              opener.current.focus();
            }
          }}
        >
          <Dialog.Title>{title}</Dialog.Title>
          {children}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
export function DiscardDialog() {
  const pending = useWorkbench((state) => state.pendingSwitch);
  const name = useWorkbench((state) => state.definition?.name);
  const close = () => update({ pendingSwitch: null });
  return (
    pending && (
      <Modal title={`Discard your changes to ${name}?`} close={close}>
        <div className="editor-actions">
          <Button onClick={close}>Keep editing</Button>
          <Button className="primary" onClick={confirmSwitch}>
            Discard
          </Button>
        </div>
      </Modal>
    )
  );
}
export function NameField({
  name,
  change,
}: {
  name: string;
  change: (value: string) => void;
}) {
  return (
    <label className="editor-field">
      Name
      <input
        value={name}
        maxLength={nameLimit}
        onChange={(event) => change(event.target.value)}
      />
    </label>
  );
}

export function NewHarnessDialog({ close }: { close: () => void }) {
  const catalog = useWorkbench((state) => state.catalog);
  const saved = useWorkbench((state) => state.saved);
  const [name, setName] = useState("");
  const [mode, setMode] = useState("Blank");
  const [source, setSource] = useState(catalog?.presets[0]?.id ?? "");
  const [json, setJson] = useState("");
  const [problems, setProblems] = useState<DefinitionProblem[]>([]);
  const [busy, setBusy] = useState(false);
  const request = useRef<AbortController | null>(null);
  const file = useRef<HTMLInputElement>(null);
  useEffect(() => () => request.current?.abort(), []);
  const sources = [
    ...(catalog?.presets ?? []),
    ...saved.map((entry) => entry.definition),
  ];
  function invalidate() {
    request.current?.abort();
    setBusy(false);
    setProblems([]);
  }
  async function create() {
    invalidate();
    const controller = new AbortController();
    request.current = controller;
    let definition: HarnessDefinition;
    if (mode === "From exported JSON") {
      const imported = readExportedDefinition(json);
      if (!imported.definition) {
        setProblems(imported.problems);
        return;
      }
      definition = imported.definition;
    } else if (mode === "Copy of") {
      const selected = sources.find((item) => item.id === source);
      if (!selected) return;
      definition = selected;
    } else definition = blankHarness(name.trim());
    const candidate = { ...definition, name: name.trim() || definition.name };
    if (mode === "From exported JSON") {
      setBusy(true);
      const issues = await checkedProblems(candidate, controller.signal);
      if (controller.signal.aborted) return;
      setBusy(false);
      if (issues.length) {
        setProblems(issues);
        return;
      }
    }
    createDraft(candidate);
    close();
  }
  return (
    <Modal title="New harness" close={close}>
      <NameField
        name={name}
        change={(value) => {
          invalidate();
          setName(value);
        }}
      />
      <fieldset>
        <legend>Start with</legend>
        {["Blank", "Copy of", "From exported JSON"].map((value) => (
          <label className="editor-check" key={value}>
            <input
              type="radio"
              name="new-source"
              checked={mode === value}
              onChange={() => {
                invalidate();
                setMode(value);
              }}
            />
            {value}
          </label>
        ))}
      </fieldset>
      {mode === "Copy of" && (
        <label className="editor-field">
          Harness to copy
          <select
            value={source}
            onChange={(event) => setSource(event.target.value)}
          >
            {sources.map((item) => (
              <option value={item.id} key={item.id}>
                {item.name}
              </option>
            ))}
          </select>
        </label>
      )}
      {mode === "From exported JSON" && (
        <>
          <label className="editor-field">
            Exported JSON
            <textarea
              rows={7}
              value={json}
              onChange={(event) => {
                invalidate();
                setJson(event.target.value);
              }}
            />
          </label>
          <input
            ref={file}
            type="file"
            aria-label="JSON file"
            accept=".json,application/json"
            hidden
            onChange={async (event) => {
              const selected = event.target.files?.[0];
              if (!selected) return;
              invalidate();
              const controller = new AbortController();
              request.current = controller;
              setBusy(true);
              try {
                const content = await selected.text();
                if (!controller.signal.aborted) setJson(content);
              } catch {
                if (!controller.signal.aborted)
                  setProblems([
                    { path: "", message: "Could not read this file." },
                  ]);
              } finally {
                if (!controller.signal.aborted) setBusy(false);
              }
            }}
          />
          <Button onClick={() => file.current?.click()}>Choose file</Button>
        </>
      )}
      {problems.length > 0 && (
        <ul role="alert">
          {problems.map((problem) => (
            <li key={problem.path + problem.message}>
              {problem.path} {problem.message}
            </li>
          ))}
        </ul>
      )}
      <div className="editor-actions">
        <Button onClick={close}>Cancel</Button>
        <Button
          className="primary"
          disabled={busy || (mode === "Blank" && !name.trim())}
          onClick={() => void create()}
        >
          {busy ? "Checking…" : "Create"}
        </Button>
      </div>
    </Modal>
  );
}
