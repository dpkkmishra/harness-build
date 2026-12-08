import type {
  Catalog,
  HarnessDefinition,
  HookOutput,
  PermissionRule,
  SubAgent,
} from "@/generated/harness-builder";
import { defaultRunPolicies, defaultSubAgents, fieldAt } from "./checks";
import { definitionKey } from "./conversation";

export type Origin = {
  kind: "showcase" | "saved";
  definition: HarnessDefinition;
} | null;
export function isEdited(definition: HarnessDefinition | null, origin: Origin) {
  return (
    !!definition &&
    (!origin ||
      (definition !== origin.definition &&
        definitionKey(definition) !== definitionKey(origin.definition)))
  );
}
export function blankHarness(name: string): HarnessDefinition {
  return {
    schema_version: 1,
    id: "new-harness",
    name,
    description: "",
    context: {
      system_prompt: "",
      instruction_files: [],
      compaction: {
        enabled: false,
        trigger_tokens: 4000,
        keep_last_messages: 4,
        keep_question: false,
      },
      truncation: { enabled: false, max_result_chars: 2000, keep: "head" },
    },
    ...defaultRunPolicies(),
    sub_agents: defaultSubAgents(),
    model: {
      cache_prompt: false,
      adapter: "scripted",
      max_output_tokens: 1024,
    },
    tools: {
      reuse_results: false,
      enabled: [],
      hooks: [],
      on_unknown_tool: "error_result",
    },
    skills: { enabled: [] },
    permissions: { default: "allow", rules: [] },
    loop: { max_turns: 8, token_budget: null },
    retrieval: {
      enabled: false,
      mode: "hybrid",
      rewrite: false,
      top_k: 8,
      rerank: false,
      keep: 4,
      min_score: 0,
      require_citations: false,
      on_ungrounded: "retry",
    },
    voice: {
      enabled: false,
      min_confidence: 0.6,
      max_spoken_chars: 400,
      filler: "",
    },
  };
}

// Only existing fields can be edited. Lists are replaced as a unit when their order changes.
export function replaceField(
  definition: HarnessDefinition,
  path: string,
  value: unknown,
): HarnessDefinition {
  const result = structuredClone(definition);
  const keys = path.split(".");
  let parent: Record<string, unknown> = result as unknown as Record<
    string,
    unknown
  >;
  for (const key of keys.slice(0, -1)) {
    if (!Object.hasOwn(parent, key)) throw Error("Unknown field");
    parent = parent[key] as Record<string, unknown>;
  }
  const key = keys[keys.length - 1];
  if (!Object.hasOwn(parent, key)) throw Error("Unknown field");
  parent[key] = value;
  return result;
}
export function setSelection(
  definition: HarnessDefinition,
  part: "tools" | "skills",
  names: string[],
  enabled: boolean,
  agentIndex?: number,
) {
  const agent =
    agentIndex === undefined
      ? undefined
      : definition.sub_agents.offered[agentIndex];
  const previous = agent ? agent.tools : definition[part].enabled;
  const next = enabled
    ? [...new Set([...previous, ...names])]
    : previous.filter((name) => !names.includes(name));
  if (agent)
    return replaceField(
      definition,
      `sub_agents.offered.${agentIndex}.tools`,
      next,
    );
  const updated = replaceField(definition, `${part}.enabled`, next);
  if (part === "tools" && !enabled)
    return replaceField(
      updated,
      "finish.require_tools",
      updated.finish.require_tools.filter((name) => !names.includes(name)),
    );
  return updated;
}
export function setRequiredTool(
  definition: HarnessDefinition,
  tool: string,
  required: boolean,
) {
  const current: readonly string[] = definition.finish.require_tools;
  if (current.includes(tool) === required) return definition;
  if (
    required &&
    (!definition.tools.enabled.includes(tool) ||
      current.length >=
        (fieldAt(definition, "finish.require_tools").shape.maxItems ??
          Infinity))
  )
    return definition;
  return replaceField(
    definition,
    "finish.require_tools",
    required ? [...current, tool] : current.filter((name) => name !== tool),
  );
}
export const partPaths = {
  Plan: "plan",
  "Answer cache": "cache",
  Compaction: "context.compaction",
  Truncation: "context.truncation",
  Retrieval: "retrieval",
  Voice: "voice",
} as const;
export function switchPart(
  definition: HarnessDefinition,
  part: keyof typeof partPaths,
  enabled: boolean,
) {
  return replaceField(definition, `${partPaths[part]}.enabled`, enabled);
}
export const newRule = (): PermissionRule => ({
  tool: "*",
  field: null,
  pattern: null,
  decision: "allow",
});
export function newHook(type: HookOutput["type"]): HookOutput {
  switch (type) {
    case "log":
      return {
        type,
        tool: "*",
        when: "before_tool",
        message: "Tool call started",
      };
    case "block":
      return {
        type,
        tool: "*",
        field: null,
        pattern: "*",
        message: "Blocked by a hook.",
      };
    case "redact":
      return {
        type,
        tool: "*",
        detect: ["email"],
        terms: [],
        replacement: "[redacted]",
      };
  }
}
export const shortcuts = [
  "Read only",
  "Ask before changes",
  "Allow changes",
  "Allow everything",
] as const;
export type Shortcut = (typeof shortcuts)[number];
export function permissionShortcut(
  definition: HarnessDefinition,
  catalog: Catalog,
  shortcut: Shortcut,
) {
  const readOnly = new Set(
    catalog.tools.filter((tool) => tool.read_only).map((tool) => tool.name),
  );
  const changes = {
    "Read only": "deny",
    "Ask before changes": "ask",
    "Allow changes": "allow",
    "Allow everything": "allow",
  } as const;
  // Updating the plan and reading a skill change nothing, but they still pass
  // the gate: without a rule each one would stop and ask under an "ask" default.
  const bookkeeping = [
    ...(definition.sub_agents.offered.length ? ["delegate"] : []),
    ...(definition.plan.enabled ? ["update_plan"] : []),
    ...(definition.skills.enabled.length > 0 ? ["load_skill"] : []),
  ];
  const rules = [
    ...Array.from(
      new Set([
        ...definition.tools.enabled,
        ...definition.sub_agents.offered.flatMap((agent) => agent.tools),
      ]),
    ).map((tool) => ({
      tool,
      field: null,
      pattern: null,
      decision: readOnly.has(tool) ? "allow" : changes[shortcut],
    })),
    ...bookkeeping.map((tool) => ({
      tool,
      field: null,
      pattern: null,
      decision: "allow" as const,
    })),
  ];
  return replaceField(definition, "permissions", {
    default: shortcut === "Allow everything" ? "allow" : "ask",
    rules,
  });
}
function newSubAgent(offered: readonly SubAgent[]): SubAgent {
  const names = new Set(offered.map((agent) => agent.name));
  let name = "helper";
  for (let suffix = 2; names.has(name); suffix++) name = `helper-${suffix}`;
  return {
    name,
    description: "Use this helper for a self-contained task.",
    system_prompt: "",
    tools: [],
    max_turns: 6,
  };
}
export type ListPath =
  | "context.instruction_files"
  | "permissions.rules"
  | "tools.hooks"
  | "sub_agents.offered";
export type ListAction = "add" | "remove" | "up" | "down";
export function changeList(
  definition: HarnessDefinition,
  path: ListPath,
  action: ListAction,
  index = 0,
) {
  const lists = {
    "sub_agents.offered": definition.sub_agents.offered,
    "context.instruction_files": definition.context.instruction_files,
    "permissions.rules": definition.permissions.rules,
    "tools.hooks": definition.tools.hooks,
  };
  const items = lists[path];
  const result = [...items];
  if (action === "add") {
    if (items.length >= (fieldAt(definition, path).shape.maxItems ?? Infinity))
      return definition;
    const createItem = {
      "sub_agents.offered": () => newSubAgent(definition.sub_agents.offered),
      "context.instruction_files": () => "AGENTS.md",
      "permissions.rules": newRule,
      "tools.hooks": () => newHook("log"),
    };
    result.push(createItem[path]());
  } else {
    if (!items[index]) return definition;
    if (action === "remove") result.splice(index, 1);
    else {
      const destination = index + (action === "up" ? -1 : 1);
      if (!items[destination]) return definition;
      [result[index], result[destination]] = [items[destination], items[index]];
    }
  }
  return replaceField(definition, path, result);
}

// Invalid input is kept outside the definition. Move its dotted path with its row.
export function reorderFields<T>(
  fields: Record<string, T>,
  list: ListPath,
  action: ListAction,
  index: number,
) {
  const result: Record<string, T> = {};
  const target = index + (action === "up" ? -1 : 1);
  for (const [path, field] of Object.entries(fields)) {
    if (!path.startsWith(`${list}.`) || action === "add") {
      result[path] = field;
      continue;
    }
    const [position, ...rest] = path.slice(list.length + 1).split(".");
    const row = Number(position);
    if (action === "remove" && row === index) continue;
    let next = row;
    if (action === "remove" && row > index) next--;
    if (action !== "remove" && row === index) next = target;
    if (action !== "remove" && row === target) next = index;
    result[[list, next, ...rest].join(".")] = field;
  }
  return result;
}
