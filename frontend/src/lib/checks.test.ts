import { expect, it } from "vitest";
import { catalog } from "@/test/recordings";
import { fieldAt, localProblems, problemSection } from "./checks";
import { replaceField } from "./draft";

const definition = catalog.presets[0];
it("accepts every complete showcase definition", () => {
  for (const preset of catalog.presets)
    expect(localProblems(preset)).toEqual([]);
});
it.each([
  ["name", ""],
  ["description", "x".repeat(501)],
  ["id", "UPPER"],
  ["loop.max_turns", 0],
  ["loop.max_turns", 101],
  ["context.instruction_files", Array(6).fill("AGENTS.md")],
  ["context.instruction_files", ["bad name"]],
  ["plan.max_steps", 31],
  ["finish.require_tools", Array(6).fill("read_file")],
  ["finish.max_send_backs", 6],
  ["cache.min_similarity", 0.49],
  ["cache.ttl_seconds", 86401],
  ["context.truncation.keep", "tail"],
  ["loop.max_turns", 2.1],
  ["loop.token_budget", "20"],
  ["voice.min_confidence", NaN],
  ["permissions.rules", Array(51).fill(definition.permissions.rules[0])],
  ["tools.on_unknown_tool", "unknown"],
  ["tools.hooks.0.type", "unknown"],
  ["schema_version", 2],
] as const)("reports the failed constraint at %s", (path, value) => {
  expect(localProblems(replaceField(definition, path, value))).toEqual(
    expect.arrayContaining([
      expect.objectContaining({
        path: path.endsWith(".type")
          ? "tools.hooks.0"
          : path === "context.instruction_files" &&
              Array.isArray(value) &&
              value.length === 1
            ? "context.instruction_files.0"
            : path,
      }),
    ]),
  );
});
it("checks required and extra fields, nullability, and array element patterns", () => {
  expect(
    localProblems({
      ...definition,
      voice: { extra: true },
      skills: { enabled: ["!"] },
    }).map((issue) => issue.path),
  ).toEqual(
    expect.arrayContaining([
      "voice.extra",
      "voice.enabled",
      "skills.enabled.0",
    ]),
  );
  expect(fieldAt(definition, "loop.token_budget").shape.minimum).toBe(1);
  expect(fieldAt(definition, "tools.hooks.0.tool").shape.maxLength).toBe(64);
});
it.each([
  ["name", "Harness"],
  ["context.system_prompt", "Instructions"],
  ["context.compaction", "Compaction"],
  ["context.instruction_files.1", "Instructions"],
  ["cache.min_similarity", "Answer cache"],
  ["plan.enabled", "Plan"],
  ["finish.require_tools.0", "Finish checks"],
  ["context.truncation.enabled", "Truncation"],
  ["tools.enabled.0", "Tools"],
  ["skills.enabled.0", "Skills"],
  ["permissions.rules.0.tool", "Permissions"],
  ["tools.hooks.1.pattern", "Hooks"],
  ["model.adapter", "Limits"],
  ["loop.max_turns", "Limits"],
  ["retrieval.keep", "Retrieval"],
  ["voice.filler", "Voice"],
])("maps %s to %s", (path, section) =>
  expect(problemSection(path)).toBe(section),
);
