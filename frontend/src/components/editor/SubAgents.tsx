import type { Catalog } from "@/generated/harness-builder";
import { fieldAt } from "@/lib/checks";
import { editList, useWorkbench } from "@/lib/store";
import { Button } from "../ui/controls";
import { Field, useDefinition } from "./Fields";
import { CatalogChoices } from "./Parts";

const path = "sub_agents.offered";
function AgentFields({ index, catalog }: { index: number; catalog: Catalog }) {
  const offered = useDefinition().sub_agents.offered;
  const prefix = `${path}.${index}`;
  const missing = offered[index].tools.filter(
    (name) => !catalog.tools.some((tool) => tool.name === name),
  );
  const problem = useWorkbench((state) => state.rejected[`${prefix}.tools`]);
  return (
    <fieldset className="list-item">
      <legend>{offered[index].name}</legend>
      <Field path={`${prefix}.name`} label="Name" />
      <Field
        path={`${prefix}.description`}
        label="When to use it"
        kind="textarea"
        rows={3}
      />
      <Field
        path={`${prefix}.system_prompt`}
        label="Instructions"
        kind="textarea"
      />
      <Field path={`${prefix}.max_turns`} label="Turn limit" kind="number" />
      <details>
        <summary>Tools ({offered[index].tools.length})</summary>
        <CatalogChoices
          part="tools"
          agentIndex={index}
          items={[
            ...catalog.tools,
            ...missing.map((name) => ({
              name,
              description: "Not in this catalog",
            })),
          ]}
        />
        {problem && <small className="field-error">{problem.message}</small>}
      </details>
      <div className="editor-actions">
        <Button
          disabled={index === 0}
          onClick={() => editList(path, "up", index)}
        >
          Move up
        </Button>
        <Button
          disabled={index === offered.length - 1}
          onClick={() => editList(path, "down", index)}
        >
          Move down
        </Button>
        <Button onClick={() => editList(path, "remove", index)}>Remove</Button>
      </div>
    </fieldset>
  );
}
export function SubAgents({ catalog }: { catalog: Catalog }) {
  const definition = useDefinition();
  const offered = definition.sub_agents.offered;
  const full = offered.length === fieldAt(definition, path).shape.maxItems;
  return (
    <>
      <p>
        Tool results follow this harness's truncation settings. Permission
        questions come to you, and tokens count against the same budget.
      </p>
      {Array.from(offered.keys(), (index) => (
        <AgentFields key={`agent-${index}`} index={index} catalog={catalog} />
      ))}
      <Button disabled={full} onClick={() => editList(path, "add")}>
        Add sub-agent
      </Button>
      {full && <small>A harness can offer up to five sub-agents.</small>}
      <Field
        path="sub_agents.max_runs"
        label="Runs per question"
        kind="number"
      />
      <small>
        A missing task, an unknown sub-agent or a call past this limit returns
        an error without starting a sub-agent. A sub-agent that stops early also
        returns an error.
      </small>
    </>
  );
}
