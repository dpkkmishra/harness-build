import type {
  Catalog,
  DefinitionCheck,
  ExportRequest,
  ExportResponse,
  HarnessDefinition,
} from "@/generated/harness-builder";
import { apiBaseUrl } from "./api";
import { hasWireShape } from "./wire-shape";

export class RejectedDefinition extends Error {}

async function request<T>(
  path: string,
  shape: "Catalog" | "ExportResponse" | "DefinitionCheck",
  options?: RequestInit,
): Promise<T> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 10000);
  try {
    const res = await fetch(apiBaseUrl() + path, {
      ...options,
      signal: options?.signal
        ? AbortSignal.any([controller.signal, options.signal])
        : controller.signal,
    });
    if (!res.ok) {
      if (shape === "DefinitionCheck" && [400, 413, 422].includes(res.status)) {
        throw new RejectedDefinition(
          res.status === 413
            ? "This definition is too large for the server."
            : "The server could not accept this definition.",
        );
      }
      const body = await res.text();
      throw new Error(
        `Request failed (${res.status})${body ? `: ${body}` : "."}`,
      );
    }
    const value: unknown = await res.json();
    if (!hasWireShape(shape, value))
      throw new Error("The server returned an unreadable response.");
    return value as T;
  } catch (e) {
    if (controller.signal.aborted)
      throw new Error("The server took too long to respond.");
    throw e instanceof Error
      ? e
      : new Error("The server could not be reached.");
  } finally {
    clearTimeout(timer);
  }
}
export const fetchCatalog = () => request<Catalog>("/catalog", "Catalog");
export const fetchExport = (
  definition: ExportRequest["definition"],
  format: ExportRequest["format"],
) =>
  request<ExportResponse>("/export", "ExportResponse", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ definition, format }),
  });

export const validateDefinition = (
  definition: HarnessDefinition,
  signal?: AbortSignal,
) =>
  request<DefinitionCheck>("/validate", "DefinitionCheck", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(definition),
    signal,
  });
