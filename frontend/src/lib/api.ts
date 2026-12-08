const DEFAULT_API_URL = "http://localhost:8421";

/** Base URL of the Harness Builder API, without a trailing slash. */
export function apiBaseUrl(
  value: string | undefined = process.env.NEXT_PUBLIC_API_URL,
): string {
  const raw = value?.trim() || DEFAULT_API_URL;
  return raw.replace(/\/+$/, "");
}

/** WebSocket URL for a session, derived from the API base URL. */
export function sessionSocketUrl(base: string = apiBaseUrl()): string {
  const url = new URL(base);
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  url.pathname = `${url.pathname.replace(/\/+$/, "")}/ws/session`;
  return url.toString();
}
