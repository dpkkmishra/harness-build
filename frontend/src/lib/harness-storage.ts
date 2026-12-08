import type { HarnessDefinition } from "@/generated/harness-builder";
import { isDefinition, upgradePreviousDefinition } from "./checks";
import { object } from "./wire-shape";

export const storageKey = "harness-builder-harnesses";
const maximumBytes = 100 * 1024;
const maximumEntries = 30;
export type SavedHarness = { definition: HarnessDefinition; savedAt: number };
type StorageAccess = () => Pick<Storage, "getItem" | "setItem">;
const bytes = (definition: HarnessDefinition) =>
  new TextEncoder().encode(JSON.stringify(definition)).length;

export function harnessId(name: string, reserved: Iterable<string>) {
  const prefix =
    name
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .slice(0, 54)
      .replace(/^-|-$/g, "") || "harness";
  const taken = new Set(reserved);
  let id: string;
  do {
    const suffix = crypto
      .getRandomValues(new Uint32Array(1))[0]
      .toString(16)
      .padStart(8, "0");
    id = `${prefix}-${suffix}`;
  } while (taken.has(id));
  return id;
}

export function harnessStorage(
  access: StorageAccess,
  showcase: readonly string[],
) {
  function read(storage: ReturnType<StorageAccess>) {
    const raw = storage.getItem(storageKey);
    if (!raw) return [];
    let list: unknown;
    try {
      list = JSON.parse(raw);
    } catch {
      return [];
    }
    const saved: SavedHarness[] = [];
    const ids = new Set(showcase);
    if (!Array.isArray(list)) return saved;
    for (const entry of list) {
      if (saved.length >= maximumEntries) break;
      if (!object(entry)) continue;
      const definition = upgradePreviousDefinition(entry.definition);
      if (
        typeof entry.savedAt !== "number" ||
        !Number.isFinite(entry.savedAt) ||
        !isDefinition(definition) ||
        ids.has(definition.id) ||
        bytes(definition) > maximumBytes
      )
        continue;
      saved.push({ definition, savedAt: entry.savedAt });
      ids.add(definition.id);
    }
    return saved;
  }
  function write(change: (list: SavedHarness[]) => SavedHarness[]) {
    try {
      const storage = access();
      const list = change(read(storage));
      storage.setItem(storageKey, JSON.stringify(list));
      return list;
    } catch (error) {
      if (error instanceof StorageLimit) throw error;
      throw Error("Could not save in this browser");
    }
  }
  return {
    load(): SavedHarness[] {
      try {
        return read(access());
      } catch {
        return [];
      }
    },
    save(definition: HarnessDefinition, asNew: boolean) {
      let stored = definition;
      const saved = write((list) => {
        if (asNew) {
          if (list.length >= maximumEntries)
            throw new StorageLimit(
              "You can save at most 30 harnesses in this browser.",
            );
          stored = {
            ...definition,
            id: harnessId(definition.name, [
              ...showcase,
              ...list.map((entry) => entry.definition.id),
            ]),
          };
        } else if (!list.some((entry) => entry.definition.id === definition.id))
          throw new StorageLimit("This harness was removed. Use Save as new.");
        if (!isDefinition(stored))
          throw new StorageLimit(
            "Fix the problems in the harness before saving.",
          );
        if (bytes(stored) > maximumBytes)
          throw new StorageLimit(
            "Each saved harness must be 100 KB or smaller.",
          );
        const item = { definition: stored, savedAt: Date.now() };
        return asNew
          ? [...list, item]
          : list.map((entry) =>
              entry.definition.id === stored.id ? item : entry,
            );
      });
      return { saved, definition: stored };
    },
    remove(id: string) {
      return write((list) =>
        list.filter((entry) => entry.definition.id !== id),
      );
    },
  };
}
class StorageLimit extends Error {}
