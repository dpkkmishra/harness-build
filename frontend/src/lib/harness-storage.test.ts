import { expect, it, vi } from "vitest";
import { catalog } from "@/test/recordings";
import { readExportedDefinition } from "./checks";
import { blankHarness, newHook, replaceField } from "./draft";
import { harnessId, harnessStorage, storageKey } from "./harness-storage";

const blank = blankHarness("My harness");
const showcase = catalog.presets.map((item) => item.id);
function setup() {
  const data = new Map<string, string>();
  const storage = {
    getItem: (key: string) => data.get(key) ?? null,
    setItem: (key: string, value: string) => data.set(key, value),
  };
  return { data, storage, repository: harnessStorage(() => storage, showcase) };
}
it("round-trips, updates in place and deletes a saved definition", () => {
  const { repository } = setup();
  const first = repository.save(blank, true);
  expect(repository.load()).toEqual(first.saved);
  const changed = repository.save(
    { ...first.definition, name: "Changed" },
    false,
  );
  expect(changed.saved).toHaveLength(1);
  expect(changed.definition.id).toBe(first.definition.id);
  expect(changed.saved[0].savedAt).toEqual(expect.any(Number));
  expect(repository.remove(first.definition.id)).toEqual([]);
  expect(repository.load()).toEqual([]);
});
it("allows 30 harnesses, including updates at the limit", () => {
  const { repository } = setup();
  for (let index = 0; index < 30; index++) repository.save(blank, true);
  expect(() => repository.save(blank, true)).toThrow("30");
  expect(
    repository.save(repository.load()[0].definition, false).saved,
  ).toHaveLength(30);
});
it("counts UTF-8 bytes and preserves existing data on size or storage failure", () => {
  const { repository, storage } = setup();
  repository.save(blank, true);
  const terms = Array(50).fill("🙂".repeat(200));
  const huge = replaceField(
    blank,
    "tools.hooks",
    Array(3).fill({ ...newHook("redact"), terms }),
  );
  expect(() => repository.save(huge, true)).toThrow("100 KB");
  vi.spyOn(storage, "setItem").mockImplementation(() => {
    throw Error("full");
  });
  expect(() => repository.save(blank, true)).toThrow(
    "Could not save in this browser",
  );
  expect(repository.load()).toHaveLength(1);
});
it("works with blocked storage", () => {
  const repository = harnessStorage(() => {
    throw Error("blocked");
  }, showcase);
  expect(repository.load()).toEqual([]);
  expect(() => repository.save(blank, true)).toThrow(
    "Could not save in this browser",
  );
  expect(() => repository.remove("missing")).toThrow(
    "Could not save in this browser",
  );
});
it("skips corrupt, obsolete, duplicate and showcase entries without repairing them", () => {
  const { repository, data } = setup();
  data.set(storageKey, "{");
  expect(repository.load()).toEqual([]);
  const valid = repository.save(blank, true).saved[0];
  const invalid = [
    null,
    { savedAt: "yesterday", definition: blank },
    { savedAt: 1, definition: { ...blank, loop: { max_turns: 0 } } },
    { savedAt: 1, definition: catalog.presets[0] },
  ];
  const raw = JSON.stringify([...invalid, valid, valid]);
  data.set(storageKey, raw);
  expect(repository.load()).toEqual([valid]);
  expect(data.get(storageKey)).toBe(raw);
});
it("generates bounded, unique ids and retries collisions with reserved ids", () => {
  const ids = new Set(showcase);
  for (const name of [
    "",
    "💬",
    "Everyday assistant",
    "a".repeat(80),
    ...Array(40).fill("My harness"),
  ]) {
    const id = harnessId(name, ids);
    expect(id).toMatch(/^[a-z0-9][a-z0-9-]{0,62}$/);
    expect(ids.has(id)).toBe(false);
    ids.add(id);
  }
  const random = vi
    .spyOn(crypto, "getRandomValues")
    .mockImplementationOnce((array) => array);
  try {
    expect(harnessId("Test", ["test-00000000"])).not.toBe("test-00000000");
  } finally {
    random.mockRestore();
  }
});

it("keeps saved harnesses and JSON exports from before run policies were added", () => {
  const { repository, data } = setup();
  const definition = repository.save(
    { ...blank, name: "Old copy" },
    true,
  ).definition;
  const { plan, finish, cache, sub_agents, ...legacy } = definition;
  const { instruction_files, ...context } = legacy.context;
  const { keep, ...truncation } = context.truncation;
  const { cache_prompt, ...model } = legacy.model;
  const { reuse_results, ...tools } = legacy.tools;
  const old = { ...legacy, context: { ...context, truncation }, model, tools };
  data.set(storageKey, JSON.stringify([{ definition: old, savedAt: 1 }]));
  expect(repository.load()).toEqual([{ definition, savedAt: 1 }]);
  expect(readExportedDefinition(JSON.stringify(old))).toEqual({
    definition,
    problems: [],
  });
  expect(
    readExportedDefinition(JSON.stringify({ ...old, plan })).definition,
  ).toBeNull();
});

it("adds the default sub-agent section only to a saved definition missing it", () => {
  const { repository, data } = setup();
  const { sub_agents, ...old } = blank;
  const definitions = [
    old,
    { ...old, id: "bad", sub_agents: null },
    { ...old, id: "partial", sub_agents: { offered: [] } },
  ];
  data.set(
    storageKey,
    JSON.stringify(
      definitions.map((definition) => ({ definition, savedAt: 1 })),
    ),
  );
  expect(repository.load()).toEqual([
    {
      definition: { ...old, sub_agents: { offered: [], max_runs: 3 } },
      savedAt: 1,
    },
  ]);
});
