import schema from "@/generated/schemas.json";

// Read the structural constraints from the same schema that produced the
// TypeScript declarations. Visitor input inside JSON payloads stays opaque.
export type Shape = {
  $ref?: string;
  type?: string;
  const?: unknown;
  enum?: unknown[];
  anyOf?: Shape[];
  discriminator?: { propertyName: string; mapping: Record<string, string> };
  required?: string[];
  properties?: Record<string, Shape>;
  items?: Shape;
  maxItems?: number;
  minimum?: number;
  maximum?: number;
  minLength?: number;
  maxLength?: number;
  pattern?: string;
  additionalProperties?: boolean | Shape;
};
export const definitions: Record<string, Shape> = schema.$defs;
export function object(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}
function matches(s: Shape, value: unknown): boolean {
  if (s.$ref)
    return matches(definitions[s.$ref.slice("#/$defs/".length)], value);
  if (s.discriminator) {
    if (!object(value)) return false;
    const tag = value[s.discriminator.propertyName];
    const mapping = s.discriminator.mapping;
    return (
      typeof tag === "string" &&
      Object.hasOwn(mapping, tag) &&
      matches({ $ref: mapping[tag] }, value)
    );
  }
  if (s.anyOf) return s.anyOf.some((option) => matches(option, value));
  if (s.const !== undefined) return s.const === value;
  if (s.enum) return s.enum.includes(value);
  switch (s.type) {
    case "object":
      return (
        object(value) &&
        (s.additionalProperties !== false ||
          Object.keys(value).every((key) =>
            Object.hasOwn(s.properties ?? {}, key),
          )) &&
        (s.required ?? []).every((k) => Object.hasOwn(value, k)) &&
        Object.entries(s.properties ?? {}).every(
          ([key, field]) =>
            !Object.hasOwn(value, key) || matches(field, value[key]),
        )
      );
    case "array": {
      const item = s.items;
      return (
        Array.isArray(value) &&
        value.length <= (s.maxItems ?? Infinity) &&
        (!item || value.every((v) => matches(item, v)))
      );
    }
    case "null":
      return value === null;
    case "integer":
    case "number":
      return (
        typeof value === "number" &&
        Number.isFinite(value) &&
        (s.type !== "integer" || Number.isInteger(value)) &&
        value >= (s.minimum ?? -Infinity) &&
        value <= (s.maximum ?? Infinity)
      );
    case "string": {
      if (typeof value !== "string") return false;
      const length =
        s.minLength === undefined && s.maxLength === undefined
          ? 0
          : Array.from(value).length;
      return (
        length >= (s.minLength ?? 0) &&
        length <= (s.maxLength ?? Infinity) &&
        (!s.pattern || new RegExp(s.pattern, "u").test(value))
      );
    }
    case "boolean":
      return typeof value === s.type;
    default:
      return true;
  }
}
export function hasWireShape(
  name:
    | "Catalog"
    | "ServerMessage"
    | "ExportResponse"
    | "Transcript"
    | "DefinitionCheck",
  value: unknown,
) {
  return matches(definitions[name], value);
}
