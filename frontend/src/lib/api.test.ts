import { describe, expect, it } from "vitest";
import { apiBaseUrl, sessionSocketUrl } from "./api";

describe("apiBaseUrl", () => {
  it("falls back to the local API when nothing is configured", () => {
    expect(apiBaseUrl("")).toBe("http://localhost:8421");
    expect(apiBaseUrl("   ")).toBe("http://localhost:8421");
  });

  it("strips trailing slashes", () => {
    expect(apiBaseUrl("https://api.example.com//")).toBe(
      "https://api.example.com",
    );
  });
});

describe("sessionSocketUrl", () => {
  it("uses ws for http and wss for https", () => {
    expect(sessionSocketUrl("http://localhost:8421")).toBe(
      "ws://localhost:8421/ws/session",
    );
    expect(sessionSocketUrl("https://api.example.com")).toBe(
      "wss://api.example.com/ws/session",
    );
  });

  it("keeps a path prefix on the API URL", () => {
    expect(sessionSocketUrl("https://example.com/api/")).toBe(
      "wss://example.com/api/ws/session",
    );
  });
});
