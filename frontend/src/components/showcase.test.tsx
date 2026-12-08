// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { HarnessEvent } from "@/generated/harness-builder";
import { snapshot } from "@/lib/snapshot";
import { connection, update, useWorkbench } from "@/lib/store";
import {
  finished,
  liveHello,
  modelCalled,
  modelFailed,
} from "@/test/fixtures/live";
import {
  accepted,
  coding,
  codingRun,
  completePlan,
  filler,
  guard,
  heard,
  helpdesk,
  hit,
  hitRun,
  loaded,
  passed,
  plan,
  receptionist,
  researcher,
  retrievalRun,
  retrieved,
  reused,
  routed,
  sendBack,
  spoken,
  stored,
  voiceRun,
} from "@/test/fixtures/showcase";
import { catalog } from "@/test/recordings";
import { AskPanel } from "./AskPanel";
import { HarnessDetails } from "./HarnessDetails";
import { StepDetails } from "./StepDetails";

beforeEach(() =>
  update({
    ...useWorkbench.getInitialState(),
    catalog,
    definition: receptionist,
    hello: liveHello,
  }),
);
afterEach(() => {
  cleanup();
  connection.close();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});
function step(event: HarnessEvent) {
  return render(
    <StepDetails events={[event]} index={0} definition={receptionist} />,
  );
}
it("lists the queries, ranking, scores, passage text and search cost", () => {
  step(retrieved);
  for (const text of [
    ...retrieved.queries,
    "hybrid search · local stand-in",
    "[1] Hardware warranty",
    "92% · keyword #2, vector #5",
    "60% · keyword only",
    "51% · vector only",
    retrieved.passages[0].text,
    "5 dropped. 52 tokens added.",
  ])
    expect(screen.getByText(text)).toBeDefined();
});
it("lists known and unknown citation numbers and the decision", () => {
  step({
    ...accepted,
    citations: [1, 9],
    unknown: [9],
    action: "flagged",
    grounded: false,
  });
  expect(screen.getByRole("heading", { name: "Flagged" })).toBeDefined();
  expect(screen.getAllByText("[9]")).toHaveLength(2);
  expect(screen.getByText("[1]")).toBeDefined();
});
it("marks the speech confidence floor and shows where the transcript came from", () => {
  const { container } = step(heard);
  expect(screen.getByText(heard.transcript)).toBeDefined();
  expect(screen.getByText("93% confidence. Minimum 60%.")).toBeDefined();
  expect(screen.getByText("scripted · 3.2 s")).toBeDefined();
  expect(
    container.querySelector<HTMLElement>(".score-meter i")?.style.left,
  ).toBe("60%");
});
it("plays the spoken answer on demand and shows a filler's text", () => {
  const speak = vi.fn();
  vi.stubGlobal("speechSynthesis", { speak, cancel: vi.fn() });
  vi.stubGlobal(
    "SpeechSynthesisUtterance",
    class {
      constructor(public text: string) {}
    },
  );
  step(spoken);
  fireEvent.click(screen.getByRole("button", { name: "Play" }));
  expect(speak.mock.calls[0][0].text).toBe(spoken.text);
  expect(screen.getByText("About 6 s")).toBeDefined();
  cleanup();
  step(filler);
  expect(screen.getByText(filler.text)).toBeDefined();
  expect(screen.queryByRole("button", { name: "Play" })).toBeNull();
});
it("shows tool origin and the final grounding and spoken form", () => {
  step(routed);
  expect(screen.getByText("api")).toBeDefined();
  expect(screen.getByText("clinic-api")).toBeDefined();
  cleanup();
  const final = retrievalRun.find((event) => event.type === "run_finished");
  if (!final) throw Error("Missing answer");
  step({ ...final, spoken: "The policy covers it." });
  expect(screen.getByText("Grounded")).toBeDefined();
  expect(screen.getByText("yes")).toBeDefined();
  expect(screen.getByText("The policy covers it.")).toBeDefined();
});
it.each([researcher, receptionist, catalog.presets[0]])(
  "shows configured tool groups and sections for $name",
  (definition) => {
    render(<HarnessDetails definition={definition} catalog={catalog} />);
    for (const section of ["Voice", "Retrieval", "Skills"])
      expect(screen.getByRole("button", { name: section })).toBeDefined();
    fireEvent.click(screen.getByRole("button", { name: "Tools" }));
    for (const name of [
      "Functions",
      "MCP tools (crm)",
      "API actions (clinic-api)",
    ])
      expect(screen.getByRole("group", { name })).toBeDefined();
    fireEvent.click(screen.getByRole("button", { name: "Skills" }));
    for (const skill of definition.skills.enabled)
      expect(
        screen.getByText(
          catalog.skills.find((item) => item.name === skill)?.description ?? "",
        ),
      ).toBeDefined();
  },
);
function transcript(events: HarnessEvent[], definition = receptionist) {
  const scenario = catalog.scenarios.find(
    (item) => item.preset_id === definition.id,
  );
  if (!scenario) throw Error("Missing question");
  const playhead = events.length - 1;
  update({
    definition,
    scenario,
    run: {
      definition,
      source: "scripted",
      scenario,
      question: scenario.question,
    },
    playback: { ...useWorkbench.getState().playback, events, playhead },
  });
  return render(<AskPanel view={snapshot(definition, events, playhead)} />);
}
it("marks spoken questions and shows confidence and the spoken answer", () => {
  transcript(voiceRun);
  expect(
    within(
      screen.getByRole("button", { name: /Book a Thursday visit/ }),
    ).getByRole("img", { name: "Spoken question" }),
  ).toBeDefined();
  expect(screen.getByText("Heard with 93% confidence")).toBeDefined();
  expect(screen.getByRole("heading", { name: "Spoken as" })).toBeDefined();
  expect(screen.getByRole("button", { name: "Play" })).toBeDefined();
});
it("selects the retrieval step from a citation", () => {
  transcript(retrievalRun, researcher);
  fireEvent.click(screen.getByRole("button", { name: "Source 3" }));
  expect(useWorkbench.getState()).toMatchObject({
    panel: "steps",
    inspectorTab: "steps",
    playback: {
      selection: {
        index: retrievalRun.findIndex(
          (event) => event.type === "context_retrieved",
        ),
      },
    },
  });
});
it.each([
  [true, true, true, true, true, true],
  [true, false, true, false, false, true],
  [true, true, false, false, true, false],
  [false, true, true, false, false, false],
  [true, false, false, false, false, false],
])(
  "gates voice controls on harness and capabilities",
  (voice, synthesis, recognition, server, showSwitch, showMicrophone) => {
    if (synthesis)
      vi.stubGlobal("speechSynthesis", { cancel: vi.fn(), speak: vi.fn() });
    if (recognition) vi.stubGlobal("webkitSpeechRecognition", class {});
    if (server) {
      vi.stubGlobal("MediaRecorder", { isTypeSupported: () => true });
      vi.stubGlobal("navigator", { mediaDevices: { getUserMedia: vi.fn() } });
    }
    update({
      source: "live",
      hello: { ...liveHello, speech_available: server },
    });
    render(
      <AskPanel view={snapshot(voice ? receptionist : researcher, [], -1)} />,
    );
    const toggle = screen.queryByRole("switch", { name: "Speak answers" });
    expect(Boolean(toggle)).toBe(showSwitch);
    if (toggle) expect(toggle.getAttribute("aria-checked")).toBe("true");
    expect(
      Boolean(screen.queryByRole("button", { name: "Record question" })),
    ).toBe(showMicrophone);
  },
);

it("keeps earlier spoken exchanges and opens the handbook from an earlier answer", () => {
  const scenario = catalog.scenarios.find(
    (item) => item.preset_id === researcher.id,
  );
  if (!scenario) throw Error("Missing question");
  update({
    definition: researcher,
    conversation: [
      {
        question: heard.transcript,
        answer: "See the policy [3].",
        spoken: "See the policy.",
        confidence: heard.confidence,
        retrieval: retrieved,
        remembered: true,
        note: null,
      },
    ],
    run: {
      definition: researcher,
      question: scenario.question,
      source: "live",
      scenario: null,
    },
  });
  render(<AskPanel view={snapshot(researcher, [], -1)} />);
  fireEvent.click(screen.getByRole("button", { name: "Source 3" }));
  const playback = useWorkbench.getState().playback;
  const view = snapshot(
    researcher,
    playback.events,
    playback.playhead,
    {},
    null,
    undefined,
    playback,
  );
  expect(view.earlierRetrieval).toBe(retrieved);
  expect(view.selectedNode).toBe("retrieve");
  expect(screen.getByText("Heard with 93% confidence")).toBeDefined();
  expect(screen.getByText("See the policy.")).toBeDefined();
});

it.each([true, false])(
  "records on request and handles upload success %s",
  async (success) => {
    const release = vi.fn();
    const getUserMedia = vi.fn(async () => ({
      getTracks: () => [{ stop: release }],
    }));
    class Recorder {
      static isTypeSupported(type: string) {
        return type === "audio/webm";
      }
      mimeType = "audio/webm";
      state = "inactive";
      onstop: (() => void) | null = null;
      ondataavailable: ((event: { data: Blob }) => void) | null = null;
      start() {
        this.state = "recording";
      }
      stop() {
        this.state = "inactive";
        this.ondataavailable?.({ data: new Blob(["voice"]) });
        this.onstop?.();
      }
    }
    vi.stubGlobal("MediaRecorder", Recorder);
    vi.stubGlobal("navigator", { mediaDevices: { getUserMedia } });
    const message = "You have sent too many recordings recently.";
    const result = {
      transcript: heard.transcript,
      confidence: heard.confidence,
      duration_ms: heard.duration_ms,
    };
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        success
          ? Response.json(result)
          : Response.json({ code: "rate_limited", message }, { status: 429 }),
      ),
    );
    const send = vi.spyOn(connection, "send").mockReturnValue(true);
    update({
      source: "live",
      draft: "Existing draft",
      connection: "Connected",
      hello: { ...liveHello, speech_available: true },
    });
    render(<AskPanel view={snapshot(receptionist, [], -1)} />);
    expect(getUserMedia).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Record question" }));
    expect(await screen.findByText("Listening… 0 s")).toBeDefined();
    fireEvent.click(screen.getByRole("button", { name: "Stop recording" }));
    expect(release).toHaveBeenCalled();
    const box = screen.getByRole<HTMLTextAreaElement>("textbox", {
      name: "Your question",
    });
    if (success) {
      await waitFor(() => expect(box.value).toBe(heard.transcript));
      expect(send).toHaveBeenCalledExactlyOnceWith({
        type: "run",
        mode: "live",
        question: heard.transcript,
        definition: receptionist,
        heard: {
          source: "deepgram",
          confidence: heard.confidence,
          duration_ms: heard.duration_ms,
        },
      });
    } else {
      expect((await screen.findByRole("alert")).textContent).toContain(message);
      expect(box.value).toBe("Existing draft");
      expect(send).not.toHaveBeenCalled();
    }
  },
);

it("shows cache evidence, age, floor, fallback and storage reason", () => {
  const { container, rerender } = render(
    <StepDetails events={[guard]} index={0} definition={helpdesk} />,
  );
  expect(screen.getByText(/the numbers differ/)).toBeDefined();
  expect(screen.getByText(guard.matched_question)).toBeDefined();
  expect(screen.getByText("Stored 32 seconds ago.")).toBeDefined();
  expect(
    container.querySelector<HTMLElement>(".score-meter span")?.style.width,
  ).toBe("97%");
  expect(
    container.querySelector<HTMLElement>(".score-meter i")?.style.left,
  ).toBe("94%");
  rerender(
    <StepDetails
      events={[
        { ...hit, kind: "exact", similarity: null, semantic_available: false },
      ]}
      index={0}
      definition={helpdesk}
    />,
  );
  expect(screen.getByText(/Only exact matching was used/)).toBeDefined();
  for (const [age, text] of [
    [0.002, "Stored less than a second ago."],
    [1, "Stored 1 second ago."],
    [600, "Stored 10 minutes ago."],
  ] as const) {
    rerender(
      <StepDetails
        events={[{ ...hit, age_seconds: age }]}
        index={0}
        definition={helpdesk}
      />,
    );
    expect(screen.getByText(text)).toBeDefined();
  }
  rerender(
    <StepDetails
      events={[{ ...stored, stored: false, reason: "used_a_tool" }]}
      index={0}
      definition={helpdesk}
    />,
  );
  expect(screen.getByText("Not stored: the answer used a tool.")).toBeDefined();
});
it("explains prefix reuse for successful and failed calls and separates provider counts", () => {
  const prefix = { total_tokens: 100, reused_tokens: 64, broken_by: null };
  const call = {
    ...modelCalled,
    prefix,
    usage: {
      ...modelCalled.usage,
      cache_read_input_tokens: 37,
      cache_creation_input_tokens: 42,
    },
  };
  const { container, rerender } = step(call);
  expect(screen.getByText("64 of 100 tokens reused.")).toBeDefined();
  expect(
    container.querySelector<HTMLElement>(".score-meter span")?.style.width,
  ).toBe("64%");
  expect(
    screen.getByText(/Everything before the new messages was unchanged/),
  ).toBeDefined();
  expect(
    screen.getByText("Read from cache").nextElementSibling?.textContent,
  ).toBe("37");
  expect(
    screen.getByText("Written to cache").nextElementSibling?.textContent,
  ).toBe("42");
  for (const [broken_by, part] of [
    ["tools", "tools"],
    ["system", "system prompt"],
    ["history", "earlier messages"],
  ] as const) {
    const failed = {
      ...modelFailed,
      prefix: { ...prefix, broken_by },
    };
    rerender(<StepDetails events={[failed]} index={0} definition={coding} />);
    expect(
      screen.getByText(
        `The ${part} changed, so the provider's cache starts again from there.`,
      ),
    ).toBeDefined();
    expect(screen.queryByText("Read from cache")).toBeNull();
  }
});
it("shows file results, plan states, finish actions, tool reuse and final checks", () => {
  const { rerender } = step(loaded);
  for (const text of [
    "AGENTS.md · 20 characters",
    "notes.md · 8,100 characters, cut",
    "missing.md · not found",
  ])
    expect(screen.getByText(text)).toBeDefined();
  const show = (event: HarnessEvent) =>
    rerender(<StepDetails events={[event]} index={0} definition={coding} />);
  show(plan);
  for (const label of ["Done", "In progress", "To do"])
    expect(screen.getByText(label)).toBeDefined();
  show(sendBack);
  expect(screen.getByText("Not passed yet: run_tests.")).toBeDefined();
  expect(screen.getByText("Edit the file")).toBeDefined();
  expect(screen.getByText("Sent back to the model")).toBeDefined();
  show({ ...sendBack, action: "flagged" });
  expect(
    screen.getByText(
      "Shown with a warning: the checks did not pass and no send-backs were left",
    ),
  ).toBeDefined();
  show(passed);
  expect(screen.getByText("Accepted")).toBeDefined();
  expect(screen.getByText("Tools passed: run_tests.")).toBeDefined();
  show(reused);
  expect(screen.getByText("Reused")).toBeDefined();
  show({ ...finished, plan: completePlan.steps, finish_passed: true });
  expect(screen.getAllByText("Done")).toHaveLength(3);
  expect(screen.getByText("Finish checks: passed")).toBeDefined();
  show({ ...finished, finish_passed: false });
  expect(screen.getByText("Finish checks: not passed")).toBeDefined();
  show({ ...finished, cached: true });
  expect(screen.getByText("Answered from the cache")).toBeDefined();
});
it("rewinds the Ask checklist with the playhead and tags only the cached answer", () => {
  const { rerender } = transcript(codingRun, coding);
  const first = codingRun.findIndex((event) => event.type === "plan_updated");
  expect(screen.getAllByText("Done")).toHaveLength(3);
  rerender(<AskPanel view={snapshot(coding, codingRun, first)} />);
  expect(screen.getAllByText("Done")).toHaveLength(1);
  expect(screen.getByText("In progress")).toBeDefined();
  rerender(<AskPanel view={snapshot(coding, codingRun, first - 1)} />);
  expect(screen.queryByRole("region", { name: "Plan" })).toBeNull();
  expect(screen.queryByText("From the cache")).toBeNull();
  cleanup();
  transcript(hitRun, helpdesk);
  expect(screen.getByText("From the cache")).toBeDefined();
});
