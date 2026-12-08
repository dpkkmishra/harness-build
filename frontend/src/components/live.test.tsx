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
import type { ContentBlock, HarnessEvent } from "@/generated/harness-builder";
import { snapshot } from "@/lib/snapshot";
import { connection, receive, update, useWorkbench } from "@/lib/store";
import {
  finished,
  liveHello,
  modelCalled,
  question,
  started,
  thinking,
  waiting,
} from "@/test/fixtures/live";
import { catalog, event, preset } from "@/test/recordings";
import { AskPanel } from "./AskPanel";
import { StepDetails } from "./StepDetails";

const definition = preset("percent");
const liveRun = {
  definition,
  source: "live",
  scenario: null,
  question,
} as const;
const initial = useWorkbench.getInitialState();
beforeEach(() =>
  update({
    ...initial,
    origin: { kind: "showcase", definition: definition },
    catalog,
    definition,
    scenario: catalog.scenarios[0],
    connection: "Connected",
    hello: liveHello,
  }),
);
afterEach(() => {
  cleanup();
  connection.close();
  vi.restoreAllMocks();
});

it.each([null, { ...liveHello, live_available: false, live_model: null }])(
  "explains a scripted-only server and lets the visitor switch back",
  async (hello) => {
    update({ hello });
    render(<AskPanel view={snapshot(definition, [], -1)} />);
    const user = userEvent.setup();
    const sources = within(
      screen.getByRole("radiogroup", { name: "Question source" }),
    );
    await user.click(sources.getByRole("radio", { name: "Your own question" }));
    expect(
      screen.getByText("This server answers scripted questions only"),
    ).toBeDefined();
    expect(
      screen.getByText(
        "To ask your own, run Harness Builder with a model key. The README shows how.",
      ),
    ).toBeDefined();
    expect(screen.queryByRole("textbox")).toBeNull();
    expect(
      screen.getByRole<HTMLButtonElement>("button", { name: "Ask" }).disabled,
    ).toBe(true);
    await user.click(
      sources.getByRole("radio", { name: "Scripted questions" }),
    );
    expect(screen.getByText("What to look for")).toBeDefined();
  },
);

it("preserves newlines and composition, submits on Enter, and clears the draft", async () => {
  const send = vi.spyOn(connection, "send").mockReturnValue(true);
  const user = userEvent.setup();
  render(<AskPanel view={snapshot(definition, [], -1)} />);
  await user.click(screen.getByRole("radio", { name: "Your own question" }));
  const input = screen.getByRole<HTMLTextAreaElement>("textbox", {
    name: "Your question",
  });
  expect(
    screen.getByText(
      `Answered by ${liveHello.live_model}. The harness on the canvas decides what it may do.`,
    ),
  ).toBeDefined();
  expect(
    screen.getByRole<HTMLButtonElement>("button", { name: "Ask" }).disabled,
  ).toBe(true);
  expect(screen.queryByRole("button", { name: "New conversation" })).toBeNull();
  await user.type(input, "First{Shift>}{Enter}{/Shift}second");
  fireEvent.keyDown(input, { key: "Enter", isComposing: true });
  expect(input.value).toBe("First\nsecond");
  expect(send).not.toHaveBeenCalled();
  expect(
    screen.getByRole<HTMLButtonElement>("button", { name: "Ask" }).disabled,
  ).toBe(false);
  await user.keyboard("{Enter}");
  expect(send).toHaveBeenCalledExactlyOnceWith({
    type: "run",
    mode: "live",
    question: "First\nsecond",
    definition,
  });
  expect(input.value).toBe("");
  expect(input.disabled).toBe(true);
  expect(
    screen.getByRole<HTMLButtonElement>("button", { name: "Stop" }).disabled,
  ).toBe(false);
  await user.click(screen.getByRole("radio", { name: "Scripted questions" }));
  expect(send).toHaveBeenCalledTimes(1);
  expect(screen.getByRole("button", { name: "Stop" })).toBeDefined();
});

it("shows the character count only near the limit", () => {
  update({ source: "live", draft: "a".repeat(1799) });
  render(<AskPanel view={snapshot(definition, [], -1)} />);
  expect(screen.queryByText(/\/ 2000/)).toBeNull();
  act(() => update({ draft: "a".repeat(1800) }));
  expect(screen.getByText("1800 / 2000")).toBeDefined();
});

it("announces the active station then shows the memory notice exactly where it applies", () => {
  vi.spyOn(connection, "send").mockReturnValue(true);
  update({ source: "live", draft: question });
  const panel = render(<AskPanel view={snapshot(definition, [], -1)} />);
  fireEvent.click(screen.getByRole("button", { name: "Ask" }));
  act(() => {
    receive({ type: "event", event: started });
    receive({ type: "event", event: waiting });
  });
  panel.rerender(
    <AskPanel view={snapshot(definition, [started, waiting], 1)} />,
  );
  expect(screen.getByText("Calling the model…").getAttribute("aria-live")).toBe(
    "polite",
  );
  act(() =>
    receive({
      type: "run_ended",
      history_messages: 0,
      outcome: "stopped",
      runs_left: 29,
      run_id: started.run_id,
    }),
  );
  act(() =>
    update({
      playback: {
        ...useWorkbench.getState().playback,
        playhead: 1,
        mode: "ended",
      },
    }),
  );
  expect(screen.getByText("Stopped before the model answered.")).toBeDefined();
  expect(
    screen.getByText("The model will not remember this exchange."),
  ).toBeDefined();
  expect(
    screen.getByRole("button", { name: "New conversation" }),
  ).toBeDefined();
  act(() => update({ draft: "Second" }));
  fireEvent.click(screen.getByRole("button", { name: "Ask" }));
  panel.rerender(<AskPanel view={snapshot(definition, [], -1)} />);
  expect(screen.getByText("Second")).toBeDefined();
  expect(screen.getByText("Stopped before the model answered.")).toBeDefined();
  expect(
    screen.getAllByText("The model will not remember this exchange."),
  ).toHaveLength(1);
});

it("repeats the recorded live question on another harness even with the scripted source selected", () => {
  const send = vi.spyOn(connection, "send").mockReturnValue(true);
  update({ run: liveRun, outcome: "finished" });
  render(<AskPanel view={snapshot(definition, [started, finished], 1)} />);
  fireEvent.click(screen.getByRole("button", { name: "Locked-down reviewer" }));
  expect(send).toHaveBeenCalledExactlyOnceWith({
    type: "run",
    mode: "live",
    question,
    definition: preset("review-code"),
  });
});

it.each(["conversation_full", "live_limit", "rate_limited"] as const)(
  "offers a reset in the %s notice only when applicable",
  (code) => {
    const send = vi.spyOn(connection, "send").mockReturnValue(true);
    update({ errorCode: code, error: "Server message." });
    render(<AskPanel view={snapshot(definition, [], -1)} />);
    const notice = within(screen.getByRole("alert"));
    expect(notice.getByText("Server message.")).toBeDefined();
    const reset = notice.queryByRole("button", { name: "New conversation" });
    if (code === "conversation_full") {
      expect(reset).not.toBeNull();
      if (reset) fireEvent.click(reset);
      expect(send).toHaveBeenCalledExactlyOnceWith({ type: "reset" });
    } else expect(reset).toBeNull();
  },
);

function inspectEvent(item: HarnessEvent) {
  return render(
    <StepDetails events={[item]} index={0} definition={definition} />,
  );
}

it.each(["model_called", "context_built"] as const)(
  "renders provider data safely in %s",
  (type) => {
    const content = [
      thinking,
      { ...thinking, data: { ...thinking.data, type: "redacted_thinking" } },
      { ...thinking, data: { type: "sample", value: 42 } },
      { ...thinking, data: {} },
    ] satisfies ContentBlock[];
    const item =
      type === "model_called"
        ? { ...modelCalled, response: { ...modelCalled.response, content } }
        : {
            ...event("percent", "context_built"),
            messages: [{ role: "assistant", content } as const],
          };
    inspectEvent(item);
    expect(screen.getAllByText("Hidden reasoning")).toHaveLength(2);
    expect(document.body.textContent).not.toContain(thinking.data.signature);
    expect(
      screen.getByText("Provider data (sample)").closest("details")?.open,
    ).toBe(false);
    expect(screen.getByText("Provider data (unknown)")).toBeDefined();
  },
);

it.each([
  [0, "A new conversation"],
  [4, "4 earlier messages from this conversation"],
] as const)("describes %i earlier messages", (count, label) => {
  inspectEvent({ ...started, history_messages: count });
  expect(screen.getByText(label)).toBeDefined();
});
