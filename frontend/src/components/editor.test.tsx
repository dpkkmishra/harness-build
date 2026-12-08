// @vitest-environment jsdom
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { DefinitionCheck } from "@/generated/harness-builder";
import { localProblems } from "@/lib/checks";
import { connection, selectHarness, update, useWorkbench } from "@/lib/store";
import { catalog } from "@/test/recordings";
import { Workbench } from "./Workbench";

const state = useWorkbench.getState;
let validation: DefinitionCheck = { valid: true, problems: [] };
beforeEach(() => {
  validation = { valid: true, problems: [] };
  localStorage.clear();
  update(useWorkbench.getInitialState(), true);
  vi.spyOn(connection, "connect").mockImplementation(() => {});
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  );
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) =>
      Response.json(url.endsWith("/catalog") ? catalog : validation),
    ),
  );
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

async function openEditor() {
  render(<Workbench />);
  await userEvent
    .setup()
    .click(await screen.findByRole("tab", { name: "Harness" }));
}
const editor = () => within(screen.getByRole("tabpanel", { name: "Harness" }));
const button = (name: string) => editor().getByRole("button", { name });
const click = (name: string) => fireEvent.click(button(name));
function change(label: string, value: string) {
  fireEvent.change(editor().getByLabelText(label), { target: { value } });
}
const dialog = () => within(screen.getByRole("dialog"));
async function ready() {
  await waitFor(() => expect(state().checking).toBe(false));
}

it("changes every section and updates the station graph and collapsed summaries", async () => {
  await openEditor();
  change("Name", "Updated");
  change("Description", "My draft");
  click("Instructions");
  change("System prompt", "Answer briefly.");
  click("Instructions");
  expect(editor().getByText("15 characters")).toBeDefined();
  click("Tools");
  const functions = within(editor().getByRole("group", { name: "Functions" }));
  fireEvent.click(functions.getByRole("button", { name: "Clear" }));
  expect(state().definition?.tools.enabled).toEqual([]);
  fireEvent.click(functions.getByRole("button", { name: "Enable all" }));
  change("When a tool is not enabled", "stop");
  click("Skills");
  fireEvent.click(editor().getByLabelText(catalog.skills[0].name));
  click("Permissions");
  fireEvent.click(editor().getByRole("radio", { name: "Refuse" }));
  click("Add rule");
  const rule = within(editor().getByRole("group", { name: "Rule 3" }));
  fireEvent.change(rule.getByLabelText("Tool"), {
    target: { value: "mcp__crm__*" },
  });
  fireEvent.change(rule.getByLabelText("Decision"), {
    target: { value: "ask" },
  });
  fireEvent.click(rule.getByRole("button", { name: "Move up" }));
  expect(state().definition?.permissions.rules[1]).toMatchObject({
    tool: "mcp__crm__*",
    decision: "ask",
  });
  click("Hooks");
  click("Add hook");
  const hook = within(editor().getByRole("group", { name: "Hook 3" }));
  fireEvent.change(hook.getByLabelText("Type"), {
    target: { value: "redact" },
  });
  fireEvent.change(hook.getByLabelText("Replacement"), {
    target: { value: "Hidden" },
  });
  const canvas = within(screen.getByRole("region", { name: "Harness loop" }));
  for (const [section, station] of [
    ["Compaction", "Compaction"],
    ["Truncation", "Truncation"],
    ["Retrieval", "Retrieve"],
    ["Voice", "Listen"],
  ]) {
    expect(
      canvas.queryByRole("button", { name: new RegExp(station) }),
    ).toBeNull();
    fireEvent.click(editor().getByRole("switch", { name: section }));
    expect(
      canvas.getByRole("button", { name: new RegExp(station) }),
    ).toBeDefined();
  }
  click("Compaction");
  change("Messages to keep", "7");
  click("Truncation");
  change("Longest tool result (characters)", "63");
  click("Retrieval");
  change("Passages kept", "3");
  fireEvent.click(editor().getByLabelText("Citations required"));
  expect(canvas.queryByRole("button", { name: /Check answer/ })).toBeNull();
  click("Voice");
  change("Filler sentence", "Checking.");
  click("Limits");
  change("Turns", "11");
  expect(state().definition).toMatchObject({
    name: "Updated",
    description: "My draft",
    tools: { on_unknown_tool: "stop" },
    skills: { enabled: [catalog.skills[0].name] },
    context: {
      system_prompt: "Answer briefly.",
      compaction: { keep_last_messages: 7 },
      truncation: { max_result_chars: 63 },
    },
    permissions: { default: "deny" },
    retrieval: { keep: 3 },
    voice: { filler: "Checking." },
    loop: { max_turns: 11 },
  });
  expect(state().definition?.tools.hooks[2]).toMatchObject({
    type: "redact",
    replacement: "Hidden",
  });
});

it("keeps invalid input separate, blocks Ask, and jumps to the offending section", async () => {
  await openEditor();
  click("Limits");
  change("Turns", "0");
  expect(state().definition?.loop.max_turns).toBe(8);
  expect(editor().getByText("Enter 1 or more.")).toBeDefined();
  expect(editor().getByText("1 problem")).toBeDefined();
  expect(
    screen.getByText("Fix 1 problem in the Harness tab first"),
  ).toBeDefined();
  expect(
    screen.getByRole<HTMLButtonElement>("button", { name: "Ask" }).disabled,
  ).toBe(true);
  click("Instructions");
  fireEvent.click(screen.getByRole("button", { name: "Show problem" }));
  expect(editor().getByLabelText<HTMLInputElement>("Turns").value).toBe("0");
  change("Turns", "7");
  await ready();
  expect(
    screen.getByRole<HTMLButtonElement>("button", { name: "Ask" }).disabled,
  ).toBe(false);
});
it("reports server problems in the matching section", async () => {
  await openEditor();
  validation = {
    valid: false,
    problems: [
      { path: "permissions.rules.0.tool", message: "Check this tool pattern." },
    ],
  };
  change("Description", "Check rules");
  await ready();
  fireEvent.click(screen.getByRole("button", { name: "Show problem" }));
  expect(button("Permissions").getAttribute("aria-expanded")).toBe("true");
  expect(editor().getByText(/Check this tool pattern/)).toBeDefined();
  expect(
    screen.getByRole<HTMLButtonElement>("button", { name: "Ask" }).disabled,
  ).toBe(true);
});
it.each(["Blank", "Copy of", "From exported JSON"])(
  "starts a new draft using %s",
  async (mode) => {
    await openEditor();
    fireEvent.click(screen.getByRole("button", { name: "New" }));
    fireEvent.click(dialog().getByRole("radio", { name: mode }));
    fireEvent.change(dialog().getByLabelText("Name"), {
      target: { value: "Mine" },
    });
    const preset = catalog.presets[3];
    if (mode === "Copy of")
      fireEvent.change(dialog().getByLabelText("Harness to copy"), {
        target: { value: preset.id },
      });
    if (mode === "From exported JSON")
      fireEvent.change(dialog().getByLabelText("Exported JSON"), {
        target: { value: JSON.stringify(preset) },
      });
    fireEvent.click(dialog().getByRole("button", { name: "Create" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(state().origin).toBeNull();
    expect(state().definition?.name).toBe("Mine");
    if (mode === "Blank") expect(state().definition?.tools.enabled).toEqual([]);
    else expect(state().definition).toEqual({ ...preset, name: "Mine" });
  },
);
it("refuses malformed JSON, schema failures and server-rejected imports", async () => {
  await openEditor();
  fireEvent.click(screen.getByRole("button", { name: "New" }));
  fireEvent.click(dialog().getByRole("radio", { name: "From exported JSON" }));
  for (const [json, message] of [
    ["{", "Enter valid exported JSON."],
    [
      JSON.stringify({ ...catalog.presets[0], name: "" }),
      "name Enter a value.",
    ],
    [JSON.stringify(catalog.presets[0]), "tools.enabled Duplicates."],
  ]) {
    validation = {
      valid: false,
      problems: [{ path: "tools.enabled", message: "Duplicates." }],
    };
    fireEvent.change(dialog().getByLabelText("Exported JSON"), {
      target: { value: json },
    });
    fireEvent.click(dialog().getByRole("button", { name: "Create" }));
    expect(await dialog().findByText(message)).toBeDefined();
    expect(state().origin?.kind).toBe("showcase");
  }
});
it("protects a draft on switch or tab close and confirms save and delete", async () => {
  await openEditor();
  change("Name", "Local changes");
  const closing = new Event("beforeunload", { cancelable: true });
  window.dispatchEvent(closing);
  expect(closing.defaultPrevented).toBe(true);
  act(() => selectHarness(catalog.presets[1].id));
  expect(
    screen.getByRole("dialog", {
      name: "Discard your changes to Local changes?",
    }),
  ).toBeDefined();
  fireEvent.click(dialog().getByRole("button", { name: "Keep editing" }));
  expect(state().definition?.name).toBe("Local changes");
  act(() => selectHarness(catalog.presets[1].id));
  fireEvent.click(dialog().getByRole("button", { name: "Discard" }));
  expect(state().definition?.id).toBe(catalog.presets[1].id);
  click("Save as new");
  fireEvent.change(dialog().getByLabelText("Name"), {
    target: { value: "My harness" },
  });
  fireEvent.click(dialog().getByRole("button", { name: "Save" }));
  expect(state().saved[0].definition.name).toBe("My harness");
  change("Description", "Second version");
  await ready();
  click("Save");
  expect(state().saved).toHaveLength(1);
  expect(state().saved[0].definition.description).toBe("Second version");
  click("Delete");
  fireEvent.click(dialog().getByRole("button", { name: "Cancel" }));
  expect(state().saved).toHaveLength(1);
  click("Delete");
  fireEvent.click(dialog().getByRole("button", { name: "Delete" }));
  expect(state().saved).toEqual([]);
  expect(state().definition).toEqual(catalog.presets[0]);
});

it("reads an exported JSON file through Choose file", async () => {
  await openEditor();
  fireEvent.click(screen.getByRole("button", { name: "New" }));
  fireEvent.click(dialog().getByRole("radio", { name: "From exported JSON" }));
  const definition = catalog.presets[4];
  const file = new File([JSON.stringify(definition)], "voice.json", {
    type: "application/json",
  });
  await userEvent.setup().upload(dialog().getByLabelText("JSON file"), file);
  await waitFor(() =>
    expect(
      dialog().getByLabelText<HTMLTextAreaElement>("Exported JSON").value,
    ).toBe(JSON.stringify(definition)),
  );
  fireEvent.click(dialog().getByRole("button", { name: "Create" }));
  await waitFor(() => expect(state().definition).toEqual(definition));
  expect(state().origin).toBeNull();
});

it("keeps an overlong paste visible with a field error and preserves the accepted name", async () => {
  await openEditor();
  const input = editor().getByLabelText<HTMLInputElement>("Name");
  input.select();
  const pasted = "x".repeat(input.maxLength + 1);
  fireEvent.paste(input, { clipboardData: { getData: () => pasted } });
  expect(input.value).toBe(pasted);
  expect(editor().getByText("Use at most 80 characters.")).toBeDefined();
  expect(state().definition?.name).toBe(catalog.presets[0].name);
});

it("can remove selections from an imported harness that are absent from the current catalog", async () => {
  await openEditor();
  const definition = {
    ...catalog.presets[0],
    tools: { ...catalog.presets[0].tools, enabled: ["external-tool"] },
  };
  fireEvent.click(screen.getByRole("button", { name: "New" }));
  fireEvent.click(dialog().getByRole("radio", { name: "From exported JSON" }));
  fireEvent.change(dialog().getByLabelText("Exported JSON"), {
    target: { value: JSON.stringify(definition) },
  });
  fireEvent.click(dialog().getByRole("button", { name: "Create" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  click("Tools");
  fireEvent.click(editor().getByRole("checkbox", { name: "external-tool" }));
  expect(state().definition?.tools.enabled).toEqual([]);
});

it("lists a sub-agent's tool that this catalog lacks so it can be removed", async () => {
  await openEditor();
  const lead = catalog.presets.find(
    (preset) => preset.id === "lead-with-sub-agents",
  );
  if (!lead) throw Error("Missing the sub-agent preset");
  const [explorer, ...others] = lead.sub_agents.offered;
  const definition = {
    ...lead,
    sub_agents: {
      ...lead.sub_agents,
      offered: [{ ...explorer, tools: ["external-tool"] }, ...others],
    },
  };
  fireEvent.click(screen.getByRole("button", { name: "New" }));
  fireEvent.click(dialog().getByRole("radio", { name: "From exported JSON" }));
  fireEvent.change(dialog().getByLabelText("Exported JSON"), {
    target: { value: JSON.stringify(definition) },
  });
  fireEvent.click(dialog().getByRole("button", { name: "Create" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  click("Sub-agents");
  const group = within(editor().getByRole("group", { name: "explorer" }));
  fireEvent.click(group.getByText("Tools (1)"));
  expect(group.getByText("Not in this catalog")).toBeDefined();
  fireEvent.click(group.getByRole("checkbox", { name: "external-tool" }));
  expect(state().definition?.sub_agents.offered[0]?.tools).toEqual([]);
  expect(group.queryByRole("checkbox", { name: "external-tool" })).toBeNull();
});

it("edits the new policies and instruction list within schema limits", async () => {
  await openEditor();
  const toggle = (label: string) =>
    fireEvent.click(editor().getByRole("switch", { name: label }));
  click("Instructions");
  click("Add file");
  change("File name 1", "bad name");
  expect(
    editor().getByText(/does not match the required pattern/),
  ).toBeDefined();
  expect(state().definition?.context.instruction_files).toEqual(["AGENTS.md"]);
  change("File name 1", "rules.md");
  click("Add file");
  fireEvent.click(editor().getAllByRole("button", { name: "Move up" })[1]);
  expect(state().definition?.context.instruction_files).toEqual([
    "AGENTS.md",
    "rules.md",
  ]);
  fireEvent.click(editor().getAllByRole("button", { name: "Remove" })[1]);
  for (let index = 1; index < 5; index++) click("Add file");
  expect(button("Add file").hasAttribute("disabled")).toBe(true);
  click("Tools");
  expect(editor().getAllByText("read-only").length).toBeGreaterThan(0);
  toggle("Reuse results of read-only tools");
  toggle("Plan");
  click("Plan");
  change("Most steps", "5");
  click("Finish checks");
  toggle("Require the plan to be finished");
  fireEvent.click(editor().getByRole("checkbox", { name: "calculator" }));
  change("Maximum send-backs", "1");
  click("Truncation");
  change("Keep", "head_and_tail");
  toggle("Answer cache");
  click("Answer cache");
  change("Match", "semantic");
  fireEvent.change(editor().getByRole("slider", { name: /Similarity floor/ }), {
    target: { value: "0.97" },
  });
  expect(editor().getByText("97%")).toBeDefined();
  toggle("Numbers and negations must agree");
  change("Keep answers for (seconds)", "60");
  toggle("Store answers that used a tool");
  click("Limits");
  toggle("Mark the prompt for the provider's cache");
  expect(state().definition).toMatchObject({
    context: { truncation: { keep: "head_and_tail" } },
    tools: { reuse_results: true },
    model: { cache_prompt: true },
    plan: { enabled: true, max_steps: 5 },
    finish: {
      require_plan_done: true,
      require_tools: ["calculator"],
      max_send_backs: 1,
    },
    cache: {
      enabled: true,
      match: "semantic",
      min_similarity: 0.97,
      ttl_seconds: 60,
      guard_details: false,
      store_tool_answers: true,
    },
  });
  expect(localProblems(state().definition)).toEqual([]);
  click("Tools");
  fireEvent.click(editor().getByRole("checkbox", { name: "calculator" }));
  expect(state().definition?.finish.require_tools).toEqual([]);
  fireEvent.click(
    screen.getByRole("button", { name: /^Check answer finish checks/ }),
  );
  expect(button("Finish checks").getAttribute("aria-expanded")).toBe("true");
  fireEvent.click(screen.getByRole("button", { name: /^Cache by meaning/ }));
  expect(button("Answer cache").getAttribute("aria-expanded")).toBe("true");
});
it.each([
  ["Read only", "ask", "deny"],
  ["Ask before changes", "ask", "ask"],
  ["Allow changes", "ask", "allow"],
  ["Allow everything", "allow", "allow"],
])(
  "confirms %s and replaces the policy using enabled tools' read-only flags",
  async (shortcut, fallback, changes) => {
    await openEditor();
    click("Permissions");
    const original = state().definition;
    click(shortcut);
    expect(
      dialog().getByRole("heading", { name: "Replace your 2 rules?" }),
    ).toBeDefined();
    fireEvent.click(dialog().getByRole("button", { name: "Cancel" }));
    expect(state().definition).toBe(original);
    click(shortcut);
    fireEvent.click(dialog().getByRole("button", { name: "Replace" }));
    expect(state().definition?.permissions).toEqual({
      default: fallback,
      rules: original?.tools.enabled.map((name) => ({
        tool: name,
        field: null,
        pattern: null,
        decision: catalog.tools.find((tool) => tool.name === name)?.read_only
          ? "allow"
          : changes,
      })),
    });
    expect(localProblems(state().definition)).toEqual([]);
  },
);

it("edits isolated agents, their catalog tools, order and run limits", async () => {
  await openEditor();
  click("Sub-agents");
  click("Add sub-agent");
  click("Add sub-agent");
  const agent = (name: string) => within(editor().getByRole("group", { name }));
  const helper = agent("helper");
  fireEvent.change(helper.getByLabelText("When to use it"), {
    target: { value: "Use for test runs." },
  });
  fireEvent.change(helper.getByLabelText("Instructions"), {
    target: { value: "Report failing tests." },
  });
  fireEvent.change(helper.getByLabelText("Turn limit"), {
    target: { value: "4" },
  });
  fireEvent.click(helper.getByText("Tools (0)"));
  fireEvent.click(helper.getByLabelText("run_tests"));
  expect(helper.getAllByText("read-only").length).toBeGreaterThan(0);
  expect(state().definition?.sub_agents.offered[0]).toMatchObject({
    name: "helper",
    description: "Use for test runs.",
    system_prompt: "Report failing tests.",
    max_turns: 4,
    tools: ["run_tests"],
  });
  const second = agent("helper-2");
  fireEvent.change(second.getByLabelText("Name"), {
    target: { value: "helper" },
  });
  expect(second.getByText("Choose a unique sub-agent name.")).toBeDefined();
  fireEvent.change(second.getByLabelText("Name"), {
    target: { value: "checker" },
  });
  fireEvent.click(agent("checker").getByRole("button", { name: "Move up" }));
  expect(state().definition?.sub_agents.offered[1]?.tools).toEqual([
    "run_tests",
  ]);
  fireEvent.click(agent("helper").getByRole("button", { name: "Remove" }));
  expect(
    state().definition?.sub_agents.offered.map((item) => item.name),
  ).toEqual(["checker"]);
  change("Runs per question", "2");
  expect(state().definition?.sub_agents.max_runs).toBe(2);
  for (let index = 1; index < 5; index++) click("Add sub-agent");
  expect((button("Add sub-agent") as HTMLButtonElement).disabled).toBe(true);
  expect(
    editor().getByText("A harness can offer up to five sub-agents."),
  ).toBeDefined();
});
