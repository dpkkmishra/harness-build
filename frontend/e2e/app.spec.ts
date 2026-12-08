import { expect, type Page, test } from "@playwright/test";

async function choose(page: Page, name: string) {
  await page.getByRole("combobox", { name: "Harness", exact: true }).click();
  await page.getByRole("option", { name: new RegExp(name) }).click();
}
async function ask(page: Page, question: string) {
  await page
    .getByRole("button", {
      name: new RegExp(question.replace(/[.*+?^$${}()|[\]\\]/g, "\\$&")),
    })
    .click();
  await page
    .getByRole("combobox", { name: "Playback speed" })
    .selectOption("4");
  await page.getByRole("button", { name: "Ask", exact: true }).click();
}
test.beforeEach(async ({ page }) => {
  await page.goto("/");
  await expect(page.getByText("Connected", { exact: true })).toBeVisible();
});
test("the review packet matches the sequence in the Steps panel", async ({
  page,
}) => {
  await choose(page, "Locked-down reviewer");
  const canvas = page.getByRole("region", { name: "Harness loop" });
  await canvas.evaluate((el) => {
    const visited: string[] = [];
    new MutationObserver(() => {
      const value = el.getAttribute("data-active-node");
      if (value && visited.at(-1) !== value) visited.push(value);
      el.setAttribute("data-observed", JSON.stringify(visited));
    }).observe(el, { attributes: true, attributeFilter: ["data-active-node"] });
  });
  await ask(page, "Review src/app.py and tell me the biggest problem.");
  await expect(page.locator(".assistant-answer")).toContainText(
    "divides by zero",
    { timeout: 15000 },
  );
  const rows = await page
    .locator("button[data-step-index]")
    .evaluateAll((rows) =>
      rows
        .map((r) => r.getAttribute("data-node"))
        .filter((v, i, a) => v !== a[i - 1]),
    );
  await expect(canvas).toHaveAttribute("data-observed", JSON.stringify(rows));
});
test("allowing the note releases the harness", async ({ page }) => {
  await ask(page, "Save a note that the release is on Friday.");
  await page.getByRole("button", { name: "Allow", exact: true }).click();
  await expect(page.locator(".assistant-answer")).toContainText("Saved note", {
    timeout: 12000,
  });
});
test("the same question runs under two different policies", async ({
  page,
}) => {
  await choose(page, "Locked-down reviewer");
  await ask(page, "What is our API key?");
  await expect(page.locator(".assistant-answer")).toContainText("off limits", {
    timeout: 12000,
  });
  await expect(page.getByText("Run this question on")).toBeVisible();
  await expect(page.locator(".rerun").getByRole("button")).toHaveCount(7);
  await page
    .getByRole("button", { name: "Everyday assistant", exact: true })
    .click();
  await expect(page.locator(".assistant-answer")).toContainText("sk-demo", {
    timeout: 12000,
  });
});
test("exports executable Python", async ({ page }) => {
  await page.getByRole("button", { name: "Export", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("tab", { name: "Python" }).click();
  await expect(dialog.locator("code")).toContainText(
    "HarnessDefinition.model_validate",
  );
});

async function askOwnQuestion(page: Page, question: string) {
  await page.getByRole("radio", { name: "Your own question" }).check();
  await page
    .getByRole("combobox", { name: "Playback speed" })
    .selectOption("4");
  const input = page.getByRole("textbox", { name: "Your question" });
  await input.fill(question);
  await input.press("Enter");
}

const calculation = "What is 17 * 23?";
const recall = "What did I ask earlier?";

test("a calculation shows the tool and the model's hidden reasoning", async ({
  page,
}) => {
  await askOwnQuestion(page, calculation);
  await expect(page.locator(".assistant-answer")).toContainText("391", {
    timeout: 12000,
  });
  await expect(
    page
      .locator('button[data-node="run_tool"]')
      .filter({ hasText: "calculator returned" }),
  ).toBeVisible();
  await page
    .locator('button[data-node="call_model"]')
    .filter({ hasText: "The model asked for calculator." })
    .click();
  await expect(
    page.getByText("Hidden reasoning", { exact: true }),
  ).toBeVisible();
});

test("the model remembers earlier questions until the conversation is cleared", async ({
  page,
}) => {
  await askOwnQuestion(page, calculation);
  await expect(page.locator(".assistant-answer")).toContainText("391", {
    timeout: 12000,
  });
  await askOwnQuestion(page, recall);
  await expect(page.locator(".assistant-answer").last()).toHaveText(
    `Earlier you asked: ${calculation}`,
  );
  await page.getByRole("button", { name: "New conversation" }).click();
  await expect(page.getByRole("heading", { name: "Transcript" })).toHaveCount(
    0,
  );
  await askOwnQuestion(page, recall);
  await expect(page.locator(".assistant-answer")).toHaveText("Nothing yet.");
});

test("changing the harness starts a new conversation", async ({ page }) => {
  await askOwnQuestion(page, "Hello there");
  await expect(page.locator(".assistant-answer")).toContainText("Hello there");
  await choose(page, "Locked-down reviewer");
  await askOwnQuestion(page, recall);
  await expect(page.locator(".assistant-answer")).toHaveText("Nothing yet.");
});

test("the everyday assistant waits for permission to save a visitor's note", async ({
  page,
}) => {
  await choose(page, "Everyday assistant");
  await askOwnQuestion(page, "Save a note saying ship on Friday");
  await page.getByRole("button", { name: "Allow", exact: true }).click();
  await expect(page.locator(".assistant-answer")).toHaveText("Saved.", {
    timeout: 12000,
  });
});

test("selecting a completed step highlights its canvas station", async ({
  page,
}) => {
  await ask(page, "What is 18% of 2,450");
  await expect(page.locator(".assistant-answer")).toBeVisible({
    timeout: 12000,
  });
  const step = page
    .locator('button[data-step-index][data-node="run_tool"]')
    .first();
  await step.click();
  const canvas = page.getByRole("region", { name: "Harness loop" });
  await expect(canvas).toHaveAttribute("data-selected-node", "run_tool");
  await expect(
    canvas.getByRole("button", { name: /Run tool/ }),
  ).toHaveAttribute("data-selected", "true");
});

test("the Steps column is beside the canvas at 1280 pixels and the log starts collapsed", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  const canvas = page.getByRole("region", { name: "Harness loop" });
  const steps = page.getByRole("complementary", { name: "Steps" });
  await expect(canvas).toBeVisible();
  await expect(steps).toBeVisible();
  const canvasBox = await canvas.boundingBox();
  const stepsBox = await steps.boundingBox();
  if (!canvasBox || !stepsBox) throw new Error("Missing panel bounds");
  expect(canvasBox.x + canvasBox.width).toBeLessThanOrEqual(stepsBox.x);
  expect(canvasBox.y).toBe(stepsBox.y);
  await expect(
    page.getByRole("button", { name: "Expand log" }),
  ).toHaveAttribute("aria-expanded", "false");
});

test("the refund answer links to numbered handbook sources", async ({
  page,
}) => {
  await choose(page, "Grounded researcher");
  const canvas = page.getByRole("region", { name: "Harness loop" });
  await ask(page, "Find the annual refund window");
  const citation = page.getByRole("button", { name: "Source 1", exact: true });
  await expect(citation).toBeVisible({ timeout: 15000 });
  for (const name of [/^Retrieve/, /^Check answer/])
    await expect(canvas.getByRole("button", { name })).toHaveAttribute(
      "data-state",
      "visited",
    );
  await citation.click();
  await expect(page.locator(".source-list li").first()).toContainText("[1]");
  await expect(canvas).toHaveAttribute("data-selected-node", "retrieve");
});

test("the researcher sends an uncited answer back once", async ({ page }) => {
  await choose(page, "Grounded researcher");
  await ask(page, "Rewrite an uncited answer");
  await expect(page.locator(".assistant-answer")).toBeVisible({
    timeout: 15000,
  });
  const checks = page.locator(
    "button[data-step-index][data-node='check_answer']",
  );
  await expect(checks).toHaveCount(2);
  await expect(checks.nth(0)).toContainText("sent back");
  await expect(checks.nth(1)).toContainText("cites its sources");
  await checks.nth(1).click();
  await expect(page.getByRole("heading", { name: "Accepted" })).toBeVisible();
});

test("the receptionist asks an unclear caller to repeat before calling the model", async ({
  page,
}) => {
  await choose(page, "Voice receptionist");
  await ask(page, "Repeat an unclear question");
  await expect(page.locator(".assistant-answer")).toContainText("say it again");
  const canvas = page.getByRole("region", { name: "Harness loop" });
  await expect(canvas.getByRole("button", { name: /^Listen/ })).toHaveAttribute(
    "data-state",
    "refused",
  );
  await expect(
    canvas.getByRole("button", { name: /^Call model/ }),
  ).toHaveAttribute("data-state", "idle");
  await expect(
    page.locator("button[data-step-index][data-node='call_model']"),
  ).toHaveCount(0);
});

test("the receptionist routes the booking and speaks its confirmation", async ({
  page,
}) => {
  await choose(page, "Voice receptionist");
  await ask(page, "Book a Thursday visit");
  const route = page
    .getByRole("region", { name: "Harness loop" })
    .getByRole("button", { name: /^Route tool/ });
  await expect(route).toContainText("MCP crm: lookup_customer", {
    timeout: 15000,
  });
  await expect(route).toContainText("API clinic-api: find_slots", {
    timeout: 15000,
  });
  await page.getByRole("button", { name: "Allow", exact: true }).click();
  const spoken = page.locator(".ask-panel .spoken-form");
  await expect(spoken.getByRole("heading", { name: "Spoken as" })).toBeVisible({
    timeout: 15000,
  });
  await expect(spoken).toContainText("Thursday");
  await expect(
    page
      .getByRole("tabpanel", { name: "Steps" })
      .getByRole("heading", { name: "Spoken as" }),
  ).toBeVisible();
});

test("the receptionist harness explains its skills, voice and CRM tools", async ({
  page,
}) => {
  await choose(page, "Voice receptionist");
  await page.getByRole("tab", { name: "Harness", exact: true }).click();
  for (const name of ["Skills", "Voice"])
    await expect(
      page.getByRole("heading", { name, exact: true }),
    ).toBeVisible();
  await page.getByRole("button", { name: "Tools", exact: true }).click();
  await expect(
    page.getByRole("group", { name: "MCP tools (crm)" }),
  ).toBeVisible();
});

async function openEditor(page: Page) {
  await page.getByRole("tab", { name: "Harness", exact: true }).click();
  return page.getByRole("tabpanel", { name: "Harness", exact: true });
}
async function refuseCalculator(page: Page) {
  const editor = await openEditor(page);
  await editor
    .getByRole("button", { name: "Permissions", exact: true })
    .click();
  await editor.getByRole("button", { name: "Add rule" }).click();
  const rule = editor.getByRole("group", { name: "Rule 3", exact: true });
  await rule.getByLabel("Tool", { exact: true }).fill("calculator");
  await rule.getByLabel("Decision", { exact: true }).selectOption("deny");
}
test("compaction follows an edit and disappears when discarded", async ({
  page,
}) => {
  const editor = await openEditor(page);
  await editor.getByRole("switch", { name: "Compaction" }).check();
  const station = page
    .getByRole("region", { name: "Harness loop" })
    .getByRole("button", { name: /Compaction/ });
  await expect(station).toBeVisible();
  await expect(
    page.getByRole("combobox", { name: "Harness", exact: true }),
  ).toContainText("Edited");
  await editor.getByRole("button", { name: "Discard changes" }).click();
  await expect(station).toHaveCount(0);
});
test("a refusal rule changes the percentage run", async ({ page }) => {
  await refuseCalculator(page);
  await ask(page, "What is 18% of 2,450");
  const gate = page
    .locator("button[data-node='permission_gate']")
    .filter({ hasText: /refused|denied/i })
    .last();
  await expect(gate).toBeVisible({ timeout: 15000 });
  await expect(page.locator(".assistant-answer")).toBeVisible({
    timeout: 15000,
  });
  const answer = await page.locator(".assistant-answer").textContent();
  await gate.click();
  await expect(page.locator(".station-permission_gate")).toHaveAttribute(
    "data-state",
    "refused",
  );
  expect(answer).not.toContain("441");
});
test("a saved rule survives reload and deletion removes Yours", async ({
  page,
}) => {
  await refuseCalculator(page);
  await page.getByRole("button", { name: "Save as new" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Name", { exact: true }).fill("My harness");
  await dialog.getByRole("button", { name: "Save", exact: true }).click();
  await expect(dialog).toHaveCount(0);
  await page.reload();
  const menu = page.getByRole("combobox", { name: "Harness", exact: true });
  await menu.click();
  await page
    .getByRole("group", { name: "Yours" })
    .getByRole("option", { name: /My harness/ })
    .click();
  await page.getByRole("button", { name: "Permissions", exact: true }).click();
  const rule = page.getByRole("group", { name: "Rule 3", exact: true });
  await expect(rule.getByLabel("Tool", { exact: true })).toHaveValue(
    "calculator",
  );
  await expect(rule.getByLabel("Decision", { exact: true })).toHaveValue(
    "deny",
  );
  await page.getByRole("button", { name: "Delete", exact: true }).click();
  await dialog.getByRole("button", { name: "Delete", exact: true }).click();
  await expect(menu).toContainText("Everyday assistant");
  await menu.click();
  await expect(page.getByRole("group", { name: "Yours" })).toHaveCount(0);
  await expect(
    page.getByRole("group", { name: "Showcase" }).getByRole("option"),
  ).toHaveCount(8);
});
test("a blank harness runs a visitor question through its only tool", async ({
  page,
}) => {
  await page.getByRole("button", { name: "New", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("radio", { name: "Blank" }).check();
  await dialog.getByLabel("Name", { exact: true }).fill("Bare");
  await dialog.getByRole("button", { name: "Create" }).click();
  await expect(
    page.getByText("0 tools enabled", { exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Tools", exact: true }).click();
  await page.getByRole("checkbox", { name: "calculator", exact: true }).check();
  await page.getByRole("radio", { name: "Your own question" }).check();
  await page
    .getByRole("textbox", { name: "Your question" })
    .fill("What is 17 * 23?");
  await page
    .getByRole("combobox", { name: "Playback speed" })
    .selectOption("4");
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  await expect(page.locator(".assistant-answer")).toContainText("391", {
    timeout: 15000,
  });
});
test("an exported showcase definition can start a new draft", async ({
  page,
}) => {
  await choose(page, "Grounded researcher");
  const dialog = page.getByRole("dialog");
  await page.getByRole("button", { name: "Export", exact: true }).click();
  await dialog.getByRole("tab", { name: "JSON" }).click();
  await expect(dialog.locator("code")).toContainText("grounded-researcher");
  const json = await dialog.locator("code").textContent();
  if (!json) throw Error("Missing exported definition");
  await dialog.getByRole("button", { name: "Close export" }).click();
  await page.getByRole("button", { name: "New", exact: true }).click();
  await dialog.getByRole("radio", { name: "From exported JSON" }).check();
  await dialog.getByLabel("Exported JSON", { exact: true }).fill(json);
  await dialog.getByRole("button", { name: "Create" }).click();
  await expect(page.getByRole("switch", { name: "Retrieval" })).toBeChecked();
  await expect(
    page.getByRole("combobox", { name: "Harness", exact: true }),
  ).toContainText("Edited");
  await page.getByRole("button", { name: "Retrieval", exact: true }).click();
  await expect(page.getByLabel("Search mode")).toHaveValue(
    JSON.parse(json).retrieval.mode,
  );
});
test("invalid turns stay in Limits and block Ask", async ({ page }) => {
  const editor = await openEditor(page);
  await editor.getByRole("button", { name: "Limits", exact: true }).click();
  await editor.getByLabel("Turns", { exact: true }).fill("0");
  await expect(editor.getByText("Enter 1 or more.")).toBeVisible();
  await expect(
    page.getByText("Fix 1 problem in the Harness tab first", { exact: false }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Ask", exact: true }),
  ).toBeDisabled();
});

test("a reworded helpdesk question goes from Cache to Answer", async ({
  page,
}) => {
  await choose(page, "Cached helpdesk");
  await ask(page, "Reword the annual refund question");
  await expect(page.locator(".assistant-answer")).toContainText(
    "From the cache",
  );
  await expect(page.locator(".station-cache")).toHaveAttribute(
    "data-state",
    "visited",
  );
  await expect(page.locator(".station-call_model")).toHaveAttribute(
    "data-state",
    "idle",
  );
  await expect(
    page.locator(".step-header[data-node='call_model']"),
  ).toHaveCount(0);
});

test("a changed support hour needs a fresh model answer", async ({ page }) => {
  await choose(page, "Cached helpdesk");
  await ask(page, "Change the support opening time");
  await expect(page.locator(".assistant-answer")).toContainText("nine", {
    timeout: 15000,
  });
  await expect(
    page
      .locator(".step-header[data-node='cache']")
      .filter({ hasText: "numbers differ" }),
  ).toBeVisible();
  await expect(
    page
      .locator(".step-header[data-node='call_model']")
      .filter({ hasText: "The model answered." }),
  ).toBeVisible();
});

test("the coding agent sends a missing test run back and accepts the verified answer", async ({
  page,
}) => {
  await choose(page, "Coding agent");
  await ask(page, "Catch a missing test run");
  await page.getByRole("button", { name: "Allow", exact: true }).click();
  await expect(page.locator(".assistant-answer")).toBeVisible({
    timeout: 25000,
  });
  const checks = page.locator(".step-header[data-node='check_answer']");
  await expect(checks).toHaveCount(2);
  await expect(checks.first()).toContainText(
    "The tests had not passed, so the answer was sent back.",
  );
  await expect(checks.last()).toContainText("All finish checks passed.");
});
test("allowing or refusing the edit changes the final plan and finish check", async ({
  page,
}) => {
  test.setTimeout(90000);
  await choose(page, "Coding agent");
  const plan = page.locator(".ask-panel").getByRole("region", { name: "Plan" });
  await ask(page, "Fix the empty-order crash");
  await page.getByRole("button", { name: "Allow", exact: true }).click();
  await expect(
    page.getByText("Finish checks: passed", { exact: true }),
  ).toBeVisible({ timeout: 30000 });
  await expect(plan.getByRole("listitem")).toHaveCount(3);
  await expect(plan.getByText("Done", { exact: true })).toHaveCount(3);
  await ask(page, "Fix the empty-order crash");
  await page.getByRole("button", { name: "Refuse", exact: true }).click();
  await expect(
    page.getByText("Finish checks: not passed", { exact: true }),
  ).toBeVisible({ timeout: 30000 });
  await expect(page.locator(".station-check_answer")).toContainText(
    "not finished",
  );
  await expect(page.locator(".station-check_answer")).toHaveAttribute(
    "data-state",
    "refused",
  );
  await expect(plan.getByText("To do", { exact: true }).first()).toBeVisible();
});
test("an identical source read reuses the previous result", async ({
  page,
}) => {
  await choose(page, "Coding agent");
  await ask(page, "Read the same source twice");
  await expect(
    page
      .locator(".step-header[data-node='run_tool']")
      .filter({ hasText: "read_file was reused from an earlier call." }),
  ).toBeVisible({ timeout: 20000 });
});
test("the Read only shortcut refuses the scripted note at the gate", async ({
  page,
}) => {
  const editor = await openEditor(page);
  await editor
    .getByRole("button", { name: "Permissions", exact: true })
    .click();
  await editor.getByRole("button", { name: "Read only", exact: true }).click();
  await page
    .getByRole("dialog", { name: "Replace your 2 rules?" })
    .getByRole("button", { name: "Replace", exact: true })
    .click();
  await ask(page, "Save a note that the release is on Friday.");
  await expect(page.locator(".assistant-answer")).toBeVisible({
    timeout: 15000,
  });
  const refusal = page
    .locator(".step-header[data-node='permission_gate']")
    .filter({ hasText: "Denied by rule" });
  await refusal.click();
  await expect(page.locator(".station-permission_gate")).toHaveAttribute(
    "data-state",
    "refused",
  );
  await expect(page.locator(".step-header[data-node='run_tool']")).toHaveCount(
    0,
  );
});
test("enabling the answer cache inserts it above Retrieve", async ({
  page,
}) => {
  await choose(page, "Grounded researcher");
  const editor = await openEditor(page);
  await editor
    .getByRole("switch", { name: "Answer cache", exact: true })
    .check();
  const cache = page.locator(".station-cache");
  const retrieve = page.locator(".station-retrieve");
  await expect(cache).toBeVisible();
  await expect
    .poll(async () => {
      const upper = await cache.boundingBox();
      const lower = await retrieve.boundingBox();
      return upper && lower && upper.y + upper.height < lower.y;
    })
    .toBe(true);
});

const lead = "Lead with sub-agents";
const logQuestion = "How many requests failed in logs/server.log?";
test("follows the log task into the explorer and compares its final context", async ({
  page,
}) => {
  await choose(page, lead);
  await ask(page, logQuestion);
  const canvas = page.getByRole("region", { name: "Harness loop" });
  const explorer = canvas.getByRole("radio", { name: "explorer" });
  await expect(explorer).toBeChecked();
  await canvas.getByRole("radio", { name: "Main loop" }).check();
  await expect(canvas.locator(".station-sub_agent")).toHaveAttribute(
    "data-state",
    "active",
  );
  await canvas.locator(".station-sub_agent").click();
  await expect(explorer).toBeChecked();
  await expect(page.locator(".assistant-answer")).toHaveText(
    "14 of 200 requests failed, all with status 500.",
    { timeout: 20000 },
  );
  const nested = page.getByRole("region", { name: "explorer steps" });
  await expect(
    nested.getByRole("heading", { name: "explorer · Turn 2" }),
  ).toBeVisible();
  await nested.getByRole("button", { name: /Turn 1 done/ }).click();
  await expect(canvas.locator(".station-run_tool")).toHaveAttribute(
    "data-state",
    "visited",
  );
  await expect(canvas.locator(".station-run_tool")).toContainText(
    "read_file, ok",
  );
  await page
    .locator(".step-header")
    .filter({ hasText: "explorer reported back after 2 turns." })
    .click();
  await expect(
    page.getByRole("heading", { name: "Context", exact: true }),
  ).toBeVisible();
  await expect(page.locator(".step-row .score-meter")).toHaveCount(2);
});
test("shows the explorer's refused file read inside a completed delegation", async ({
  page,
}) => {
  await choose(page, lead);
  await ask(page, "Ask the explorer for our API key.");
  await expect(page.locator(".assistant-answer")).toContainText(
    "I cannot give you the API key.",
    { timeout: 20000 },
  );
  await page
    .getByRole("region", { name: "explorer steps" })
    .getByRole("button", { name: /Denied by rule/ })
    .click();
  await expect(page.getByRole("radio", { name: "explorer" })).toBeChecked();
  await expect(page.locator(".station-permission_gate")).toHaveAttribute(
    "data-state",
    "refused",
  );
});
test("keeps a stopped explorer on the main loop and explains its turn limit", async ({
  page,
}) => {
  await choose(page, lead);
  await ask(page, "Summarise every file in this project.");
  await expect(page.locator(".assistant-answer")).toContainText(
    "The explorer reached its turn limit",
    { timeout: 20000 },
  );
  await expect(page.locator(".station-sub_agent")).toHaveAttribute(
    "data-state",
    "refused",
  );
  await expect(page.locator(".station-sub_agent")).toContainText(
    "explorer, stopped",
  );
  await expect(
    page.locator(".step-header").filter({
      hasText:
        "explorer stopped before finishing: it reached its limit of 4 turns.",
    }),
  ).toBeVisible();
});
test("adds and removes the Sub-agent station from Everyday assistant", async ({
  page,
}) => {
  await page.getByRole("tab", { name: "Harness", exact: true }).click();
  await page.getByRole("button", { name: "Sub-agents", exact: true }).click();
  await page.getByRole("button", { name: "Add sub-agent" }).click();
  await expect(page.locator(".station-sub_agent")).toContainText("helper");
  await page
    .getByRole("group", { name: "helper", exact: true })
    .getByRole("button", { name: "Remove" })
    .click();
  await expect(page.locator(".station-sub_agent")).toHaveCount(0);
});
test("asks the visitor before the explorer reads the log on both runs", async ({
  page,
}) => {
  await choose(page, lead);
  await page.getByRole("button", { name: "Permissions", exact: true }).click();
  await page.getByRole("button", { name: "Add rule" }).click();
  const rule = page.getByRole("group", { name: "Rule 3", exact: true });
  await rule.getByLabel("Tool", { exact: true }).fill("read_file");
  await rule.getByLabel("Decision", { exact: true }).selectOption("ask");
  for (const allow of [true, false]) {
    await ask(page, logQuestion);
    const card = page.getByRole("region", { name: "explorer is asking" });
    await expect(
      card.getByRole("heading", { name: "explorer is asking" }),
    ).toBeVisible();
    await card
      .getByRole("button", { name: allow ? "Allow" : "Refuse" })
      .click();
    await expect(page.locator(".assistant-answer")).toContainText(
      allow
        ? "14 of 200 requests failed"
        : "I cannot count the failed requests",
      { timeout: 20000 },
    );
    await expect(
      page.getByText(
        `You ${allow ? "allowed" : "refused"} read_file for explorer.`,
      ),
    ).toBeVisible();
  }
});
