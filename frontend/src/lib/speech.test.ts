import { afterEach, expect, it, vi } from "vitest";
import {
  filler,
  receptionist,
  spoken,
  voiceRun,
} from "@/test/fixtures/showcase";
import { browserSpeech, captureQuestion } from "./speech";
import {
  ask,
  dispatch,
  setSpeakAnswers,
  stop,
  update,
  useWorkbench,
} from "./store";

const transcript = {
  transcript: "Can I come in Thursday morning?",
  confidence: 0.93,
  duration_ms: 3200,
};
function setup() {
  const track = { stop: vi.fn() };
  const getUserMedia = vi.fn(async () => ({ getTracks: () => [track] }));
  class Recorder {
    static isTypeSupported = vi.fn((type: string) => type === "audio/mp4");
    mimeType: string;
    state = "inactive";
    ondataavailable: ((event: { data: Blob }) => void) | null = null;
    onstop: (() => Promise<void>) | null = null;
    start = vi.fn(() => {
      this.state = "recording";
    });
    stop = vi.fn(() => {
      this.state = "inactive";
      this.ondataavailable?.({ data: new Blob(["voice"]) });
      uploaded = this.onstop?.() ?? Promise.resolve();
    });
    constructor(_stream: unknown, options: { mimeType: string }) {
      this.mimeType = options.mimeType;
      recorders.push(this);
    }
  }
  let uploaded = Promise.resolve();
  const recorders: Recorder[] = [];
  class Recognition {
    onresult:
      | ((event: {
          results: { transcript: string; confidence: number }[][];
        }) => void)
      | null = null;
    onerror: ((event: { error: string }) => void) | null = null;
    onend: (() => void) | null = null;
    start = vi.fn();
    stop = vi.fn();
    abort = vi.fn();
    continuous = true;
    interimResults = true;
    constructor() {
      recognizers.push(this);
    }
  }
  const recognizers: Recognition[] = [];
  const fetch = vi.fn(async (_url: string, _options: RequestInit) =>
    Response.json(transcript),
  );
  const synthesis = { speak: vi.fn(), cancel: vi.fn() };
  vi.stubGlobal("window", {
    navigator: { mediaDevices: { getUserMedia } },
    MediaRecorder: Recorder,
    SpeechRecognition: Recognition,
    fetch,
    speechSynthesis: synthesis,
    SpeechSynthesisUtterance: class {
      constructor(public text: string) {}
    },
  });
  const listener = {
    listening: vi.fn(),
    processing: vi.fn(),
    error: vi.fn(),
    result: vi.fn(),
  };
  const speech = browserSpeech(window);
  const capture = async (server = true) => {
    const session = captureQuestion(speech, server, listener);
    await Promise.resolve();
    await Promise.resolve();
    return session;
  };
  return {
    track,
    getUserMedia,
    fetch,
    recorders,
    get recognize() {
      return recognizers[0];
    },
    listener,
    capture,
    uploaded: () => uploaded,
    speech,
    synthesis,
  };
}
afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
  update(useWorkbench.getInitialState());
});

it.each(["button", "timer"])(
  "records only after a press and releases the microphone on %s stop",
  async (method) => {
    vi.useFakeTimers();
    const device = setup();
    expect(device.getUserMedia).not.toHaveBeenCalled();
    const session = await device.capture();
    expect(device.getUserMedia).toHaveBeenCalledExactlyOnceWith({
      audio: true,
    });
    expect(device.recorders[0].start).toHaveBeenCalledOnce();
    if (method === "timer") {
      vi.advanceTimersByTime(14999);
      expect(device.track.stop).not.toHaveBeenCalled();
      vi.advanceTimersByTime(1);
    } else session.stop();
    expect(device.track.stop).toHaveBeenCalled();
    await device.uploaded();
    const [url, options] = device.fetch.mock.calls[0];
    expect(url).toMatch(/\/speech\/transcribe$/);
    expect(options).toMatchObject({
      method: "POST",
      headers: { "Content-Type": "audio/mp4" },
    });
    expect(await (options.body as Blob).text()).toBe("voice");
    expect(device.listener.result).toHaveBeenCalledExactlyOnceWith(
      transcript.transcript,
      { source: "deepgram", confidence: 0.93, duration_ms: 3200 },
    );
  },
);

it.each([
  [400, "empty_audio", "That recording is empty."],
  [403, "origin_not_allowed", "This origin is not allowed."],
  [413, "audio_too_large", "That recording is too large."],
  [415, "unsupported_audio", "This audio format is not supported."],
  [429, "rate_limited", "You have sent too many recordings recently."],
  [429, "speech_limit", "Speech transcription is used up for today."],
  [502, "speech_failed", "Transcription failed."],
  [503, "speech_unavailable", "Speech transcription is unavailable."],
] as const)(
  "preserves the server message for %i %s",
  async (status, code, message) => {
    const device = setup();
    device.fetch.mockResolvedValueOnce(
      Response.json({ code, message }, { status }),
    );
    (await device.capture()).stop();
    await device.uploaded();
    expect(device.listener.error).toHaveBeenCalledExactlyOnceWith(message);
    expect(device.listener.result).not.toHaveBeenCalled();
    expect(device.track.stop).toHaveBeenCalled();
  },
);
it.each(["offline", "invalid JSON", "missing confidence"])(
  "handles %s from the upload",
  async (failure) => {
    const device = setup();
    if (failure === "offline")
      device.fetch.mockRejectedValueOnce(Error("offline"));
    else
      device.fetch.mockResolvedValueOnce(
        failure === "invalid JSON"
          ? new Response("unreadable")
          : Response.json({ transcript: "test" }),
      );
    (await device.capture()).stop();
    await device.uploaded();
    expect(device.listener.error).toHaveBeenCalledWith(
      "Could not transcribe the recording. Please try again.",
    );
    expect(device.listener.result).not.toHaveBeenCalled();
  },
);
it.each([
  ["NotAllowedError", "Microphone permission was refused."],
  ["NotFoundError", "No microphone was found."],
])("explains %s", async (name, message) => {
  const device = setup();
  device.getUserMedia.mockRejectedValueOnce(new DOMException("", name));
  await device.capture();
  await Promise.resolve();
  expect(device.listener.error).toHaveBeenCalledWith(message);
  expect(device.fetch).not.toHaveBeenCalled();
});
it("releases a late microphone grant after cancellation", async () => {
  const device = setup();
  const session = captureQuestion(device.speech, true, device.listener);
  session.cancel();
  await Promise.resolve();
  await Promise.resolve();
  expect(device.track.stop).toHaveBeenCalled();
  expect(device.listener.listening).not.toHaveBeenCalled();
  expect(device.fetch).not.toHaveBeenCalled();
});
it("recognizes one browser utterance and sends its own confidence and duration", async () => {
  vi.useFakeTimers();
  const device = setup();
  await device.capture(false);
  expect(device.recognize).toMatchObject({
    continuous: false,
    interimResults: false,
  });
  expect(device.recognize.start).toHaveBeenCalledOnce();
  vi.advanceTimersByTime(2300);
  device.recognize.onresult?.({
    results: [[{ transcript: "Thursday please", confidence: 0.77 }]],
  });
  device.recognize.onend?.();
  expect(device.recognize.stop).toHaveBeenCalled();
  expect(device.listener.result).toHaveBeenCalledExactlyOnceWith(
    "Thursday please",
    { confidence: 0.77, duration_ms: 2300, source: "browser" },
  );
  expect(device.listener.error).not.toHaveBeenCalled();
  expect(device.getUserMedia).not.toHaveBeenCalled();
  expect(device.fetch).not.toHaveBeenCalled();
});
it("explains refused browser recognition", async () => {
  const device = setup();
  await device.capture(false);
  device.recognize.onerror?.({ error: "not-allowed" });
  expect(device.listener.error).toHaveBeenCalledWith(
    "Microphone permission was refused.",
  );
});
it("speaks a filler, permission and answer once on first playback only", () => {
  const { synthesis } = setup();
  update({ definition: receptionist });
  dispatch({ type: "start" });
  for (const event of voiceRun) dispatch({ type: "receive", event });
  for (const _event of voiceRun) dispatch({ type: "tick" });
  dispatch({ type: "tick" });
  expect(synthesis.speak.mock.calls.map(([words]) => words.text)).toEqual([
    filler.text,
    "May book_appointment run with this input?",
    spoken.text,
  ]);
  dispatch({ type: "end" });
  dispatch({ type: "seek", index: 0 });
  dispatch({ type: "play" });
  for (const _event of voiceRun) dispatch({ type: "tick" });
  expect(synthesis.speak).toHaveBeenCalledTimes(3);
});
it("cancels immediately on Stop, mute or another question", () => {
  const { synthesis } = setup();
  update({ definition: receptionist });
  dispatch({ type: "start" });
  dispatch({ type: "receive", event: filler });
  stop();
  dispatch({ type: "tick" });
  expect(synthesis.speak).not.toHaveBeenCalled();
  expect(synthesis.cancel).toHaveBeenCalledTimes(1);
  setSpeakAnswers(false);
  dispatch({ type: "start" });
  dispatch({ type: "receive", event: filler });
  dispatch({ type: "tick" });
  expect(synthesis.speak).not.toHaveBeenCalled();
  expect(synthesis.cancel).toHaveBeenCalledTimes(2);
  update({ connection: "Connected", hello: null });
  ask(receptionist, {
    id: "example",
    preset_id: receptionist.id,
    title: "Example",
    question: "Hello",
    shows: [],
    spoken: true,
  });
  expect(synthesis.cancel).toHaveBeenCalledTimes(3);
});
