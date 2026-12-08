import { Mic, Play, Square } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { browserSpeech, captureQuestion } from "@/lib/speech";
import { ask, update, useWorkbench } from "@/lib/store";
import { Button } from "./ui/controls";

export function PlaySpeech({ text }: { text: string }) {
  const speech = browserSpeech();
  return (
    <Button
      disabled={!speech.canSpeak}
      onClick={() => {
        speech.cancel();
        speech.say(text);
      }}
    >
      <Play size={13} />
      Play
    </Button>
  );
}

export function Microphone({ server }: { server: boolean }) {
  const speech = browserSpeech();
  const definition = useWorkbench((state) => state.definition);
  const capture = useRef<ReturnType<typeof captureQuestion> | null>(null);
  const [phase, setPhase] = useState<
    "ready" | "starting" | "listening" | "processing"
  >("ready");
  const [elapsed, setElapsed] = useState(0);
  useEffect(() => () => capture.current?.cancel(), []);
  useEffect(() => {
    if (phase !== "listening") return;
    const started = Date.now();
    const timer = setInterval(
      () => setElapsed(Math.floor((Date.now() - started) / 1000)),
      250,
    );
    return () => clearInterval(timer);
  }, [phase]);
  if (!(server ? speech.record : speech.recognize)) return null;
  const press = () => {
    if (phase === "listening") {
      capture.current?.stop();
      return;
    }
    setPhase("starting");
    setElapsed(0);
    update({ error: null, errorCode: null });
    capture.current = captureQuestion(speech, server, {
      listening: () => setPhase("listening"),
      processing: () => setPhase("processing"),
      result(text, heard) {
        setPhase("ready");
        update({ draft: text });
        ask(definition, text, heard);
      },
      error(message) {
        setPhase("ready");
        update({ error: message, errorCode: null });
      },
    });
  };
  return (
    <>
      <Button
        className="microphone"
        aria-label={
          phase === "listening" ? "Stop recording" : "Record question"
        }
        disabled={phase === "starting" || phase === "processing"}
        onClick={press}
      >
        {phase === "listening" ? <Square size={16} /> : <Mic size={16} />}
      </Button>
      {phase === "listening" && <small>Listening… {elapsed} s</small>}
      {phase === "processing" && <small>Transcribing…</small>}
    </>
  );
}
