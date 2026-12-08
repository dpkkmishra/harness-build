import { useState } from "react";
import type { Catalog } from "@/generated/harness-builder";
import { fieldAt } from "@/lib/checks";
import {
  permissionShortcut,
  type Shortcut,
  setRequiredTool,
  shortcuts,
} from "@/lib/draft";
import { editDraft, editList } from "@/lib/store";
import { Button } from "../ui/controls";
import { Choice, Field, Toggle, useDefinition } from "./Fields";
import { Modal } from "./HarnessDialogs";

export function InstructionFiles() {
  const definition = useDefinition();
  const path = "context.instruction_files";
  const files = definition.context.instruction_files;
  return (
    <fieldset>
      <legend>Project instruction files</legend>
      <p>Files are read from the demo workspace, which includes AGENTS.md.</p>
      {Array.from(files.keys(), (index) => (
        <div key={`file-${index}`}>
          <Field path={`${path}.${index}`} label={`File name ${index + 1}`} />
          <div className="editor-actions">
            <Button
              disabled={index === 0}
              onClick={() => editList(path, "up", index)}
            >
              Move up
            </Button>
            <Button
              disabled={index + 1 === files.length}
              onClick={() => editList(path, "down", index)}
            >
              Move down
            </Button>
            <Button onClick={() => editList(path, "remove", index)}>
              Remove
            </Button>
          </div>
        </div>
      ))}
      <Button
        disabled={
          files.length >= (fieldAt(definition, path).shape.maxItems ?? Infinity)
        }
        onClick={() => editList(path, "add")}
      >
        Add file
      </Button>
    </fieldset>
  );
}

export function PermissionShortcuts({ catalog }: { catalog: Catalog }) {
  const definition = useDefinition();
  const [pending, setPending] = useState<Shortcut | null>(null);
  const count = definition.permissions.rules.length;
  function replace(shortcut: Shortcut) {
    editDraft(permissionShortcut(definition, catalog, shortcut), "permissions");
    setPending(null);
  }
  return (
    <div className="editor-actions">
      {shortcuts.map((shortcut) => (
        <Button
          key={shortcut}
          onClick={() => (count ? setPending(shortcut) : replace(shortcut))}
        >
          {shortcut}
        </Button>
      ))}
      {pending && (
        <Modal
          title={`Replace your ${count} ${count === 1 ? "rule" : "rules"}?`}
          close={() => setPending(null)}
        >
          <div className="editor-actions">
            <Button onClick={() => setPending(null)}>Cancel</Button>
            <Button className="primary" onClick={() => replace(pending)}>
              Replace
            </Button>
          </div>
        </Modal>
      )}
    </div>
  );
}

export function FinishChecks() {
  const definition = useDefinition();
  const required: readonly string[] = definition.finish.require_tools;
  const path = "finish.require_tools";
  const limit = fieldAt(definition, path).shape.maxItems ?? Infinity;
  return (
    <>
      <Toggle
        path="finish.require_plan_done"
        label="Require the plan to be finished"
      />
      <fieldset>
        <legend>Tools that must have passed</legend>
        {definition.tools.enabled.map((name) => (
          <label key={name} className="editor-check">
            <input
              type="checkbox"
              checked={required.includes(name)}
              disabled={!required.includes(name) && required.length >= limit}
              onChange={(event) =>
                editDraft(
                  setRequiredTool(definition, name, event.target.checked),
                  path,
                )
              }
            />
            {name}
          </label>
        ))}
      </fieldset>
      <Field
        path="finish.max_send_backs"
        label="Maximum send-backs"
        kind="number"
      />
    </>
  );
}

export function AnswerCache() {
  return (
    <>
      <Choice
        path="cache.match"
        label="Match"
        options={{ exact: "The same question only", semantic: "By meaning" }}
      />
      <Field
        path="cache.min_similarity"
        label="Similarity floor"
        kind="percent"
      />
      <small>
        Questions that differ in one key word often score above 90%. Keep this
        high.
      </small>
      <Toggle
        path="cache.guard_details"
        label="Numbers and negations must agree"
      />
      <Field
        path="cache.ttl_seconds"
        label="Keep answers for (seconds)"
        kind="number"
      />
      <Toggle
        path="cache.store_tool_answers"
        label="Store answers that used a tool"
      />
    </>
  );
}
