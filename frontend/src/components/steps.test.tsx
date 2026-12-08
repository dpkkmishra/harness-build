// @vitest-environment jsdom
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { connection, dispatch, update, useWorkbench } from "@/lib/store";
import { catalog, event, preset, runs } from "@/test/recordings";
import { Workbench } from "./Workbench";

const initial = useWorkbench.getInitialState();
const events = runs.percent.events;
beforeEach(() => {
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  );
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json(catalog)));
  vi.spyOn(connection, "connect").mockImplementation(() => {});
  update({ ...initial, catalog, definition: preset("percent") });
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

async function openWorkbench(playhead = -1) {
  update({
    playback: {
      ...initial.playback,
      events: playhead < 0 ? [] : events,
      playhead,
      furthestStep: playhead,
      mode: playhead < 0 ? "idle" : "paused",
    },
  });
  await act(async () => {
    render(<Workbench />);
  });
  return {
    user: userEvent.setup(),
    steps: within(screen.getByRole("tabpanel", { name: "Steps" })),
    canvas: within(screen.getByRole("region", { name: "Harness loop" })),
  };
}

it("starts with an empty Steps panel and a collapsed, expandable log", async () => {
  const { steps, user, canvas } = await openWorkbench();
  expect(
    steps.getByText("Nothing has run yet. Pick a question and press Ask."),
  ).toBeDefined();
  expect(screen.queryByRole("button", { name: "Close inspector" })).toBeNull();
  expect(screen.getByRole("button", { name: "Steps panel" })).toBeDefined();
  const expand = screen.getByRole("button", { name: "Expand log" });
  expect(expand.getAttribute("aria-expanded")).toBe("false");
  await user.click(expand);
  expect(
    screen
      .getByRole("button", { name: "Collapse log" })
      .getAttribute("aria-expanded"),
  ).toBe("true");

  fireEvent.click(canvas.getByRole("button", { name: /Call model/ }));
  expect(
    screen.getByRole("tab", { name: "Harness" }).getAttribute("aria-selected"),
  ).toBe("true");
  expect(
    screen
      .getByRole("button", { name: "Limits" })
      .getAttribute("aria-expanded"),
  ).toBe("true");
  expect(screen.getByLabelText("Longest reply (tokens)")).toBeDefined();
});

it("groups reached steps by turn and mounts only the playhead's details", async () => {
  const { steps } = await openWorkbench(events.length - 1);
  const headers = steps.getAllByRole("button", { expanded: false });
  expect(headers.length + 1).toBe(
    events.filter((item) => item.type !== "node_started").length,
  );
  const headings = steps.getAllByRole("heading", { level: 3 });
  expect(headings.map((heading) => heading.textContent)).toEqual([
    "Turn 1",
    "Turn 2",
  ]);
  expect(
    headers[0].compareDocumentPosition(headings[0]) &
      Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();
  expect(steps.getByRole("button", { expanded: true }).dataset.node).toBe(
    "answer",
  );
  expect(steps.queryByText("Context window")).toBeNull();
  act(() =>
    dispatch({ type: "seek", index: event("percent", "context_built").seq }),
  );
  expect(steps.getByRole("button", { expanded: true }).dataset.node).toBe(
    "build_context",
  );
  expect(steps.getByText("Context window")).toBeDefined();
  act(() => {
    dispatch({ type: "play" });
    dispatch({ type: "tick" });
    dispatch({ type: "tick" });
  });
  expect(steps.getByRole("button", { expanded: true }).dataset.node).toBe(
    "call_model",
  );
  expect(steps.queryByText("Context window")).toBeNull();
});

it("seeks and highlights from a header, closes with Space, and follows station and log clicks", async () => {
  const { steps, user, canvas } = await openWorkbench(events.length - 2);
  act(() => dispatch({ type: "play" }));
  const model = steps.getByRole("button", {
    name: /The model asked for calculator/,
  });
  const station = canvas.getByRole("button", { name: /Call model/ });
  await user.click(model);
  expect(useWorkbench.getState().playback).toMatchObject({
    playhead: 4,
    mode: "paused",
  });
  expect(steps.getByRole("button", { expanded: true })).toBe(model);
  expect(station.getAttribute("data-selected")).toBe("true");
  await user.keyboard("{ArrowDown}");
  expect(document.activeElement?.getAttribute("data-node")).toBe("route_tool");
  await user.keyboard("{ArrowUp}");
  expect(document.activeElement).toBe(model);
  await user.keyboard(" ");
  expect(steps.queryByRole("button", { expanded: true })).toBeNull();
  expect(station.getAttribute("data-selected")).toBe("true");
  expect(useWorkbench.getState().playback.mode).toBe("paused");
  await user.keyboard("{Enter}");
  expect(steps.getByRole("button", { expanded: true })).toBe(model);

  fireEvent.click(canvas.getByRole("button", { name: /Run tool/ }));
  expect(
    steps.getByRole("button", { name: "Close station settings" }),
  ).toBeDefined();
  expect(steps.getByRole("button", { expanded: true })).toBe(model);
  fireEvent.click(canvas.getByRole("button", { name: /Build context/ }));
  expect(
    steps.queryByRole("button", { name: "Close station settings" }),
  ).toBeNull();
  expect(steps.getByRole("button", { expanded: true }).dataset.stepIndex).toBe(
    "2",
  );
  await user.click(screen.getByRole("button", { name: "Expand log" }));
  const log = within(screen.getByRole("table"));
  await user.click(log.getAllByRole("button")[0]);
  expect(steps.getByRole("button", { expanded: true }).dataset.node).toBe(
    "question",
  );
  await user.click(screen.getByRole("button", { name: "Play" }));
  expect(
    canvas
      .getAllByRole("button")
      .some((button) => button.hasAttribute("data-selected")),
  ).toBe(false);
});

it("switches both the track and stations at a canvas width of 980 pixels", async () => {
  let resizeDiagram: (width: number) => void = () => {
    throw new Error("Canvas was not observed");
  };
  vi.stubGlobal(
    "ResizeObserver",
    class {
      constructor(
        private notify: (
          entries: { contentRect: { width: number; height: number } }[],
        ) => void,
      ) {}
      observe(element: Element) {
        if (element.classList.contains("diagram")) {
          resizeDiagram = (width) =>
            this.notify([{ contentRect: { width, height: 700 } }]);
        }
      }
      unobserve() {}
      disconnect() {}
    },
  );
  const { canvas } = await openWorkbench();
  const model = canvas.getByRole("button", { name: /Call model/ });
  const node = model.closest<HTMLElement>(".react-flow__node");
  const track = screen
    .getByRole("region", { name: "Harness loop" })
    .querySelector(".track-art");
  for (const [width, artWidth, left, top] of [
    [980, 1092, 722, 38],
    [979, 860, 662, 168],
  ]) {
    act(() => resizeDiagram(width));
    expect(track?.getAttribute("width")).toBe(String(artWidth));
    expect(node?.style.transform.replaceAll(" ", "")).toContain(
      `translate(${left}px,${top}px)`,
    );
  }
});

it("follows incoming results and scrolls the new disclosure into view", async () => {
  const { steps, user } = await openWorkbench();
  const scroll = vi.fn();
  const descriptor = Object.getOwnPropertyDescriptor(
    HTMLElement.prototype,
    "scrollIntoView",
  );
  Object.defineProperty(HTMLElement.prototype, "scrollIntoView", {
    configurable: true,
    value: scroll,
  });
  try {
    act(() => {
      update({ panel: "steps" });
      dispatch({ type: "start" });
      dispatch({ type: "receive", event: events[0] });
      dispatch({ type: "tick" });
    });
    await user.click(steps.getByRole("button", { expanded: true }));
    expect(useWorkbench.getState().playback.mode).toBe("playing");
    act(() => {
      for (const item of events.slice(1, 3)) {
        dispatch({ type: "receive", event: item });
        dispatch({ type: "tick" });
      }
    });
    const open = steps.getByRole("button", { expanded: true });
    expect(open.dataset.node).toBe("build_context");
    expect(scroll.mock.lastCall?.[0]).toMatchObject({ block: "nearest" });
    expect(scroll.mock.contexts.at(-1)).toBe(open.parentElement);
  } finally {
    if (descriptor)
      Object.defineProperty(
        HTMLElement.prototype,
        "scrollIntoView",
        descriptor,
      );
    else Reflect.deleteProperty(HTMLElement.prototype, "scrollIntoView");
  }
});

it("opens the selected step's editor without clearing the finished run until an edit", async () => {
  const { steps, user } = await openWorkbench(events.length - 1);
  await user.click(steps.getByRole("button", { name: "Edit settings" }));
  expect(
    screen
      .getByRole("button", { name: "Instructions" })
      .getAttribute("aria-expanded"),
  ).toBe("true");
  expect(useWorkbench.getState().playback.events).toEqual(events);
});

it("opens recorded inner steps on the child's loop and compares both contexts at the handoff", async () => {
  const key = "delegate-log-count";
  const recorded = runs[key].events;
  const definition = preset(key);
  const { steps, user } = await openWorkbench();
  act(() =>
    update({
      definition,
      playback: {
        ...initial.playback,
        events: recorded,
        playhead: recorded.length - 1,
        furthestStep: recorded.length - 1,
        mode: "paused",
      },
    }),
  );
  const canvas = within(screen.getByRole("region", { name: "Harness loop" }));
  const caption = () => document.querySelector(".nested-caption")?.textContent;
  // The run has ended on the lead's answer: there is no second loop to choose.
  expect(canvas.queryByRole("radio", { name: "Main loop" })).toBeNull();
  expect(caption()).toBeUndefined();
  const nested = within(steps.getByRole("region", { name: "explorer steps" }));
  expect(
    nested
      .getAllByRole("heading", { level: 3 })
      .map((heading) => heading.textContent),
  ).toEqual(["explorer · Turn 1", "explorer · Turn 2"]);
  expect(nested.getAllByRole("button", { expanded: false })).toHaveLength(
    recorded.filter(
      (item) =>
        item.type === "agent_event" && item.event.type !== "node_started",
    ).length,
  );
  const start = event(key, "agent_started");
  await user.click(
    steps.getByRole("button", { name: /Handed a task to explorer/ }),
  );
  expect(steps.getByText(start.task)).toBeDefined();
  expect(
    steps.getByText(start.definition.tools.enabled.join(", ")),
  ).toBeDefined();
  expect(steps.getByText("Turn limit").nextSibling?.textContent).toBe(
    String(start.definition.loop.max_turns),
  );
  expect(
    steps.getByText(
      "It starts with an empty context: it sees the task and nothing else from this conversation.",
    ),
  ).toBeDefined();
  expect(
    steps.getByText(
      "The permission rules and hooks of this harness apply to everything it does.",
    ),
  ).toBeDefined();
  expect(
    (canvas.getByRole("radio", { name: "explorer" }) as HTMLInputElement)
      .checked,
  ).toBe(true);
  expect(caption()).toBe(
    "explorer works in its own context. Only its final message returns.",
  );
  await user.click(canvas.getByRole("radio", { name: "Main loop" }));
  expect(caption()).toBeUndefined();
  const station = canvas.getByRole("button", {
    name: "Sub-agent explorer, working",
  });
  expect(station.dataset.state).toBe("active");
  fireEvent.click(station);
  expect(canvas.getByText("explorer · Turn 1")).toBeDefined();
  await user.click(canvas.getByRole("radio", { name: "Main loop" }));
  await user.click(nested.getByRole("button", { name: /read_file returned/ }));
  expect(
    canvas.getByRole("button", { name: /Run tool read_file, ok/ }).dataset
      .selected,
  ).toBe("true");
  expect(steps.getByRole("heading", { name: "read_file input" })).toBeDefined();
  expect(steps.getAllByRole("button", { expanded: true })).toHaveLength(1);
  await user.click(
    steps.getByRole("button", { name: /explorer reported back after/ }),
  );
  expect(steps.getByRole("heading", { name: "Context" })).toBeDefined();
  expect(
    steps.getByText("explorer at its largest: 2,902 tokens"),
  ).toBeDefined();
  expect(
    steps.getByText("Main loop when it delegated: 315 tokens"),
  ).toBeDefined();
  expect(
    Array.from(
      document.querySelectorAll<HTMLElement>(".step-row .score-meter span"),
      (bar) => bar.style.width,
    ),
  ).toEqual(["100%", "11%"]);
  expect(
    steps.getByText("Returned to the main loop: 66 characters"),
  ).toBeDefined();
  expect(steps.getByText("Tokens in").nextSibling?.textContent).toBe("3,131");
  expect(steps.getByText("Tokens out").nextSibling?.textContent).toBe("38");
  expect(steps.getByText("It changed nothing")).toBeDefined();
  await user.click(screen.getByRole("button", { name: "Expand log" }));
  await user.click(screen.getByRole("button", { name: "Sub-agents" }));
  expect(
    screen.getByRole("button", {
      name: "explorer: The model asked for read_file.",
    }),
  ).toBeDefined();
  expect(
    screen.queryByRole("button", {
      name: "The model asked for delegate.",
    }),
  ).toBeNull();
});
