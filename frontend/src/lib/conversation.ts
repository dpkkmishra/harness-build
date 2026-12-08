import type {
  ContextRetrieved,
  HarnessDefinition,
  HarnessEvent,
  Outcome,
} from "@/generated/harness-builder";
import { statusText } from "./describe";

export type Exchange = {
  question: string;
  answer: string | null;
  note: string | null;
  remembered: boolean;
  cached?: boolean;
  confidence?: number;
  spoken?: string;
  retrieval?: ContextRetrieved;
};

export type Conversation = {
  conversation: Exchange[];
  conversationDefinition: HarnessDefinition | null;
  currentExchange: Exchange | null;
};

export function emptyConversation(): Conversation {
  return {
    conversation: [],
    conversationDefinition: null,
    currentExchange: null,
  };
}

// Definitions are JSON objects. Key order does not matter, but tool and rule order does.
export function definitionKey(definition: HarnessDefinition) {
  return JSON.stringify(definition, (_key, value: unknown) => {
    if (value === null || typeof value !== "object" || Array.isArray(value))
      return value;
    return Object.fromEntries(
      Object.entries(value).sort(([left], [right]) =>
        left.localeCompare(right),
      ),
    );
  });
}

export function startQuestion(
  state: Conversation,
  definition: HarnessDefinition,
  source: "live" | "scripted",
): Conversation {
  const { conversation, conversationDefinition, currentExchange } = state;
  if (source === "scripted")
    return { conversation, conversationDefinition, currentExchange };
  const sameDefinition =
    conversationDefinition &&
    (conversationDefinition === definition ||
      definitionKey(conversationDefinition) === definitionKey(definition));
  return {
    conversationDefinition: definition,
    conversation: sameDefinition
      ? currentExchange
        ? [...conversation, currentExchange]
        : conversation
      : [],
    currentExchange: null,
  };
}

export function finishExchange(
  question: string,
  events: readonly HarnessEvent[],
  outcome: Outcome,
  historyMessages: number,
): Exchange {
  const started = events.find((event) => event.type === "run_started");
  const finished = events.findLast((event) => event.type === "run_finished");
  const answer = finished?.answer || null;
  const hearing = events.find((event) => event.type === "speech_heard");
  const retrieval = events.find((event) => event.type === "context_retrieved");
  const notes: Record<Outcome, string> = {
    finished: "The model returned no answer.",
    stopped: "Stopped before the model answered.",
    failed: "The run failed before the model answered.",
    timed_out: "The run timed out before the model answered.",
  };
  return {
    question,
    answer,
    ...(hearing &&
      hearing.source !== "typed" && { confidence: hearing.confidence }),
    ...(finished?.cached && { cached: true }),
    ...(finished?.spoken && { spoken: finished.spoken }),
    ...(retrieval && { retrieval }),
    note: answer
      ? null
      : finished && finished.status !== "completed"
        ? statusText[finished.status]
        : notes[outcome],
    remembered:
      started !== undefined && historyMessages > started.history_messages,
  };
}
