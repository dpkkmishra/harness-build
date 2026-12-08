import type { Catalog } from "@/generated/harness-builder";
import { setSelection } from "@/lib/draft";
import { editDraft, editField, useWorkbench } from "@/lib/store";
import { Button } from "../ui/controls";
import { Choice, Field, Toggle, useDefinition } from "./Fields";

export function CatalogChoices({
  items,
  part,
  agentIndex,
}: {
  agentIndex?: number;
  items: { name: string; description: string; read_only?: boolean }[];
  part: "tools" | "skills";
}) {
  const definition = useDefinition();
  const enabledNames: readonly string[] =
    agentIndex === undefined
      ? definition[part].enabled
      : definition.sub_agents.offered[agentIndex].tools;
  function select(names: string[], enabled: boolean) {
    editDraft(
      setSelection(definition, part, names, enabled, agentIndex),
      agentIndex === undefined
        ? `${part}.enabled`
        : `sub_agents.offered.${agentIndex}.tools`,
    );
  }
  return (
    <>
      {part === "tools" && (
        <div className="editor-actions">
          <Button
            onClick={() =>
              select(
                items.map((item) => item.name),
                true,
              )
            }
          >
            Enable all
          </Button>
          <Button
            onClick={() =>
              select(
                items.map((item) => item.name),
                false,
              )
            }
          >
            Clear
          </Button>
        </div>
      )}
      {items.map((item) => (
        <label className="catalog-choice" key={item.name}>
          <input
            type="checkbox"
            aria-label={item.name}
            checked={enabledNames.includes(item.name)}
            onChange={(event) => select([item.name], event.target.checked)}
          />
          <span>
            {item.name}{" "}
            {item.read_only && <span className="chip">read-only</span>}
            {item.description && <small>{item.description}</small>}
          </span>
        </label>
      ))}
    </>
  );
}
type CatalogPart = "tools" | "skills";
function UnlistedChoices({
  catalog,
  part,
}: {
  catalog: Catalog;
  part: CatalogPart;
}) {
  const enabled: readonly string[] = useDefinition()[part].enabled;
  const listed = new Set(catalog[part].map((item) => item.name));
  const missing = [...new Set(enabled)].filter((name) => !listed.has(name));
  return (
    missing.length > 0 && (
      <fieldset>
        <legend>Not in this catalog</legend>
        <CatalogChoices
          part={part}
          items={missing.map((name) => ({ name, description: "" }))}
        />
      </fieldset>
    )
  );
}
export function Skills({ catalog }: { catalog: Catalog }) {
  return (
    <>
      <CatalogChoices part="skills" items={catalog.skills} />
      <UnlistedChoices part="skills" catalog={catalog} />
      <SelectionProblem part="skills" />
    </>
  );
}
function SelectionProblem({ part }: { part: CatalogPart }) {
  const error = useWorkbench((state) => state.rejected[`${part}.enabled`]);
  return error && <small className="field-error">{error.message}</small>;
}
export function Tools({ catalog }: { catalog: Catalog }) {
  const groups = new Map<string, Catalog["tools"]>();
  for (const tool of catalog.tools) {
    const heading = {
      function: "Functions",
      api: `API actions (${tool.source})`,
      mcp: `MCP tools (${tool.source})`,
      skill: "Skill tools",
      plan: "Plan tools",
      agent: "Sub-agent tools",
    }[tool.kind];
    groups.set(heading, [...(groups.get(heading) ?? []), tool]);
  }
  return (
    <>
      {Array.from(groups, ([heading, tools]) => (
        <fieldset key={heading}>
          <legend>{heading}</legend>
          <CatalogChoices part="tools" items={tools} />
        </fieldset>
      ))}
      <UnlistedChoices part="tools" catalog={catalog} />
      <SelectionProblem part="tools" />
      <Toggle
        path="tools.reuse_results"
        label="Reuse results of read-only tools"
      />
      <Choice
        label="When a tool is not enabled"
        path="tools.on_unknown_tool"
        options={{ error_result: "Tell the model", stop: "Stop the run" }}
      />
    </>
  );
}
export function Compaction() {
  return (
    <>
      <Field
        kind="number"
        path="context.compaction.trigger_tokens"
        label="Trigger (tokens)"
      />
      <Field
        kind="number"
        path="context.compaction.keep_last_messages"
        label="Messages to keep"
      />
      <Toggle
        path="context.compaction.keep_question"
        label="Keep the question"
      />
    </>
  );
}
export function Retrieval() {
  return (
    <>
      <Choice
        label="Search mode"
        path="retrieval.mode"
        options={{ keyword: "Keyword", vector: "Vector", hybrid: "Hybrid" }}
      />
      <Toggle
        label="Also search a keywords-only form"
        path="retrieval.rewrite"
      />
      <Field
        kind="number"
        path="retrieval.top_k"
        label="Candidates per search"
      />
      <Toggle label="Re-rank" path="retrieval.rerank" />
      <Field kind="number" path="retrieval.keep" label="Passages kept" />
      <Field kind="score" path="retrieval.min_score" label="Score floor" />
      <Toggle label="Citations required" path="retrieval.require_citations" />
      <Choice
        label="Uncited answer"
        path="retrieval.on_ungrounded"
        options={{ flag: "Flag the answer", retry: "Retry once" }}
      />
    </>
  );
}
export function Voice() {
  return (
    <>
      <Field
        kind="percent"
        path="voice.min_confidence"
        label="Confidence floor"
      />
      <Field
        kind="number"
        path="voice.max_spoken_chars"
        label="Longest spoken answer (characters)"
      />
      <Field path="voice.filler" label="Filler sentence" />
    </>
  );
}
export function Limits() {
  const budget = useDefinition().loop.token_budget;
  return (
    <>
      <Choice
        label="Model adapter"
        path="model.adapter"
        options={{ scripted: "Scripted", hosted: "Hosted", own_key: "Own key" }}
      />
      <Field
        kind="number"
        path="model.max_output_tokens"
        label="Longest reply (tokens)"
      />
      <Toggle
        path="model.cache_prompt"
        label="Mark the prompt for the provider's cache"
      />
      <Field kind="number" path="loop.max_turns" label="Turns" />
      <label className="editor-check budget-switch">
        <input
          type="checkbox"
          role="switch"
          aria-checked={budget !== null}
          checked={budget !== null}
          onChange={(event) =>
            editField("loop.token_budget", event.target.checked ? 8000 : null)
          }
        />
        Token budget
      </label>
      {budget !== null && (
        <Field kind="number" path="loop.token_budget" label="Budget (tokens)" />
      )}
    </>
  );
}
