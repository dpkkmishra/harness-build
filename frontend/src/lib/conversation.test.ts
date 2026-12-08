import { expect, it } from "vitest";
import { finished, question, started } from "@/test/fixtures/live";
import { preset } from "@/test/recordings";
import {
  emptyConversation,
  finishExchange,
  startQuestion,
} from "./conversation";

const definition = preset("percent");
const exchange = finishExchange(question, [started, finished], "finished", 2);
const completed = {
  ...startQuestion(emptyConversation(), definition, "live"),
  currentExchange: exchange,
};

it("keeps the current exchange until the next live question, including across scripted runs", () => {
  expect(completed.conversation).toEqual([]);
  const scripted = startQuestion(completed, preset("review-code"), "scripted");
  expect(scripted).toEqual(completed);
  const { context, ...rest } = definition;
  const reordered = { ...rest, context: { ...context } };
  const next = startQuestion(scripted, reordered, "live");
  expect(next.conversation).toEqual([exchange]);
  expect(next.currentExchange).toBeNull();
  const stopped = finishExchange("Second", [started], "stopped", 0);
  expect(
    startQuestion({ ...next, currentExchange: stopped }, definition, "live")
      .conversation,
  ).toEqual([exchange, stopped]);
});

it("starts fresh after a nested definition change, including with the same harness ID", () => {
  const changed = {
    ...definition,
    loop: { ...definition.loop, max_turns: definition.loop.max_turns + 1 },
  };
  expect(startQuestion(completed, changed, "live")).toEqual({
    ...emptyConversation(),
    conversationDefinition: changed,
  });
});

it.each([
  [5, true],
  [4, false],
  [2, false],
] as const)(
  "uses the before and after history counts for a readable answer (%i)",
  (count, remembered) => {
    expect(
      finishExchange(
        question,
        [{ ...started, history_messages: 4 }, finished],
        "finished",
        count,
      ),
    ).toEqual({
      question,
      answer: finished.answer,
      note: null,
      remembered,
    });
  },
);
it("uses the harness's reason when a run ends without an answer", () => {
  expect(
    finishExchange(
      question,
      [started, { ...finished, status: "token_budget", answer: "" }],
      "finished",
      0,
    ),
  ).toMatchObject({
    answer: null,
    note: "Stopped at the token budget.",
    remembered: false,
  });
  expect(finishExchange(question, [], "stopped", 0).note).toBe(
    "Stopped before the model answered.",
  );
});
