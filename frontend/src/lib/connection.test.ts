import { expect, it, vi } from "vitest";
import { Connection } from "./connection";

class FakeSocket {
  readyState = 0;
  onmessage: ((e: { data: string }) => void) | null = null;
  onclose: (() => void) | null = null;
  onerror: (() => void) | null = null;
  send = vi.fn();
  close = vi.fn(() => {
    this.readyState = 3;
    this.onclose?.();
  });
}
it("validates frames and reconnects only on demand", () => {
  const sockets: FakeSocket[] = [];
  const message = vi.fn(),
    status = vi.fn();
  const c = new Connection(message, status, () => {
    const ws = new FakeSocket();
    sockets.push(ws);
    return ws as unknown as WebSocket;
  });
  c.connect();
  c.connect();
  const ws = sockets[0];
  expect(sockets).toHaveLength(1);
  expect(c.send({ type: "stop" })).toBe(false);
  ws.readyState = 1;
  ws.onmessage?.({ data: "not json" });
  expect(message).not.toHaveBeenCalled();
  const hello = {
    type: "hello",
    embeddings: "local",
    speech_available: false,
    runs_left: 27,
    session_id: "local",
    max_message_bytes: 4096,
    permission_seconds: 60,
    live_available: false,
    live_model: null,
  };
  ws.onmessage?.({ data: JSON.stringify(hello) });
  expect(message).toHaveBeenCalledWith(hello);
  expect(status).toHaveBeenLastCalledWith("Connected");
  expect(c.send({ type: "stop" })).toBe(true);
  expect(ws.send).toHaveBeenCalledWith('{"type":"stop"}');
  ws.close();
  expect(status).toHaveBeenLastCalledWith("Offline");
  expect(sockets).toHaveLength(1);
  c.connect();
  expect(sockets).toHaveLength(2);
  ws.onmessage?.({ data: JSON.stringify(hello) });
  expect(message).toHaveBeenCalledTimes(1);
  c.close();
  expect(sockets[1].close).toHaveBeenCalledOnce();
});
