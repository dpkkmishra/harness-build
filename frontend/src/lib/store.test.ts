import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { Hello, ServerMessage } from "@/generated/harness-builder";
import { finished, liveHello, question, started } from "@/test/fixtures/live";
import { catalog, event, preset, runs } from "@/test/recordings";
import { snapshot } from "./snapshot";
import {
  ask,
  confirmSwitch,
  connection,
  dispatch,
  editField,
  newConversation,
  receive,
  respond,
  saveDraft,
  selectHarness,
  shutdown,
  stop,
  update,
  useWorkbench,
} from "./store";

const get = useWorkbench.getState;
const hello: Hello = {
  type: "hello",
  embeddings: "local",
  speech_available: false,
  session_id: "session",
  runs_left: 27,
  permission_seconds: 60,
  live_available: false,
  live_model: null,
  max_message_bytes: 262144,
};
class Socket {
  static instances: Socket[] = [];
  readyState = 1;
  onmessage: ((frame: { data: string }) => void) | null = null;
  send = vi.fn();
  close = vi.fn();
  constructor() {
    Socket.instances.push(this);
  }
  frame(message: ServerMessage) {
    this.onmessage?.({ data: JSON.stringify(message) });
  }
}
beforeEach(() => {
  Socket.instances = [];
  vi.stubGlobal("WebSocket", Socket);
  update({
    ...useWorkbench.getInitialState(),
    origin: { kind: "showcase", definition: preset("percent") },
    catalog,
    definition: preset("percent"),
    scenario: catalog.scenarios[0],
    connection: "Offline",
  });
});
afterEach(() => {
  shutdown();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});
it("reconnects on Ask, waits for hello, and keeps an early reply visible while the canvas catches up", () => {
  ask(preset("save-note"), catalog.scenarios[1]);
  const ws = Socket.instances[0];
  expect(ws.send).not.toHaveBeenCalled();
  ws.frame(hello);
  expect(JSON.parse(ws.send.mock.calls[0][0])).toEqual({
    type: "run",
    mode: "scripted",
    definition: preset("save-note"),
    scenario_id: "save-note",
  });
  const request = event("save-note", "permission_requested");
  for (const e of runs["save-note"].events.slice(0, request.seq + 1))
    ws.frame({ type: "event", event: e });
  expect(get().pending?.request).toEqual(request);
  respond(true);
  ws.frame({ type: "event", event: event("save-note", "permission_decided") });
  const s = get();
  expect(s.playback.playhead).toBe(-1);
  expect(s.pending).toBeNull();
  expect(s.answers).toEqual({ [request.tool_use_id]: true });
  expect(
    snapshot(
      preset("save-note"),
      s.playback.events,
      -1,
      s.answers,
      s.announcedPermission,
    ).transcript.permissions[0]?.request,
  ).toEqual(request);
  for (let i = 0; i <= request.seq; i++) dispatch({ type: "tick" });
  expect(get().announcedPermission).toBeNull();
});
it("drains a stopped run before sending another and ignores late events from the first", () => {
  ask();
  const ws = Socket.instances[0];
  ws.frame(hello);
  selectHarness("locked-down-reviewer");
  expect(JSON.parse(ws.send.mock.lastCall?.[0])).toEqual({ type: "stop" });
  ask();
  ws.frame({ type: "event", event: runs.percent.events[0] });
  expect(get().playback.events).toEqual([]);
  ws.frame({
    type: "run_ended",
    history_messages: 0,
    outcome: "stopped",
    run_id: "old",
    runs_left: 26,
  });
  expect(get().hello?.runs_left).toBe(26);
  expect(JSON.parse(ws.send.mock.lastCall?.[0])).toMatchObject({
    type: "run",
    scenario_id: "review-code",
  });
  ws.frame({ type: "event", event: runs["review-code"].events[0] });
  expect(get().playback.events).toHaveLength(1);
});
it("preserves buffered steps when playback is stopped and reports server errors verbatim", () => {
  ask();
  const ws = Socket.instances[0];
  ws.frame(hello);
  for (const e of runs.percent.events) ws.frame({ type: "event", event: e });
  ws.frame({
    type: "run_ended",
    history_messages: 0,
    outcome: "finished",
    runs_left: 26,
    run_id: "run-fixture",
  });
  dispatch({ type: "tick" });
  stop();
  expect(get().playback).toMatchObject({
    events: runs.percent.events,
    playhead: 0,
    mode: "paused",
  });
  receive({
    type: "error",
    message: "Visitor-facing reason.",
    code: "run_limit",
    fatal: false,
  });
  expect(get().error).toBe("Visitor-facing reason.");
});

function connectLive() {
  connection.connect();
  const socket = Socket.instances[0];
  socket.frame(liveHello);
  update({ source: "live", draft: question });
  return socket;
}

function finishLive(socket: Socket) {
  socket.frame({ type: "event", event: started });
  socket.frame({ type: "event", event: finished });
  socket.frame({
    type: "run_ended",
    outcome: "finished",
    history_messages: 2,
    run_id: started.run_id,
    runs_left: 29,
  });
}

it("sends only the trimmed live question and its definition after connecting", () => {
  update({ source: "live", draft: `  ${question}\n` });
  ask();
  const socket = Socket.instances[0];
  expect(socket.send).not.toHaveBeenCalled();
  socket.frame(liveHello);
  expect(JSON.parse(socket.send.mock.calls[0][0])).toEqual({
    type: "run",
    mode: "live",
    definition: preset("percent"),
    question,
  });
  expect(get().draft).toBe("");
  expect(get().run).toEqual({
    source: "live",
    definition: preset("percent"),
    scenario: null,
    question,
  });
});

it("rejects blank, over-long, and unavailable questions without sending", () => {
  const socket = connectLive();
  for (const draft of [" \n", "x".repeat(2001)]) {
    update({ draft });
    ask();
  }
  socket.frame(hello);
  update({ draft: question });
  ask();
  expect(socket.send).not.toHaveBeenCalled();
  expect(get().run).toBeNull();
});

it("waits for the interrupted live run to end before asking the next question", () => {
  const socket = connectLive();
  ask();
  socket.frame({ type: "event", event: started });
  newConversation();
  update({ draft: "Follow-up" });
  ask();
  expect(
    socket.send.mock.calls.map(([frame]) => JSON.parse(frame).type),
  ).toEqual(["run", "stop"]);
  socket.frame({
    type: "run_ended",
    outcome: "stopped",
    history_messages: 0,
    run_id: started.run_id,
    runs_left: 29,
  });
  expect(JSON.parse(socket.send.mock.lastCall?.[0])).toMatchObject({
    type: "run",
    question: "Follow-up",
  });
  expect(get().conversation).toEqual([
    {
      question,
      answer: null,
      note: "Stopped before the model answered.",
      remembered: false,
    },
  ]);
});

it("keeps completed live exchanges through a scripted run, then clears only on reset acknowledgement", () => {
  const socket = connectLive();
  ask();
  finishLive(socket);
  expect(get().conversation).toEqual([]);
  update({ source: "scripted" });
  ask();
  socket.frame({
    type: "run_ended",
    outcome: "finished",
    history_messages: 2,
    run_id: "scripted",
    runs_left: 28,
  });
  update({ source: "live", draft: "Second" });
  ask();
  expect(get().conversation).toEqual([
    { question, answer: finished.answer, note: null, remembered: true },
  ]);
  socket.frame({
    type: "error",
    code: "conversation_full",
    message: "Start a new conversation.",
    fatal: false,
  });
  expect(get()).toMatchObject({
    errorCode: "conversation_full",
    error: "Start a new conversation.",
  });
  newConversation();
  expect(JSON.parse(socket.send.mock.lastCall?.[0])).toEqual({ type: "reset" });
  expect(get().conversation).toHaveLength(1);
  socket.frame({ type: "reset_done" });
  expect(get()).toMatchObject({
    conversation: [],
    currentExchange: null,
    run: null,
    errorCode: null,
  });
});

it.each(["hello", "offline reset", "harness change"] as const)(
  "clears live history and the displayed exchange on %s",
  (trigger) => {
    const socket = connectLive();
    ask();
    finishLive(socket);
    update({ draft: "Second" });
    ask();
    finishLive(socket);
    expect(get().conversation).toHaveLength(1);
    if (trigger === "hello") socket.frame(liveHello);
    if (trigger === "offline reset") {
      connection.close();
      newConversation();
    }
    if (trigger === "harness change") {
      selectHarness("locked-down-reviewer");
      expect(JSON.parse(socket.send.mock.lastCall?.[0])).toEqual({
        type: "reset",
      });
    }
    expect(get()).toMatchObject({
      conversation: [],
      currentExchange: null,
      run: null,
    });
  },
);

it("starts fresh on a different definition even after the old conversation filled up", () => {
  const socket = connectLive();
  ask();
  finishLive(socket);
  update({ draft: "Another question" });
  ask();
  socket.frame({
    type: "error",
    code: "conversation_full",
    message: "Start again.",
    fatal: false,
  });
  expect(get().conversation).toHaveLength(1);
  ask(preset("review-code"), "Another question");
  expect(JSON.parse(socket.send.mock.lastCall?.[0])).toMatchObject({
    type: "run",
    mode: "live",
    definition: preset("review-code"),
  });
  expect(get().conversation).toEqual([]);
  expect(get().errorCode).toBeNull();
});

it.each(["deepgram", "browser"] as const)(
  "keeps the transcript and sends its %s hearing with a live question",
  (source) => {
    const socket = connectLive();
    const definition = catalog.presets.find((item) => item.voice.enabled);
    if (!definition) throw Error("Missing voice preset");
    const heard = { confidence: 0.93, duration_ms: 3200, source };
    ask(definition, question, heard);
    expect(JSON.parse(socket.send.mock.calls[0][0])).toEqual({
      type: "run",
      mode: "live",
      definition,
      question,
      heard,
    });
    expect(get().draft).toBe(question);
  },
);

it("sends a typed question on a voice harness without speech metadata", () => {
  const socket = connectLive();
  const definition = catalog.presets.find((item) => item.voice.enabled);
  ask(definition, question);
  expect(JSON.parse(socket.send.mock.calls[0][0])).toEqual({
    type: "run",
    mode: "live",
    definition,
    question,
  });
});

it("clears the active live exchange and resets server history on the first edit", () => {
  const socket = connectLive();
  ask();
  finishLive(socket);
  editField("description", "Changed");
  expect(get()).toMatchObject({
    run: null,
    currentExchange: null,
    conversation: [],
    playback: { events: [] },
  });
  editField("name", "Renamed");
  expect(
    socket.send.mock.calls.map(([frame]) => JSON.parse(frame).type),
  ).toEqual(["run", "reset"]);
});
it("asks before switching an edited draft and preserves the showcase when saving", async () => {
  vi.useFakeTimers();
  const data = new Map<string, string>();
  vi.stubGlobal("window", {
    navigator: {},
    localStorage: {
      getItem: (key: string) => data.get(key),
      setItem: (key: string, value: string) => data.set(key, value),
    },
  });
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockImplementation(() =>
        Promise.resolve(Response.json({ valid: true, problems: [] })),
      ),
  );
  editField("name", "New name");
  selectHarness(catalog.presets[1].id);
  expect(get().definition?.name).toBe("New name");
  expect(get().pendingSwitch).toBeTypeOf("function");
  update({ pendingSwitch: null });
  await vi.advanceTimersByTimeAsync(400);
  expect(saveDraft()).toBe(true);
  expect(get().saved).toHaveLength(1);
  expect(get().origin?.kind).toBe("saved");
  expect(catalog.presets[0].name).toBe("Everyday assistant");
  editField("description", "Another edit");
  selectHarness(catalog.presets[1].id);
  confirmSwitch();
  expect(get().definition).toEqual(catalog.presets[1]);
});
it("debounces checks, aborts old requests and ignores out-of-order replies", async () => {
  vi.useFakeTimers();
  const old = Promise.withResolvers<Response>();
  const fetch = vi
    .fn()
    .mockImplementationOnce(() => old.promise)
    .mockResolvedValueOnce(
      Response.json({
        valid: false,
        problems: [{ path: "permissions", message: "Newest problem" }],
      }),
    )
    .mockRejectedValueOnce(Error("offline"));
  vi.stubGlobal("fetch", fetch);
  editField("name", "One");
  await vi.advanceTimersByTimeAsync(399);
  editField("name", "Two");
  await vi.advanceTimersByTimeAsync(399);
  expect(fetch).not.toHaveBeenCalled();
  await vi.advanceTimersByTimeAsync(1);
  expect(JSON.parse(fetch.mock.calls[0][1].body).name).toBe("Two");
  editField("name", "Three");
  expect(fetch.mock.calls[0][1].signal.aborted).toBe(true);
  await vi.advanceTimersByTimeAsync(400);
  old.resolve(Response.json({ valid: true, problems: [] }));
  await vi.advanceTimersByTimeAsync(0);
  expect(get().problems[0].message).toBe("Newest problem");
  ask();
  expect(get().run).toBeNull();
  editField("name", "Offline");
  await vi.advanceTimersByTimeAsync(400);
  expect(get()).toMatchObject({ checking: false, problems: [] });
});

it.each([
  "delegate-log-count-asked",
  "delegate-log-count-asked-denied",
] as const)(
  "answers the inner id and retains the announced question while playback catches up in %s",
  (key) => {
    const definition = preset(key);
    update({
      definition,
      origin: { kind: "showcase", definition },
      scenario: catalog.scenarios.find(
        (scenario) => scenario.id === runs[key].scenario_id,
      ),
    });
    ask();
    const socket = Socket.instances[0];
    socket.frame(hello);
    const recorded = runs[key].events;
    const wrapper = event(
      key,
      "agent_event",
      (item) => item.event.type === "permission_requested",
    );
    for (const item of recorded.slice(0, wrapper.seq + 1))
      socket.frame({ type: "event", event: item });
    expect(get().pending?.request).toMatchObject({
      tool_use_id: "e1",
      agent: "explorer",
      outerSeq: wrapper.seq,
    });
    const answer = event(
      key,
      "agent_event",
      (item) =>
        item.event.type === "permission_decided" &&
        item.event.source === "user",
    );
    if (answer.event.type !== "permission_decided")
      throw Error("Missing inner decision");
    const pending = get().pending;
    receive({
      type: "event",
      event: {
        ...answer,
        event: { ...answer.event, tool_use_id: "unrelated" },
      },
    });
    expect(get().pending).toBe(pending);
    // The lead's own call may carry the same id; so may another sub-agent's.
    receive({ type: "event", event: { ...answer.event, seq: answer.seq } });
    expect(get().pending).toBe(pending);
    receive({ type: "event", event: { ...answer, tool_use_id: "t9" } });
    expect(get().pending).toBe(pending);
    const allowed = answer.event.decision === "allow";
    respond(allowed);
    expect(JSON.parse(socket.send.mock.lastCall?.[0])).toEqual({
      type: "permission",
      tool_use_id: "e1",
      allow: allowed,
    });
    // The same decision clears a still-pending question when the server times it out.
    update({ pending });
    socket.frame({ type: "event", event: answer });
    expect(get().pending).toBeNull();
    const state = get();
    expect(
      snapshot(
        definition,
        recorded,
        -1,
        state.answers,
        state.announcedPermission,
      ).transcript.permissions[0]?.request.agent,
    ).toBe("explorer");
  },
);
