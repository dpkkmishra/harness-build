import type {
  HarnessEvent,
  LiveHeard,
  Transcript,
} from "@/generated/harness-builder";
import { apiBaseUrl } from "./api";
import { permissionQuestion } from "./describe";
import { hasWireShape } from "./wire-shape";

interface Recognition {
  continuous: boolean;
  interimResults: boolean;
  onresult:
    | ((event: {
        results: ArrayLike<
          ArrayLike<{ transcript: string; confidence: number }>
        >;
      }) => void)
    | null;
  onerror: ((event: { error: string }) => void) | null;
  onend: (() => void) | null;
  start(): void;
  stop(): void;
  abort(): void;
}
type RecognitionConstructor = new () => Recognition;
type SpeechWindow = Window &
  typeof globalThis & {
    SpeechRecognition?: RecognitionConstructor;
    webkitSpeechRecognition?: RecognitionConstructor;
  };
export function browserSpeech(
  browser: SpeechWindow | undefined = typeof window === "undefined"
    ? undefined
    : window,
) {
  const Recognition =
    browser?.SpeechRecognition ?? browser?.webkitSpeechRecognition;
  const Recorder = browser?.MediaRecorder;
  const media = browser?.navigator.mediaDevices;
  const mime =
    typeof Recorder?.isTypeSupported === "function" &&
    ["audio/webm", "audio/mp4", "audio/ogg"].find((type) =>
      Recorder.isTypeSupported(type),
    );
  return {
    canSpeak: Boolean(browser?.speechSynthesis),
    say(text: string) {
      if (browser?.speechSynthesis)
        browser.speechSynthesis.speak(
          new browser.SpeechSynthesisUtterance(text),
        );
    },
    cancel: () => browser?.speechSynthesis?.cancel(),
    recognize: Recognition ? () => new Recognition() : null,
    record:
      mime && media?.getUserMedia
        ? async () => {
            const stream = await media.getUserMedia({ audio: true });
            const release = () => {
              for (const track of stream.getTracks()) track.stop();
            };
            try {
              return {
                recorder: new Recorder(stream, { mimeType: mime }),
                release,
              };
            } catch (error) {
              release();
              throw error;
            }
          }
        : null,
    upload: (body: Blob, signal: AbortSignal) =>
      (browser?.fetch?.bind(browser) ?? fetch)(
        `${apiBaseUrl()}/speech/transcribe`,
        {
          method: "POST",
          headers: { "Content-Type": body.type },
          body,
          signal,
        },
      ),
  };
}

export function narration(event: HarnessEvent) {
  if (event.type === "speech_spoken") return event.text;
  if (event.type === "permission_requested")
    return permissionQuestion(event.tool_name);
  return null;
}

type SpeechInput = Pick<
  ReturnType<typeof browserSpeech>,
  "record" | "recognize" | "upload"
>;
type Listener = {
  listening(): void;
  processing(): void;
  result(text: string, heard: LiveHeard): void;
  error(message: string): void;
};
function isTranscript(data: unknown): data is Transcript {
  return hasWireShape("Transcript", data);
}

function microphoneError(name: string) {
  if (
    [
      "NotAllowedError",
      "SecurityError",
      "not-allowed",
      "service-not-allowed",
    ].includes(name)
  )
    return "Microphone permission was refused.";
  if (["NotFoundError", "audio-capture"].includes(name))
    return "No microphone was found.";
  return "Could not hear the question. Please try again.";
}

// The caller owns one capture, including permission prompts and a pending upload.
export function captureQuestion(
  input: SpeechInput,
  server: boolean,
  listener: Listener,
) {
  const controller = new AbortController();
  let stopInput: (() => void) | undefined;
  let abortInput: (() => void) | undefined;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let finished = false;
  const finish = () => {
    if (finished) return false;
    finished = true;
    clearTimeout(timer);
    return true;
  };
  const fail = (message: string) => {
    if (finish()) listener.error(message);
  };
  const deliver = (text: string, heard: LiveHeard) => {
    if (text.trim() && text.trim().length <= 2000) {
      if (finish()) listener.result(text.trim(), heard);
    } else fail("Please ask a question between 1 and 2,000 characters long.");
  };
  const stop = () => {
    if (!stopInput || finished) return;
    clearTimeout(timer);
    const stopNow = stopInput;
    stopInput = undefined;
    listener.processing();
    stopNow();
  };
  const listening = () => {
    timer = setTimeout(stop, 15000);
    listener.listening();
  };
  const start = async () => {
    if (server && input.record) {
      const { recorder, release } = await input.record();
      if (finished) {
        release();
        return;
      }
      const pieces: Blob[] = [];
      recorder.ondataavailable = (event) => pieces.push(event.data);
      const stopRecorder = () => {
        if (recorder.state !== "inactive") recorder.stop();
        release();
      };
      stopInput = stopRecorder;
      abortInput = stopRecorder;
      recorder.onerror = () => {
        fail("The microphone could not finish recording.");
        stopRecorder();
      };
      recorder.onstop = async () => {
        release();
        if (finished) return;
        clearTimeout(timer);
        listener.processing();
        try {
          const response = await input.upload(
            new Blob(pieces, { type: recorder.mimeType }),
            controller.signal,
          );
          const data: unknown = await response.json();
          if (!response.ok) {
            fail(
              typeof data === "object" &&
                data &&
                "message" in data &&
                typeof data.message === "string"
                ? data.message
                : "Could not transcribe the recording. Please try again.",
            );
            return;
          }
          if (!isTranscript(data)) throw Error();
          deliver(data.transcript, {
            confidence: data.confidence,
            duration_ms: data.duration_ms,
            source: "deepgram",
          });
        } catch {
          fail("Could not transcribe the recording. Please try again.");
        }
      };
      try {
        recorder.start();
      } catch (error) {
        release();
        throw error;
      }
    } else if (!server && input.recognize) {
      const recognition = input.recognize();
      const started = Date.now();
      recognition.continuous = false;
      recognition.interimResults = false;
      recognition.onresult = (event) => {
        const result = event.results[0]?.[0];
        if (result)
          deliver(result.transcript, {
            confidence: result.confidence,
            duration_ms: Date.now() - started,
            source: "browser",
          });
        recognition.stop();
      };
      recognition.onerror = (event) => fail(microphoneError(event.error));
      recognition.onend = () => fail("No speech was heard. Please try again.");
      stopInput = () => recognition.stop();
      abortInput = () => recognition.abort();
      recognition.start();
    } else {
      fail("Speech input is unavailable.");
      return;
    }
    listening();
  };
  void start().catch((error) =>
    fail(microphoneError(error instanceof Error ? error.name : "")),
  );
  return {
    stop,
    cancel() {
      if (finish()) {
        controller.abort();
        abortInput?.();
      }
    },
  };
}
