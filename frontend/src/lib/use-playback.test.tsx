// @vitest-environment jsdom
import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { runs } from "@/test/recordings";
import { update, useWorkbench } from "./store";
import { usePlaybackClock } from "./use-playback";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.useRealTimers();
});
it("suspends the clock in a hidden tab and resumes from the displayed step", () => {
  vi.useFakeTimers();
  const hidden = vi.spyOn(document, "hidden", "get").mockReturnValue(false);
  update({
    playback: {
      ...useWorkbench.getInitialState().playback,
      events: runs.percent.events,
      mode: "playing",
    },
  });
  renderHook(usePlaybackClock);
  act(() => vi.advanceTimersByTime(480));
  expect(useWorkbench.getState().playback.playhead).toBe(0);
  act(() => {
    hidden.mockReturnValue(true);
    document.dispatchEvent(new Event("visibilitychange"));
  });
  act(() => vi.advanceTimersByTime(2000));
  expect(useWorkbench.getState().playback.playhead).toBe(0);
  act(() => {
    hidden.mockReturnValue(false);
    document.dispatchEvent(new Event("visibilitychange"));
  });
  act(() => vi.advanceTimersByTime(480));
  expect(useWorkbench.getState().playback.playhead).toBe(1);
});
