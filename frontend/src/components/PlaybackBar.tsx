import { Pause, Play, SkipBack, SkipForward } from "lucide-react";
import { Slider } from "radix-ui";
import { useEffect } from "react";
import type { Speed } from "@/lib/playback";
import { dispatch, useWorkbench } from "@/lib/store";
import { IconButton } from "./ui/controls";
export function PlaybackBar() {
  const playback = useWorkbench((state) => state.playback);
  const pending = useWorkbench((state) => state.pending);
  const playing = playback.mode === "playing";
  const waiting = pending && playback.playhead === playback.events.length - 1;
  useEffect(() => {
    function keys(e: KeyboardEvent) {
      if (
        e.target instanceof Element &&
        e.target.closest(
          "input,textarea,select,[contenteditable=true],[role=dialog],[role=slider],[role=listbox],[role=tablist],[role=combobox]",
        )
      )
        return;
      // Space belongs to a focused button, including a step disclosure.
      if (
        e.code === "Space" &&
        e.target instanceof Element &&
        e.target.closest("button")
      )
        return;
      if (e.metaKey || e.altKey || e.ctrlKey) return;
      const action =
        e.code === "Space"
          ? playing
            ? "pause"
            : "play"
          : e.key === "ArrowLeft"
            ? "back"
            : e.key === "ArrowRight"
              ? "forward"
              : null;
      if (action) {
        e.preventDefault();
        dispatch({ type: action });
      }
    }
    window.addEventListener("keydown", keys);
    return () => window.removeEventListener("keydown", keys);
  }, [playing]);
  return (
    <section className="transport" aria-label="Playback controls">
      <IconButton label="Step back" onClick={() => dispatch({ type: "back" })}>
        <SkipBack />
      </IconButton>
      <IconButton
        label={playing ? "Pause" : "Play"}
        className="play-toggle"
        onClick={() => dispatch({ type: playing ? "pause" : "play" })}
      >
        {playing ? <Pause /> : <Play />}
      </IconButton>
      <IconButton
        label="Step forward"
        onClick={() => dispatch({ type: "forward" })}
      >
        <SkipForward />
      </IconButton>
      <select
        aria-label="Playback speed"
        value={playback.speed}
        onChange={(e) =>
          dispatch({ type: "speed", speed: Number(e.target.value) as Speed })
        }
      >
        {[0.5, 1, 2, 4].map((v) => (
          <option key={v} value={v}>
            {v}×
          </option>
        ))}
      </select>
      <Slider.Root
        className="slider"
        value={[Math.max(playback.playhead, 0)]}
        min={0}
        max={Math.max(0, playback.events.length - 1)}
        disabled={playback.events.length < 2}
        step={1}
        onValueChange={([index]) => dispatch({ type: "seek", index })}
      >
        <Slider.Track>
          <Slider.Range />
        </Slider.Track>
        <Slider.Thumb
          aria-label="Playback position"
          aria-valuetext={
            waiting
              ? "Waiting for your permission"
              : `Step ${playback.playhead + 1} of ${playback.events.length}`
          }
        />
      </Slider.Root>
      <small>
        {waiting
          ? "Waiting for you"
          : `${playback.playhead + 1} of ${playback.events.length}`}
      </small>
    </section>
  );
}
