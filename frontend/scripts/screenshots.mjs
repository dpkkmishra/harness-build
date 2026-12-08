// Captures the app in its main states for review and for the README.
// Needs the API on port 8421 and the web app on port 3000 (see the README).
import { chromium } from "@playwright/test";

const out = new URL("../../docs/screenshots/", import.meta.url).pathname;
const base = process.env.HARNESS_BUILDER_WEB_URL ?? "http://localhost:3000";

// Phones are captured at twice their size, desktops at their own size, which
// keeps the folder small. Pass `scale` to override it for one page.
async function open(browser, { theme, width = 1440, height = 900, scale }) {
  const context = await browser.newContext({
    viewport: { width, height },
    deviceScaleFactor: scale ?? (width < 600 ? 2 : 1),
    colorScheme: theme,
  });
  const page = await context.newPage();
  await page.goto(base);
  await page.getByText("Connected", { exact: true }).waitFor();
  return page;
}

async function choose(page, name) {
  await page.getByRole("combobox", { name: "Harness", exact: true }).click();
  await page.getByRole("option", { name: new RegExp(name) }).click();
}

async function ask(page, question, speed = "4") {
  await page.getByRole("button", { name: new RegExp(question) }).click();
  await page
    .getByRole("combobox", { name: "Playback speed" })
    .selectOption(speed);
  await page.getByRole("button", { name: "Ask", exact: true }).click();
}

const shot = (page, name) => page.screenshot({ path: `${out}${name}.png` });
const answered = (page) =>
  page.locator(".assistant-answer").waitFor({ timeout: 30000 });

const browser = await chromium.launch();
try {
  // The README opens with a picture from this page, so it is kept sharp.
  let page = await open(browser, { theme: "light", scale: 2 });
  await shot(page, "01-at-rest-light");

  await ask(page, "Save a note that the release is on Friday", "2");
  await page.getByRole("button", { name: "Allow", exact: true }).waitFor();
  await page.waitForTimeout(1500);
  await shot(page, "02-permission-question");
  await page.getByRole("button", { name: "Allow", exact: true }).click();
  await answered(page);
  await page.waitForTimeout(600);
  await shot(page, "03-run-finished");

  await choose(page, "Locked-down reviewer");
  await ask(page, "What is our API key");
  await answered(page);
  await page.waitForTimeout(600);
  await shot(page, "04-locked-down-blocks-the-secret");
  await page
    .locator("button[data-step-index]", { hasText: "blocked" })
    .first()
    .click();
  await page.waitForTimeout(500);
  await shot(page, "05-inspecting-the-blocked-step");
  await page.close();

  page = await open(browser, { theme: "light" });
  await choose(page, "Long-run researcher");
  await ask(page, "How many errors are in logs/server.log");
  await answered(page);
  await page.waitForTimeout(600);
  await shot(page, "06-researcher-compaction-and-truncation");
  await page
    .locator("button[data-step-index]", { hasText: "Built the context" })
    .last()
    .click();
  await page.waitForTimeout(500);
  await shot(page, "07-context-step-in-the-inspector");
  await page.close();

  page = await open(browser, { theme: "light" });
  await choose(page, "Locked-down reviewer");
  await page.getByRole("button", { name: "Export", exact: true }).click();
  await page.getByRole("dialog").locator("code").first().waitFor();
  await page.waitForTimeout(400);
  await shot(page, "08-export-markdown");
  await page.getByRole("dialog").getByRole("tab", { name: "Python" }).click();
  await page.waitForTimeout(600);
  await shot(page, "09-export-python");
  await page.close();

  page = await open(browser, { theme: "dark" });
  await choose(page, "Locked-down reviewer");
  await ask(page, "Review src/app.py");
  await answered(page);
  await page.waitForTimeout(600);
  await shot(page, "10-dark-theme");
  await page.close();

  page = await open(browser, { theme: "light", width: 390, height: 844 });
  await shot(page, "11-phone-at-rest");
  await ask(page, "What is 18% of 2,450", "1");
  await page.waitForTimeout(3200);
  await shot(page, "12-phone-following-a-run");
  await page.close();

  page = await open(browser, { theme: "light", width: 1720, height: 1000 });
  await ask(page, "What is 18% of 2,450");
  await answered(page);
  await page.waitForTimeout(600);
  await shot(page, "13-wide-screen-three-columns");
  await page.close();

  // Your own question. With a plain server this is one picture of the
  // explanation; with live questions on (a real key, or the stand-in for the
  // model service) it is a short conversation.
  page = await open(browser, { theme: "light" });
  await page.getByRole("radio", { name: "Your own question" }).check();
  const question = page.getByRole("textbox", { name: "Your question" });
  if (!(await question.isVisible())) {
    await shot(page, "14-own-question-not-available");
  } else {
    const askOwn = async (target, text) => {
      await target.getByRole("radio", { name: "Your own question" }).check();
      await target
        .getByRole("combobox", { name: "Playback speed" })
        .selectOption("4");
      const input = target.getByRole("textbox", { name: "Your question" });
      await input.fill(text);
      await input.press("Enter");
    };
    await question.fill("What is 17 * 23?");
    await shot(page, "14-own-question-ready");
    await askOwn(page, "What is 17 * 23?");
    await page.locator(".assistant-answer", { hasText: "391" }).waitFor();
    await page.waitForTimeout(600);
    await shot(page, "15-own-question-answered");
    await page
      .locator('button[data-node="call_model"]')
      .filter({ hasText: "The model asked for calculator." })
      .click();
    await page.waitForTimeout(500);
    await shot(page, "16-hidden-reasoning-in-the-inspector");
    await askOwn(page, "What did I ask earlier?");
    await page.locator(".assistant-answer", { hasText: "Earlier" }).waitFor();
    await page.waitForTimeout(600);
    await shot(page, "17-conversation-continues");
    await page.close();

    page = await open(browser, { theme: "dark" });
    await askOwn(page, "Save a note saying ship on Friday");
    await page.getByRole("button", { name: "Allow", exact: true }).waitFor();
    await page.waitForTimeout(800);
    await shot(page, "18-own-question-permission-dark");
    await page.close();

    page = await open(browser, { theme: "light", width: 390, height: 844 });
    await page.getByRole("radio", { name: "Your own question" }).check();
    await page
      .getByRole("textbox", { name: "Your question" })
      .fill("What is 17 * 23?");
    await shot(page, "19-phone-own-question");
  }
  await page.close();
  page = await open(browser, { theme: "light" });
  await choose(page, "Grounded researcher");
  await ask(page, "Find the annual refund window");
  await answered(page);
  await page.getByRole("button", { name: "Source 1", exact: true }).click();
  await page.getByRole("heading", { name: "Handbook sources" }).waitFor();
  await shot(page, "20-refund-handbook-sources");

  await ask(page, "Rewrite an uncited answer");
  await answered(page);
  await page
    .locator("button[data-node='check_answer']")
    .filter({ hasText: "sent back" })
    .click();
  await page.getByRole("heading", { name: "Sent back" }).waitFor();
  await shot(page, "21-uncited-answer-sent-back");
  await page.close();

  page = await open(browser, { theme: "dark" });
  await choose(page, "Voice receptionist");
  await ask(page, "Book a Thursday visit");
  await page.getByRole("button", { name: "Allow", exact: true }).waitFor();
  await page.locator(".station[data-state='waiting']").waitFor();
  await shot(page, "22-booking-permission-dark");
  await page.getByRole("button", { name: "Allow", exact: true }).click();
  await answered(page);
  await page.getByRole("tab", { name: "Harness", exact: true }).click();
  await page
    .getByRole("heading", { name: "Skills", exact: true })
    .scrollIntoViewIfNeeded();
  await shot(page, "23-voice-receptionist-harness");
  await page.close();

  page = await open(browser, { theme: "light" });
  await page.getByRole("button", { name: "New", exact: true }).click();
  let dialog = page.getByRole("dialog");
  await dialog.getByLabel("Name", { exact: true }).fill("Calculator assistant");
  await dialog.getByRole("button", { name: "Create" }).click();
  await page.getByRole("button", { name: "Tools", exact: true }).click();
  await page.getByRole("checkbox", { name: "calculator", exact: true }).check();
  await page.getByRole("button", { name: "Permissions", exact: true }).click();
  await page.getByRole("button", { name: "Add rule" }).click();
  const rule = page.getByRole("group", { name: "Rule 1", exact: true });
  await rule.getByLabel("Tool", { exact: true }).fill("calculator");
  await rule.getByLabel("Decision", { exact: true }).selectOption("ask");
  await rule.scrollIntoViewIfNeeded();
  await shot(page, "26-edit-permissions");
  await page.getByRole("button", { name: "New", exact: true }).click();
  await page.getByRole("dialog", { name: "New harness" }).waitFor();
  await shot(page, "27-new-harness");
  await page.close();

  page = await open(browser, { theme: "dark" });
  await page.getByRole("tab", { name: "Harness", exact: true }).click();
  await page.getByRole("button", { name: "Save as new" }).click();
  dialog = page.getByRole("dialog");
  await dialog.getByLabel("Name", { exact: true }).fill("My harness");
  await dialog.getByRole("button", { name: "Save", exact: true }).click();
  await page.getByRole("combobox", { name: "Harness", exact: true }).click();
  await page
    .getByRole("group", { name: "Yours" })
    .getByRole("option", { name: /My harness/ })
    .waitFor();
  await shot(page, "28-saved-harness-dark");
  await page.close();

  page = await open(browser, { theme: "light" });
  await choose(page, "Cached helpdesk");
  await ask(page, "Reword the annual refund question");
  await answered(page);
  await page
    .locator(".step-header[data-node='cache']")
    .filter({ hasText: "Answered from the cache" })
    .click();
  await page.getByRole("heading", { name: "Matched question" }).waitFor();
  await shot(page, "29-cached-helpdesk-match");
  await page.close();

  page = await open(browser, { theme: "light" });
  await choose(page, "Coding agent");
  await ask(page, "Fix the empty-order crash");
  await page
    .locator(".station-permission_gate[data-state='waiting']")
    .waitFor();
  await page
    .locator(".ask-panel")
    .getByRole("region", { name: "Plan" })
    .scrollIntoViewIfNeeded();
  await shot(page, "30-coding-agent-plan");
  await page.close();

  page = await open(browser, { theme: "dark" });
  await choose(page, "Cached helpdesk");
  await page.locator(".station-cache").click();
  await page
    .getByRole("slider", { name: /Similarity floor/ })
    .scrollIntoViewIfNeeded();
  await shot(page, "31-answer-cache-editor-dark");
  await page.close();

  page = await open(browser, { theme: "light" });
  await choose(page, "Coding agent");
  await ask(page, "Catch a missing test run");
  await page.getByRole("button", { name: "Allow", exact: true }).click();
  await answered(page);
  await page
    .locator(".step-header[data-node='check_answer']")
    .filter({ hasText: "sent back" })
    .click();
  await shot(page, "32-finish-check-sent-back");
  await page.locator(".step-header[data-node='call_model']").last().click();
  await page.getByRole("heading", { name: "Prompt prefix" }).waitFor();
  await page
    .getByRole("heading", { name: "Prompt prefix" })
    .scrollIntoViewIfNeeded();
  await shot(page, "33-prompt-prefix");
  await page.close();

  page = await open(browser, { theme: "light" });
  await choose(page, "Lead with sub-agents");
  await ask(page, "How many requests failed in logs/server.log");
  await answered(page);
  await page
    .getByRole("region", { name: "explorer steps" })
    .getByRole("button", { name: /Turn 1 done/ })
    .click();
  await page
    .getByText(
      "explorer works in its own context. Only its final message returns.",
    )
    .waitFor();
  await shot(page, "34-explorer-loop");
  await page
    .locator(".step-header")
    .filter({ hasText: "explorer reported back after 2 turns." })
    .click();
  await page
    .getByRole("heading", { name: "Context", exact: true })
    .scrollIntoViewIfNeeded();
  await shot(page, "35-explorer-context");
  await page.close();

  page = await open(browser, { theme: "dark" });
  await choose(page, "Lead with sub-agents");
  await page.locator(".station-sub_agent").click();
  await page
    .getByRole("button", { name: "Sub-agents", exact: true })
    .scrollIntoViewIfNeeded();
  await shot(page, "36-sub-agents-editor-dark");
} finally {
  await browser.close();
}
