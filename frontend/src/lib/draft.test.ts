import { expect, it } from "vitest";
import { catalog } from "@/test/recordings";
import { localProblems } from "./checks";
import {
  blankHarness,
  changeList,
  isEdited,
  newHook,
  partPaths,
  permissionShortcut,
  reorderFields,
  replaceField,
  setSelection,
  switchPart,
} from "./draft";
import { graphNodes } from "./graph";

const blank = blankHarness("Bare");
it("starts valid with no optional stations, tools or skills", () => {
  expect(localProblems(blank)).toEqual([]);
  expect(blank.tools.enabled).toEqual([]);
  expect(blank.skills.enabled).toEqual([]);
  expect(graphNodes(blank)).toEqual([
    "question",
    "build_context",
    "call_model",
    "route_tool",
    "permission_gate",
    "run_tool",
    "loop_control",
    "answer",
  ]);
  expect(isEdited(blank, null)).toBe(true);
  expect(isEdited(null, null)).toBe(false);
});
it.each(["showcase", "saved"] as const)(
  "compares against a %s origin by content",
  (kind) => {
    const origin = { kind, definition: blank };
    expect(isEdited({ ...blank }, origin)).toBe(false);
    expect(isEdited({ ...blank, name: "Another" }, origin)).toBe(true);
  },
);
it("toggles selections without duplicating items or changing the source", () => {
  const selected = setSelection(blank, "tools", ["calculator"], true);
  expect(localProblems(selected)).toEqual([]);
  expect(setSelection(selected, "tools", ["calculator"], true)).toEqual(
    selected,
  );
  expect(setSelection(selected, "tools", ["calculator"], false)).toEqual(blank);
  expect(blank.tools.enabled).toEqual([]);
});
it.each(["permissions.rules", "tools.hooks"] as const)(
  "adds, edits, moves and removes %s",
  (path) => {
    const first = changeList(blank, path, "add");
    const second = replaceField(
      changeList(first, path, "add"),
      `${path}.1.tool`,
      "calculator",
    );
    const moved = changeList(second, path, "up", 1);
    expect(moved).not.toEqual(second);
    expect(changeList(moved, path, "down", 0)).toEqual(second);
    expect(changeList(moved, path, "remove", 0)).toEqual(first);
    for (const value of [first, second, moved])
      expect(localProblems(value)).toEqual([]);
  },
);
it.each(["log", "block", "redact"] as const)(
  "creates a complete %s hook",
  (type) => {
    expect(
      localProblems(replaceField(blank, "tools.hooks", [newHook(type)])),
    ).toEqual([]);
  },
);
it.each(Object.keys(partPaths) as (keyof typeof partPaths)[])(
  "switches %s on and off",
  (part) => {
    const enabled = switchPart(blank, part, true);
    expect(localProblems(enabled)).toEqual([]);
    if (part === "Plan") expect(enabled.plan.enabled).toBe(true);
    else
      expect(graphNodes(enabled).length).toBeGreaterThan(
        graphNodes(blank).length,
      );
    expect(switchPart(enabled, part, false)).toEqual(blank);
  },
);
it("keeps rejected field text with its row when rows move or disappear", () => {
  const fields = {
    "permissions.rules.0.tool": "first",
    "permissions.rules.1.tool": "second",
    name: "name",
  };
  const path = "permissions.rules";
  expect(reorderFields(fields, path, "down", 0)).toEqual({
    ...fields,
    "permissions.rules.0.tool": "second",
    "permissions.rules.1.tool": "first",
  });
  expect(reorderFields(fields, path, "remove", 0)).toEqual({
    "permissions.rules.0.tool": "second",
    name: "name",
  });
  expect(reorderFields(fields, path, "add", 0)).toEqual(fields);
});

it("lets the plan and skills through every permission shortcut", () => {
  const coding = catalog.presets.find((preset) => preset.id === "coding-agent");
  const reception = catalog.presets.find(
    (preset) => preset.id === "voice-receptionist",
  );
  if (!coding || !reception) throw new Error("missing preset");
  const readOnly = permissionShortcut(coding, catalog, "Read only").permissions;
  expect(readOnly.default).toBe("ask");
  expect(readOnly.rules.map((rule) => [rule.tool, rule.decision])).toEqual([
    ["list_files", "allow"],
    ["read_file", "allow"],
    ["write_file", "deny"],
    ["run_tests", "allow"],
    ["update_plan", "allow"],
  ]);
  const asking = permissionShortcut(reception, catalog, "Ask before changes");
  expect(asking.permissions.rules.at(-1)).toEqual({
    tool: "load_skill",
    field: null,
    pattern: null,
    decision: "allow",
  });
  expect(localProblems(asking)).toEqual([]);
  const plain = permissionShortcut(blank, catalog, "Allow changes");
  expect(plain.permissions.rules).toEqual([]);
});
