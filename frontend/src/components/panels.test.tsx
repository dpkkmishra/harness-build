// @vitest-environment jsdom
import { act, cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { snapshot } from "@/lib/snapshot";
import { connection, update, useWorkbench } from "@/lib/store";
import exports from "@/test/fixtures/exports.json";
import { coding, hit, loaded, plan, stored } from "@/test/fixtures/showcase";
import { catalog, event, preset, runs } from "@/test/recordings";
import { AskPanel, Unreachable } from "./AskPanel";
import { ExportDialog } from "./ExportDialog";
import { Inspector } from "./Inspector";
import { RunLog } from "./RunLog";

const d = preset("percent"),
  reviewer = preset("review-code"),
  initial = useWorkbench.getInitialState();
beforeEach(() =>
  update({
    ...initial,
    catalog,
    definition: d,
    scenario: catalog.scenarios[0],
  }),
);
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});
it("groups native and cross-harness questions", async () => {
  const u = userEvent.setup();
  render(<AskPanel view={snapshot(d, [], -1)} />);
  const others = screen.getByText("Written for other harnesses");

  const group = others.closest("details");
  if (!group) throw Error("Missing other question group");
  for (const q of catalog.scenarios) {
    const item = screen.getByText(q.title);
    expect(group.contains(item)).toBe(q.preset_id !== d.id);
  }
  await u.click(screen.getByText("What is our API key?"));
  expect(screen.getByText(catalog.scenarios[3].shows[0])).toBeDefined();
});
it.each([true, false])(
  "sends permission %s and collapses the card",
  async (allow) => {
    const u = userEvent.setup(),
      request = event("save-note", "permission_requested"),
      sent = vi.spyOn(connection, "send").mockReturnValue(true);
    update({
      pending: { request, deadline: Date.now() + 60000 },
      run: {
        definition: d,
        scenario: catalog.scenarios[1],
        question: catalog.scenarios[1].question,
        source: "scripted",
      },
    });
    render(
      <AskPanel view={snapshot(d, runs["save-note"].events, request.seq)} />,
    );
    await u.click(
      screen.getByRole("button", { name: allow ? "Allow" : "Refuse" }),
    );
    expect(sent).toHaveBeenCalledExactlyOnceWith({
      type: "permission",
      tool_use_id: request.tool_use_id,
      allow,
    });
    expect(screen.queryByRole("button", { name: "Allow" })).toBeNull();
    expect(
      screen.getByText(`You ${allow ? "allowed" : "refused"} add_note.`),
    ).toBeDefined();
  },
);
it("shows only reached log rows and seeks to the selected event", async () => {
  const u = userEvent.setup(),
    events = runs.percent.events;
  update({ playback: { ...initial.playback, events, playhead: 6 } });
  render(
    <RunLog
      view={snapshot(d, events, 6)}
      collapsed={false}
      toggle={() => {}}
    />,
  );
  expect(screen.getAllByRole("row")).toHaveLength(5);
  expect(screen.queryByText("Allowed by default.")).toBeNull();
  await u.click(
    screen.getByRole("button", { name: "The model asked for calculator." }),
  );
  expect(useWorkbench.getState().playback).toMatchObject({
    mode: "paused",
    playhead: 4,
  });
});
it("shows the reviewer's editable hooks and ordered permission rules", async () => {
  update({ inspectorTab: "steps" });
  const u = userEvent.setup();
  render(<Inspector view={snapshot(reviewer, [], -1)} />);
  await u.click(screen.getByRole("tab", { name: "Harness" }));
  await u.click(screen.getByRole("button", { name: "Hooks" }));
  expect(screen.getAllByDisplayValue("Block")).toHaveLength(2);
  expect(screen.getByDisplayValue("Redact")).toBeDefined();
  await u.click(screen.getByRole("button", { name: "Permissions" }));
  expect(
    within(screen.getByRole("group", { name: "Rule 3" })).getByDisplayValue(
      "search_docs",
    ),
  ).toBeDefined();
});
it("loads each export on demand and copies the server content", async () => {
  const u = userEvent.setup(),
    fetch = vi
      .fn()
      .mockResolvedValueOnce(Response.json(exports.markdown))
      .mockResolvedValueOnce(Response.json(exports.python));
  vi.stubGlobal("fetch", fetch);
  const copy = vi.spyOn(navigator.clipboard, "writeText").mockResolvedValue();
  update({ exportOpen: true });
  render(<ExportDialog definition={reviewer} />);
  await screen.findByText(exports.markdown.filename);
  await u.click(screen.getByRole("tab", { name: "Python" }));
  await screen.findByText(exports.python.filename);
  expect(screen.getByRole("dialog").querySelector("code")?.textContent).toBe(
    exports.python.content,
  );
  await u.click(screen.getByRole("button", { name: "Copy" }));
  expect(copy).toHaveBeenCalledWith(exports.python.content);
  expect(screen.getByRole("button", { name: "Copied" })).toBeDefined();
  await u.click(screen.getByRole("tab", { name: "Markdown" }));
  await screen.findByText(exports.markdown.filename);
  expect(fetch).toHaveBeenCalledTimes(2);
});
it("explains how to reach the API and retries the real catalog request", async () => {
  const u = userEvent.setup(),
    fetch = vi.fn().mockRejectedValue(Error("offline"));
  vi.stubGlobal("fetch", fetch);
  render(<Unreachable />);
  expect(
    screen.getByRole("heading", {
      name: "Can't reach the Harness Builder server",
    }),
  ).toBeDefined();
  expect(screen.getByText(/uv run uvicorn/)).toBeDefined();
  await act(
    async () =>
      await u.click(screen.getByRole("button", { name: "Try again" })),
  );
  expect(fetch).toHaveBeenCalledOnce();
  expect(useWorkbench.getState().catalogError).toBe("offline");
});

it("retries an export error without losing previously loaded formats", async () => {
  const u = userEvent.setup();
  const fetch = vi
    .fn()
    .mockResolvedValueOnce(Response.json(exports.markdown))
    .mockResolvedValueOnce(
      new Response("Export temporarily unavailable", { status: 503 }),
    )
    .mockResolvedValueOnce(Response.json(exports.python));
  vi.stubGlobal("fetch", fetch);
  update({ exportOpen: true });
  render(<ExportDialog definition={reviewer} />);
  await screen.findByText(exports.markdown.filename);
  await u.click(screen.getByRole("tab", { name: "Python" }));
  expect((await screen.findByRole("alert")).textContent).toContain(
    "Export temporarily unavailable",
  );
  await u.click(screen.getByRole("button", { name: "Try again" }));
  await screen.findByText(exports.python.filename);
  await u.click(screen.getByRole("tab", { name: "Markdown" }));
  await screen.findByText(exports.markdown.filename);
  expect(fetch).toHaveBeenCalledTimes(3);
});

it("exports the current draft after editing a previously exported harness", async () => {
  const fetch = vi
    .fn()
    .mockResolvedValueOnce(Response.json(exports.markdown))
    .mockResolvedValueOnce(
      Response.json({ ...exports.markdown, content: "Edited settings" }),
    );
  vi.stubGlobal("fetch", fetch);
  update({ exportOpen: true });
  const rendered = render(<ExportDialog definition={reviewer} />);
  await screen.findByText(exports.markdown.filename);
  act(() => update({ exportOpen: false }));
  const changed = { ...reviewer, description: "Changed in the editor" };
  rendered.rerender(<ExportDialog definition={changed} />);
  act(() => update({ exportOpen: true }));
  await screen.findByText("Edited settings");
  expect(JSON.parse(fetch.mock.lastCall?.[1].body).definition).toEqual(changed);
});

it("filters cache lookups and stores, plan updates and stationless instruction loads", async () => {
  const user = userEvent.setup();
  const events = [loaded, plan, hit, stored];
  render(
    <RunLog
      view={snapshot(coding, events, 3)}
      collapsed={false}
      toggle={() => {}}
    />,
  );
  await user.click(screen.getByRole("button", { name: "Cache" }));
  expect(screen.getByText(/Answered from the cache/)).toBeDefined();
  expect(screen.getByText("Stored the answer for next time.")).toBeDefined();
  expect(screen.queryByText(/Updated the plan/)).toBeNull();
  await user.click(screen.getByRole("button", { name: "Tools" }));
  expect(
    screen.getByText("Updated the plan: 1 of 3 steps done."),
  ).toBeDefined();
  expect(screen.queryByText(/Stored the answer/)).toBeNull();
  await user.click(screen.getByRole("button", { name: "Context" }));
  expect(screen.getByText(/Loaded project instructions/)).toBeDefined();
});

it.each([
  "delegate-log-count-asked",
  "delegate-log-count-asked-denied",
] as const)(
  "shows the visitor the explorer's question and follows the handoff through %s",
  async (key) => {
    const recorded = runs[key].events;
    const definition = preset(key);
    const start = event(key, "agent_started");
    const finish = event(key, "agent_finished");
    const wrapper = event(
      key,
      "agent_event",
      (item) => item.event.type === "permission_requested",
    );
    if (wrapper.event.type !== "permission_requested")
      throw Error("Missing request");
    const request = {
      ...wrapper.event,
      agent: wrapper.agent,
      callerId: wrapper.tool_use_id,
      outerSeq: wrapper.seq,
    };
    const scenario = catalog.scenarios.find(
      (item) => item.id === runs[key].scenario_id,
    );
    if (!scenario) throw Error(key);
    update({
      definition,
      scenario,
      run: {
        definition,
        source: "scripted",
        scenario,
        question: scenario.question,
      },
    });
    vi.spyOn(connection, "send").mockReturnValue(true);
    const panel = (index: number) => (
      <AskPanel
        view={snapshot(
          definition,
          recorded,
          index,
          useWorkbench.getState().answers,
        )}
      />
    );
    const { rerender } = render(panel(start.seq - 1));
    expect(screen.queryByText("Handed to explorer.")).toBeNull();
    rerender(panel(start.seq));
    expect(screen.getByText("Handed to explorer.")).toBeDefined();
    act(() => update({ pending: { request, deadline: Date.now() + 60000 } }));
    rerender(panel(wrapper.seq));
    const card = within(
      screen.getByRole("region", { name: "explorer is asking" }),
    );
    expect(
      card.getByRole("heading", { name: "explorer is asking" }),
    ).toBeDefined();
    const allow = key === "delegate-log-count-asked";
    await userEvent
      .setup()
      .click(card.getByRole("button", { name: allow ? "Allow" : "Refuse" }));
    rerender(panel(finish.seq));
    expect(
      screen.getByText(
        `You ${allow ? "allowed" : "refused"} read_file for explorer.`,
      ),
    ).toBeDefined();
    expect(screen.getByText("explorer reported back.")).toBeDefined();
    expect(screen.queryByText("Handed to explorer.")).toBeNull();
    rerender(
      <AskPanel
        view={snapshot(
          definition,
          runs["delegate-turn-limit"].events,
          event("delegate-turn-limit", "agent_finished").seq,
        )}
      />,
    );
    expect(screen.getByText("explorer stopped early.")).toBeDefined();
  },
);
