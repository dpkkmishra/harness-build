import { useState } from "react";
import {
  allProblems,
  deleteDraft,
  discardDraft,
  edited,
  saveDraft,
  useWorkbench,
} from "@/lib/store";
import { Button } from "../ui/controls";
import { useDefinition } from "./Fields";
import { Modal, NameField } from "./HarnessDialogs";

export function DraftActions() {
  const definition = useDefinition();
  const dirty = useWorkbench(edited);
  const saved = useWorkbench((state) => state.origin?.kind === "saved");
  const blocked = useWorkbench(
    (state) => state.checking || allProblems(state).length > 0,
  );
  const error = useWorkbench((state) => state.saveError);
  const [dialog, setDialog] = useState<"save" | "delete" | null>(null);
  const [name, setName] = useState("");
  const close = () => setDialog(null);
  return (
    <>
      <div className="editor-actions">
        <Button
          disabled={!dirty || !saved || blocked}
          onClick={() => saveDraft()}
        >
          Save
        </Button>
        <Button
          onClick={() => {
            setName(definition.name);
            setDialog("save");
          }}
        >
          Save as new
        </Button>
        {dirty && <Button onClick={discardDraft}>Discard changes</Button>}
        {saved && <Button onClick={() => setDialog("delete")}>Delete</Button>}
      </div>
      <small>Saved in this browser only.</small>
      {error && !dialog && <p role="alert">{error}</p>}
      {dialog === "save" && (
        <Modal title="Save as new" close={close}>
          <NameField name={name} change={setName} />
          {error && <p role="alert">{error}</p>}
          <div className="editor-actions">
            <Button onClick={close}>Cancel</Button>
            <Button
              className="primary"
              disabled={blocked || !name.trim()}
              onClick={() => {
                if (saveDraft(name.trim())) close();
              }}
            >
              Save
            </Button>
          </div>
        </Modal>
      )}
      {dialog === "delete" && (
        <Modal title={`Delete ${definition.name}?`} close={close}>
          <div className="editor-actions">
            <Button onClick={close}>Cancel</Button>
            <Button
              className="primary"
              onClick={() => {
                deleteDraft();
                close();
              }}
            >
              Delete
            </Button>
          </div>
        </Modal>
      )}
    </>
  );
}
