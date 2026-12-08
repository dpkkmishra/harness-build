import type {
  DefinitionProblem,
  HarnessDefinition,
} from "@/generated/harness-builder";
import { hasCitationCheck, type NodeId } from "./graph";
import { definitions, object, type Shape } from "./wire-shape";

const root = definitions["HarnessDefinition-Output"];
function resolve(shape: Shape, value: unknown): Shape {
  if (shape.$ref)
    return resolve(definitions[shape.$ref.slice("#/$defs/".length)], value);
  if (shape.discriminator && object(value)) {
    const tag = value[shape.discriminator.propertyName];
    const mapping = shape.discriminator.mapping;
    if (typeof tag === "string" && Object.hasOwn(mapping, tag))
      return resolve({ $ref: mapping[tag] }, value);
  }
  return shape;
}

function check(
  shape: Shape,
  value: unknown,
  path: string,
  problems: DefinitionProblem[],
): void {
  const report = (message: string) => problems.push({ path, message });
  const child = (key: string, field: Shape, item: unknown) =>
    check(field, item, path ? `${path}.${key}` : key, problems);
  if (shape.$ref) {
    check(resolve(shape, value), value, path, problems);
    return;
  }
  if (shape.discriminator) {
    const option = resolve(shape, value);
    if (option === shape) report("Choose a supported hook type.");
    else check(option, value, path, problems);
    return;
  }
  if (shape.anyOf) {
    if (value === null && shape.anyOf.some((option) => option.type === "null"))
      return;
    check(shape.anyOf[0], value, path, problems);
    return;
  }
  if (shape.const !== undefined && value !== shape.const)
    report(`Expected ${shape.const}.`);
  else if (shape.enum && !shape.enum.includes(value))
    report("Choose one of the listed values.");
  else if (shape.type === "object" && object(value)) {
    const fields = shape.properties ?? {};
    for (const key of shape.required ?? []) {
      if (!Object.hasOwn(value, key))
        problems.push({
          path: [path, key].filter(Boolean).join("."),
          message: "This field is required.",
        });
    }
    for (const [key, item] of Object.entries(value)) {
      if (Object.hasOwn(fields, key)) child(key, fields[key], item);
      else if (shape.additionalProperties === false)
        problems.push({
          path: [path, key].filter(Boolean).join("."),
          message: "Unknown field.",
        });
    }
  } else if (shape.type === "array" && Array.isArray(value)) {
    if (shape.maxItems !== undefined && value.length > shape.maxItems)
      report(`Use at most ${shape.maxItems} items.`);
    const item = shape.items;
    if (item)
      for (const [index, entry] of value.entries())
        child(String(index), item, entry);
  } else if (shape.type === "string" && typeof value === "string") {
    const length = Array.from(value).length;
    if (length < (shape.minLength ?? 0)) report("Enter a value.");
    if (length > (shape.maxLength ?? Infinity))
      report(`Use at most ${shape.maxLength} characters.`);
    if (
      path.startsWith("context.instruction_files.") &&
      (value.startsWith("/") || value.split("/").includes(".."))
    )
      report("Use a relative file name without parent segments.");
    if (shape.pattern && !new RegExp(shape.pattern, "u").test(value))
      report("The value does not match the required pattern.");
  } else if (
    (shape.type === "number" || shape.type === "integer") &&
    typeof value === "number" &&
    Number.isFinite(value)
  ) {
    if (shape.type === "integer" && !Number.isInteger(value))
      report("Enter a whole number.");
    if (value < (shape.minimum ?? -Infinity))
      report(`Enter ${shape.minimum} or more.`);
    if (value > (shape.maximum ?? Infinity))
      report(`Enter ${shape.maximum} or less.`);
  } else if (shape.type !== "boolean" || typeof value !== "boolean")
    report(`Expected ${shape.type}.`);
}

function checkAgents(offered: unknown[], problems: DefinitionProblem[]) {
  const names = new Set<string>();
  for (const [index, agent] of offered.entries()) {
    if (!object(agent)) continue;
    const path = `sub_agents.offered.${index}`;
    if (typeof agent.name === "string") {
      if (names.has(agent.name))
        problems.push({
          path: `${path}.name`,
          message: "Choose a unique sub-agent name.",
        });
      names.add(agent.name);
    }
    if (!Array.isArray(agent.tools)) continue;
    if (new Set(agent.tools).size !== agent.tools.length)
      problems.push({
        path: `${path}.tools`,
        message: "Choose each tool only once.",
      });
    if (
      agent.tools.some((name) =>
        ["delegate", "update_plan", "load_skill"].includes(name),
      )
    )
      problems.push({
        path: `${path}.tools`,
        message: "Sub-agents cannot use delegate, update_plan or load_skill.",
      });
  }
}

export function localProblems(value: unknown) {
  const problems: DefinitionProblem[] = [];
  check(root, value, "", problems);
  if (
    object(value) &&
    object(value.sub_agents) &&
    Array.isArray(value.sub_agents.offered)
  )
    checkAgents(value.sub_agents.offered, problems);
  return problems;
}
export function isDefinition(value: unknown): value is HarnessDefinition {
  return localProblems(value).length === 0;
}

export const defaultSubAgents = (): HarnessDefinition["sub_agents"] => ({
  offered: [],
  max_runs: 3,
});
export function defaultRunPolicies(): Pick<
  HarnessDefinition,
  "cache" | "plan" | "finish"
> {
  return {
    plan: { enabled: false, max_steps: 12 },
    finish: { require_plan_done: false, require_tools: [], max_send_backs: 2 },
    cache: {
      enabled: false,
      match: "exact",
      min_similarity: 0.94,
      ttl_seconds: 900,
      guard_details: true,
      store_tool_answers: false,
    },
  };
}

// The earlier schema used the same version number. Only upgrade its complete
// layout: a partial new definition should still surface its missing fields.
export function upgradePreviousDefinition(value: unknown): unknown {
  const upgraded = upgradeRunPolicies(value);
  return object(upgraded) &&
    upgraded.schema_version === 1 &&
    !("sub_agents" in upgraded)
    ? { ...upgraded, sub_agents: defaultSubAgents() }
    : upgraded;
}
function upgradeRunPolicies(value: unknown): unknown {
  if (
    !object(value) ||
    value.schema_version !== 1 ||
    "cache" in value ||
    "plan" in value ||
    "finish" in value ||
    !object(value.context) ||
    !object(value.context.truncation) ||
    !object(value.tools) ||
    !object(value.model) ||
    "instruction_files" in value.context ||
    "keep" in value.context.truncation ||
    "reuse_results" in value.tools ||
    "cache_prompt" in value.model
  )
    return value;
  return {
    ...defaultRunPolicies(),
    ...value,
    context: {
      ...value.context,
      instruction_files: [],
      truncation: { ...value.context.truncation, keep: "head" },
    },
    model: { ...value.model, cache_prompt: false },
    tools: { ...value.tools, reuse_results: false },
  };
}
export const nameLimit = root.properties?.name.maxLength;
export function readExportedDefinition(text: string): {
  definition: HarnessDefinition | null;
  problems: DefinitionProblem[];
} {
  let value: unknown;
  try {
    value = upgradePreviousDefinition(JSON.parse(text));
  } catch {
    return {
      definition: null,
      problems: [{ path: "", message: "Enter valid exported JSON." }],
    };
  }
  const problems = localProblems(value);
  return {
    definition: problems.length ? null : (value as HarnessDefinition),
    problems,
  };
}

export function fieldAt(definition: HarnessDefinition, path: string) {
  let value: unknown = definition;
  let shape = root;
  for (const key of path.split(".")) {
    shape = resolve(shape, value);
    shape = shape.items ?? shape.properties?.[key] ?? {};
    value = Array.isArray(value)
      ? value[Number(key)]
      : object(value)
        ? value[key]
        : undefined;
  }
  shape = resolve(shape, value);
  return { value, shape: shape.anyOf?.[0] ?? shape };
}

export const sectionNames = [
  "Instructions",
  "Tools",
  "Skills",
  "Plan",
  "Sub-agents",
  "Permissions",
  "Hooks",
  "Finish checks",
  "Compaction",
  "Truncation",
  "Answer cache",
  "Retrieval",
  "Voice",
  "Limits",
] as const;
export type Section = (typeof sectionNames)[number] | "Harness";
export function problemSection(path: string): Section {
  const [part, field] = path.split(".");
  switch (part) {
    case "context":
      return field === "compaction"
        ? "Compaction"
        : field === "truncation"
          ? "Truncation"
          : "Instructions";
    case "sub_agents":
      return "Sub-agents";
    case "plan":
      return "Plan";
    case "finish":
      return "Finish checks";
    case "cache":
      return "Answer cache";
    case "skills":
      return "Skills";
    case "tools":
      return field === "hooks" ? "Hooks" : "Tools";
    case "permissions":
      return "Permissions";
    case "retrieval":
      return "Retrieval";
    case "voice":
      return "Voice";
    case "loop":
    case "model":
      return "Limits";
    default:
      return "Harness";
  }
}
export const stationSection: Record<NodeId, Section> = {
  question: "Instructions",
  answer: "Instructions",
  build_context: "Instructions",
  call_model: "Limits",
  loop_control: "Limits",
  route_tool: "Tools",
  run_tool: "Tools",
  sub_agent: "Sub-agents",
  permission_gate: "Permissions",
  hook_before: "Hooks",
  hook_after: "Hooks",
  compaction: "Compaction",
  truncate_result: "Truncation",
  retrieve: "Retrieval",
  check_answer: "Retrieval",
  cache: "Answer cache",
  listen: "Voice",
  speak: "Voice",
};

export function sectionForStation(
  station: NodeId,
  definition: HarnessDefinition,
  insideAgent = false,
) {
  if (
    insideAgent &&
    ["route_tool", "run_tool", "loop_control", "build_context"].includes(
      station,
    )
  )
    return "Sub-agents";
  return station === "check_answer" && !hasCitationCheck(definition)
    ? "Finish checks"
    : stationSection[station];
}
