import type {
  Catalog,
  HarnessDefinition,
  HarnessEvent,
} from "@/generated/harness-builder";
import catalogData from "./fixtures/catalog.json";
import runsData from "./fixtures/runs.json";
export const catalog = catalogData as unknown as Catalog;
export const runs = runsData as Record<
  keyof typeof runsData,
  {
    scenario_id: string;
    preset_id: string;
    definition?: HarnessDefinition;
    events: HarnessEvent[];
  }
>;
export type RunKey = keyof typeof runs;
export function preset(key: RunKey) {
  const result =
    runs[key].definition ??
    catalog.presets.find((d) => d.id === runs[key].preset_id);
  if (!result) throw Error(key);
  return result;
}
export function event<T extends HarnessEvent["type"]>(
  key: RunKey,
  type: T,
  match?: (e: Extract<HarnessEvent, { type: T }>) => boolean,
) {
  const e = runs[key].events.find(
    (e): e is Extract<HarnessEvent, { type: T }> =>
      e.type === type &&
      (!match || match(e as Extract<HarnessEvent, { type: T }>)),
  );
  if (!e) throw Error(`Missing ${type} in ${key}`);
  return e;
}
