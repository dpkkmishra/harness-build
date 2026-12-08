// Generates TypeScript types from the JSON Schemas exported by the Python
// library (backend/scripts/export_schemas.py).
import { readFile, writeFile } from "node:fs/promises";
import { compile } from "json-schema-to-typescript";

const input = new URL("../src/generated/schemas.json", import.meta.url);
const output = new URL("../src/generated/harness-builder.ts", import.meta.url);

// Pydantic gives every property a title, which the compiler would turn into
// a separate named alias per field (ElapsedMs, ElapsedMs1, ...). Dropping the
// titles of properties, and only those, keeps field types inline.
function stripPropertyTitles(node, isProperty = false) {
  if (Array.isArray(node)) {
    return node.map((item) => stripPropertyTitles(item));
  }
  if (node === null || typeof node !== "object") {
    return node;
  }
  const result = {};
  for (const [key, value] of Object.entries(node)) {
    if (key === "title" && isProperty) {
      continue;
    }
    if (key === "properties") {
      result[key] = Object.fromEntries(
        Object.entries(value).map(([name, schema]) => [
          name,
          stripPropertyTitles(schema, true),
        ]),
      );
      continue;
    }
    result[key] = stripPropertyTitles(value);
  }
  return result;
}

const schema = JSON.parse(await readFile(input, "utf8"));

// A type with defaults has two forms: what the server sends (every field
// present) and what it accepts (defaults may be left out). The first keeps
// the plain name; the second gets an "Input" suffix.
for (const [key, definition] of Object.entries(schema.$defs)) {
  if (key.endsWith("-Input")) {
    definition.title = `${key.slice(0, -"-Input".length)}Input`;
  }
}

// The schema's definitions hold every shared type exactly once, so one
// compile yields the complete set with no duplicates.
const types = await compile(stripPropertyTitles(schema), "SharedTypes", {
  additionalProperties: false,
  bannerComment:
    "// Generated from the Python models by `pnpm gen:types`. Do not edit by hand.",
});

const aliases = `
/** Any event a harness run can emit. */
export type HarnessEvent = Recording["events"][number];
`;

await writeFile(output, `${types}${aliases}`);
