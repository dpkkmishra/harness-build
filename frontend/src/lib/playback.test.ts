import { expect, it } from "vitest";
import { event, runs } from "@/test/recordings";
import { initialPlayback, interval, playback } from "./playback";

it("buffers the stream and advances only on ticks, including after the server ends", () => {
  const first = runs.percent.events[0],
    second = runs.percent.events[1];
  let s = playback(initialPlayback, { type: "start" });
  expect(s).toMatchObject({ mode: "playing", receiving: true, playhead: -1 });
  s = playback(s, { type: "receive", event: first });
  s = playback(s, { type: "tick" });
  expect(s.playhead).toBe(0);
  expect(playback(s, { type: "tick" })).toEqual(s);
  s = playback(s, { type: "receive", event: second });
  s = playback(s, { type: "end" });
  expect(s.mode).toBe("playing");
  s = playback(s, { type: "tick" });
  expect(s).toMatchObject({ mode: "ended", receiving: false, playhead: 1 });
  expect(playback(s, { type: "receive", event: first })).toBe(s);
  expect(playback(s, { type: "play" })).toMatchObject({
    playhead: 0,
    mode: "playing",
  });
});
it("pauses on manual navigation, clamps both ends, resumes and resets", () => {
  let s = { ...initialPlayback, events: runs.percent.events };
  s = playback(s, { type: "seek", index: 999 });
  expect(s.playhead).toBe(s.events.length - 1);
  expect(s.mode).toBe("paused");
  s = playback(s, { type: "seek", index: 1 });
  s = playback(s, { type: "play" });
  expect(s.playhead).toBe(1);
  s = playback(s, { type: "forward" });
  expect(s).toMatchObject({ mode: "paused", playhead: 2 });
  s = playback(s, { type: "play" });
  s = playback(s, { type: "back" });
  expect(s).toMatchObject({ mode: "paused", playhead: 1 });
  s = playback(s, { type: "pause" });
  expect(playback(s, { type: "tick" })).toBe(s);
  expect(playback(s, { type: "seek", index: -3 }).playhead).toBe(0);
  expect(playback(s, { type: "reset" })).toEqual(initialPlayback);
  expect(playback(initialPlayback, { type: "play" })).toBe(initialPlayback);
});
it("ends immediately when the run ends at the playhead", () => {
  expect(
    playback(
      { ...initialPlayback, events: runs.percent.events, playhead: 23 },
      { type: "end" },
    ).mode,
  ).toBe("ended");
});
it("uses the selected speed except while catching up to an outstanding request", () => {
  const request = event("save-note", "permission_requested");
  for (const speed of [0.5, 1, 2, 4] as const) {
    const s = playback(
      { ...initialPlayback, events: runs["save-note"].events },
      { type: "speed", speed },
    );
    expect(interval(s)).toBe(480 / speed);
    expect(interval(s, request.tool_use_id)).toBe(60);
    expect(interval({ ...s, playhead: request.seq }, request.tool_use_id)).toBe(
      480 / speed,
    );
  }
});
