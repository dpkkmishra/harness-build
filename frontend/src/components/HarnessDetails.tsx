import { ChevronDown } from "lucide-react";
import { type ReactNode, useEffect, useRef } from "react";
import type { Catalog, HarnessDefinition } from "@/generated/harness-builder";
import { problemSection, type Section } from "@/lib/checks";
import { partPaths, switchPart } from "@/lib/draft";
import { quantity } from "@/lib/graph";
import { allProblems, editDraft, update, useWorkbench } from "@/lib/store";
import { DraftActions } from "./editor/DraftActions";
import {
  Choice,
  DefinitionContext,
  Field,
  useDefinition,
} from "./editor/Fields";
import {
  Compaction,
  Limits,
  Retrieval,
  Skills,
  Tools,
  Voice,
} from "./editor/Parts";
import { RulesAndHooks } from "./editor/RulesAndHooks";
import {
  AnswerCache,
  FinishChecks,
  InstructionFiles,
  PermissionShortcuts,
} from "./editor/RunPolicies";
import { SubAgents } from "./editor/SubAgents";

const explanations: Record<Exclude<Section, "Harness">, string> = {
  Instructions:
    "These instructions accompany every question sent to the model.",
  Tools: "Choose which tools the model can call to answer a question.",
  Skills: "The model can read these instructions when a question needs them.",
  Plan: "The model keeps a checklist with one tool. Every update repeats the whole plan back, and compaction carries it, so the plan is never lost and earlier messages are never changed.",
  "Finish checks":
    "Check the plan and required tool results before accepting an answer.",
  "Answer cache":
    "Reuse a stored answer when a question matches a previous one.",
  "Sub-agents":
    "A sub-agent works on one task in its own context and returns only its final message. It follows this harness's permission rules and hooks, and cannot start sub-agents itself.",
  Permissions: "Rules decide whether a tool can run or needs your permission.",
  Hooks:
    "Hooks inspect tool calls or change their results before the model sees them.",
  Compaction:
    "Shorten the conversation history when it grows past the trigger.",
  Truncation: "Choose which parts of long tool results to keep.",
  Retrieval: "Search the handbook for passages to include with the question.",
  Voice: "Set how the harness handles spoken questions and answers.",
  Limits: "Bound the size of a reply and the work the harness can do.",
};
function Problems({ section }: { section: Section }) {
  const problems = useWorkbench((state) => state.problems);
  return problems
    .filter((problem) => problemSection(problem.path) === section)
    .map((problem) => (
      <p
        className="field-error"
        id={`problem-${problem.path}`}
        key={problem.path + problem.message}
      >
        {problem.path} {problem.message}
      </p>
    ));
}
function Part({
  name,
  summary,
  enabled,
  children,
}: {
  name: Exclude<Section, "Harness">;
  summary: string;
  enabled?: boolean;
  children: ReactNode;
}) {
  const definition = useDefinition();
  const open = useWorkbench((state) => state.editorSection === name);
  const count = useWorkbench(
    (state) =>
      allProblems(state).filter(
        (problem) => problemSection(problem.path) === name,
      ).length,
  );
  return (
    <section id={`editor-${name.replaceAll(" ", "-")}`}>
      <div className="part-header">
        <h3>
          <button
            type="button"
            aria-label={name}
            aria-expanded={open}
            aria-controls={`part-${name.replaceAll(" ", "-")}`}
            onClick={() => update({ editorSection: open ? null : name })}
          >
            <ChevronDown size={15} />
            {name}
          </button>
        </h3>
        {enabled !== undefined && name in partPaths && (
          <label className="part-switch">
            <input
              type="checkbox"
              role="switch"
              aria-checked={enabled}
              aria-label={name}
              checked={enabled}
              onChange={(event) => {
                const part = name as keyof typeof partPaths;
                editDraft(
                  switchPart(definition, part, event.target.checked),
                  `${partPaths[part]}.enabled`,
                );
              }}
            />
            {enabled ? "On" : "Off"}
          </label>
        )}
      </div>
      {!open && <small>{summary}</small>}
      {count > 0 && (
        <small className="field-error">
          {count} {count === 1 ? "problem" : "problems"}
        </small>
      )}
      {open && (
        <div className="part-body" id={`part-${name.replaceAll(" ", "-")}`}>
          <p>{explanations[name]}</p>
          <Problems section={name} />
          {children}
        </div>
      )}
    </section>
  );
}
export function HarnessDetails({
  definition,
  catalog,
}: {
  definition: HarnessDefinition;
  catalog: Catalog;
}) {
  const section = useWorkbench((state) => state.editorSection);
  const jump = useWorkbench((state) => state.jump);
  const editor = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (jump && section)
      editor.current
        ?.querySelector(`#editor-${section.replaceAll(" ", "-")}`)
        ?.scrollIntoView?.({ block: "start" });
  }, [jump, section]);
  const { compaction, truncation } = definition.context;
  return (
    <DefinitionContext.Provider value={definition}>
      <div className="inspector-content harness-editor" ref={editor}>
        <div className="part-body" id="editor-Harness">
          <Field path="name" label="Name" />
          <Field path="description" label="Description" kind="textarea" />
          <Problems section="Harness" />
          <DraftActions />
        </div>
        <Part
          name="Instructions"
          summary={[
            quantity(
              Array.from(definition.context.system_prompt).length,
              "character",
            ),
            ...(definition.context.instruction_files.length
              ? [quantity(definition.context.instruction_files.length, "file")]
              : []),
          ].join(", ")}
        >
          <Field
            path="context.system_prompt"
            kind="textarea"
            count
            label="System prompt"
          />
          <InstructionFiles />
        </Part>
        <Part
          name="Tools"
          summary={`${quantity(definition.tools.enabled.length, "tool")} enabled`}
        >
          <Tools catalog={catalog} />
        </Part>
        <Part
          name="Skills"
          summary={`${quantity(definition.skills.enabled.length, "skill")} enabled`}
        >
          <Skills catalog={catalog} />
        </Part>
        <Part
          name="Plan"
          enabled={definition.plan.enabled}
          summary={`Up to ${quantity(definition.plan.max_steps, "step")}`}
        >
          <Field path="plan.max_steps" label="Most steps" kind="number" />
        </Part>
        <Part
          name="Sub-agents"
          summary={
            definition.sub_agents.offered.length
              ? quantity(definition.sub_agents.offered.length, "sub-agent")
              : "None"
          }
        >
          <SubAgents catalog={catalog} />
        </Part>
        <Part
          name="Permissions"
          summary={
            quantity(definition.permissions.rules.length, "rule") +
            ", " +
            (definition.permissions.default === "deny"
              ? "refuse"
              : definition.permissions.default) +
            " by default"
          }
        >
          <PermissionShortcuts catalog={catalog} />
          <RulesAndHooks path="permissions.rules" />
        </Part>
        <Part
          name="Hooks"
          summary={quantity(definition.tools.hooks.length, "hook")}
        >
          <RulesAndHooks path="tools.hooks" />
        </Part>
        <Part
          name="Finish checks"
          summary={
            [
              ...(definition.finish.require_plan_done ? ["Plan finished"] : []),
              ...definition.finish.require_tools,
            ].join(", ") || "No checks required"
          }
        >
          <FinishChecks />
        </Part>
        <Part
          name="Compaction"
          enabled={compaction.enabled}
          summary={`Over ${quantity(compaction.trigger_tokens, "token")}`}
        >
          <Compaction />
        </Part>
        <Part
          name="Truncation"
          enabled={truncation.enabled}
          summary={quantity(truncation.max_result_chars, "character")}
        >
          <Field
            kind="number"
            path="context.truncation.max_result_chars"
            label="Longest tool result (characters)"
          />
          <Choice
            path="context.truncation.keep"
            label="Keep"
            options={{
              head: "The start",
              head_and_tail: "The start and the end",
            }}
          />
        </Part>
        <Part
          name="Answer cache"
          enabled={definition.cache.enabled}
          summary={
            definition.cache.match === "exact"
              ? "Same question only"
              : `By meaning, ${Math.round(definition.cache.min_similarity * 100)}% floor`
          }
        >
          <AnswerCache />
        </Part>
        <Part
          name="Retrieval"
          enabled={definition.retrieval.enabled}
          summary={`${definition.retrieval.mode} search, keep ${definition.retrieval.keep}`}
        >
          <Retrieval />
        </Part>
        <Part
          name="Voice"
          enabled={definition.voice.enabled}
          summary={`${Math.round(definition.voice.min_confidence * 100)}% confidence floor`}
        >
          <Voice />
        </Part>
        <Part
          name="Limits"
          summary={
            quantity(definition.loop.max_turns, "turn") +
            ", " +
            quantity(definition.model.max_output_tokens, "reply token")
          }
        >
          <Limits />
        </Part>
      </div>
    </DefinitionContext.Provider>
  );
}
