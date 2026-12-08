import type { ClientMessage, ServerMessage } from "@/generated/harness-builder";
import { sessionSocketUrl } from "./api";
import { encodeClientMessage, parseServerMessage } from "./session";
export type ConnectionStatus = "Connecting" | "Connected" | "Offline";
export class Connection {
  private socket: WebSocket | null = null;
  constructor(
    private onMessage: (m: ServerMessage) => void,
    private onStatus: (s: ConnectionStatus) => void,
    private makeSocket = (url: string) => new WebSocket(url),
  ) {}
  connect() {
    if (this.socket && this.socket.readyState < 2) return;
    this.onStatus("Connecting");
    try {
      const ws = this.makeSocket(sessionSocketUrl());
      this.socket = ws;
      ws.onmessage = ({ data }) => {
        if (ws !== this.socket || typeof data !== "string") return;
        const msg = parseServerMessage(data);
        if (msg) {
          if (msg.type === "hello") this.onStatus("Connected");
          this.onMessage(msg);
        }
      };
      ws.onclose = () => {
        if (this.socket === ws) {
          this.socket = null;
          this.onStatus("Offline");
        }
      };
      ws.onerror = () => {
        if (this.socket === ws) this.close();
      };
    } catch {
      this.close();
    }
  }
  send(message: ClientMessage) {
    if (this.socket?.readyState !== 1) return false;
    try {
      this.socket.send(encodeClientMessage(message));
      return true;
    } catch {
      this.close();
      return false;
    }
  }
  close() {
    const ws = this.socket;
    this.socket = null;
    ws?.close();
    this.onStatus("Offline");
  }
}
