import { afterEach, expect, it, vi } from "vitest";
import exports from "@/test/fixtures/exports.json";
import { catalog } from "@/test/recordings";
import { fetchCatalog, fetchExport } from "./catalog";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});
it("loads the catalog and posts a typed definition with its export format", async () => {
  const fetch = vi
    .fn()
    .mockResolvedValueOnce(Response.json(catalog))
    .mockResolvedValueOnce(Response.json(exports.python));
  vi.stubGlobal("fetch", fetch);
  expect(await fetchCatalog()).toEqual(catalog);
  expect(await fetchExport(catalog.presets[1], "python")).toEqual(
    exports.python,
  );
  expect(fetch.mock.calls[0][0]).toMatch(/\/catalog$/);
  expect(fetch.mock.calls[1][1]).toMatchObject({
    method: "POST",
    body: JSON.stringify({ definition: catalog.presets[1], format: "python" }),
  });
});
it("reports server errors", async () => {
  vi.stubGlobal(
    "fetch",
    async () => new Response("Server unavailable", { status: 503 }),
  );
  await expect(fetchCatalog()).rejects.toThrow("503");
});
it("aborts after ten seconds", async () => {
  vi.useFakeTimers();
  vi.stubGlobal(
    "fetch",
    (_url: string, options: RequestInit) =>
      new Promise((_resolve, reject) =>
        options.signal?.addEventListener("abort", () =>
          reject(Error("aborted")),
        ),
      ),
  );
  const result = expect(fetchCatalog()).rejects.toThrow("too long");
  await vi.advanceTimersByTimeAsync(10000);
  await result;
});
