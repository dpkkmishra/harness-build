import type { ClientMessage, ServerMessage } from "@/generated/harness-builder";

import { hasWireShape } from "./wire-shape";

/** Parse one frame from the session connection; null when it is not a known message. */
export function parseServerMessage(text: string): ServerMessage | null {
  let value: unknown;
  try {
    value = JSON.parse(text);
  } catch {
    return null;
  }
  return hasWireShape("ServerMessage", value) ? (value as ServerMessage) : null;
}

/** Serialise a message for the session connection. */
export function encodeClientMessage(message: ClientMessage): string {
  return JSON.stringify(message);
}

/** Whether the server will accept a new run after this message. */
export function endsRun(message: ServerMessage): boolean {
  return message.type === "run_ended";
}
