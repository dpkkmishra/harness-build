import { useEffect, useState } from "react";
import { interval } from "./playback";
import { dispatch, useWorkbench } from "./store";
export function usePlaybackClock() {
  const p = useWorkbench((s) => s.playback),
    pending = useWorkbench((s) => s.pending);
  const [visible, setVisible] = useState(true);
  useEffect(() => {
    const sync = () => setVisible(!document.hidden);
    sync();
    document.addEventListener("visibilitychange", sync);
    return () => document.removeEventListener("visibilitychange", sync);
  }, []);
  const delay = interval(p, pending?.request.tool_use_id),
    canTick =
      visible && p.mode === "playing" && p.playhead < p.events.length - 1;
  const index = p.playhead;
  useEffect(() => {
    if (!canTick) return;
    const id = setTimeout(() => {
      if (
        !document.hidden &&
        useWorkbench.getState().playback.playhead === index
      )
        dispatch({ type: "tick" });
    }, delay);
    return () => clearTimeout(id);
  }, [index, delay, canTick]);
  return { canTick, delay };
}
