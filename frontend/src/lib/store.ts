import { create } from "zustand";
import type {
  Catalog,
  ClientMessage,
  DefinitionProblem,
  ErrorCode,
  HarnessDefinition,
  Hello,
  LiveHeard,
  Outcome,
  ScenarioSummary,
  ServerMessage,
} from "@/generated/harness-builder";
import {
  fetchCatalog,
  RejectedDefinition,
  validateDefinition,
} from "./catalog";
import { localProblems, type Section, sectionForStation } from "./checks";
import { Connection, type ConnectionStatus } from "./connection";
import {
  type Conversation,
  definitionKey,
  emptyConversation,
  finishExchange,
  startQuestion,
} from "./conversation";
import {
  type PermissionNotice,
  permissionKey,
  permissionNotice,
} from "./delegation";
import type { Answers } from "./describe";
import {
  changeList,
  isEdited,
  type ListAction,
  type ListPath,
  type Origin,
  reorderFields,
  replaceField,
} from "./draft";
import type { NodeId } from "./graph";
import { harnessStorage, type SavedHarness } from "./harness-storage";
import {
  type Action,
  initialPlayback,
  type Playback,
  playback,
} from "./playback";
import { browserSpeech, narration } from "./speech";

type RejectedField = { text: string; message: string };
export type Theme = "system" | "light" | "dark";
type Source = "scripted" | "live";
type Run = { definition: HarnessDefinition; question: string } & (
  | { source: "scripted"; scenario: ScenarioSummary }
  | { source: "live"; scenario: null; heard?: LiveHeard }
);
type State = Conversation & {
  origin: Origin;
  saved: SavedHarness[];
  rejected: Record<string, RejectedField>;
  problems: DefinitionProblem[];
  checking: boolean;
  saveError: string | null;
  pendingSwitch: (() => void) | null;
  editorSection: Section | null;
  jump: number;
  source: Source;
  draft: string;
  speakAnswers: boolean;
  errorCode: ErrorCode | null;
  catalog: Catalog | null;
  catalogError: string | null;
  definition: HarnessDefinition | null;
  scenario: ScenarioSummary | null;
  connection: ConnectionStatus;
  hello: Hello | null;
  playback: Playback;
  run: Run | null;
  pending: { request: PermissionNotice; deadline: number } | null;
  announcedPermission: PermissionNotice | null;
  answers: Answers;
  outcome: Outcome | null;
  error: string | null;
  theme: Theme;
  inspectorTab: "steps" | "harness";
  panel: "ask" | "log" | "steps";
  exportOpen: boolean;
};
export const useWorkbench = create<State>(() => ({
  ...emptyConversation(),
  origin: null,
  saved: [],
  rejected: {},
  problems: [],
  checking: false,
  saveError: null,
  pendingSwitch: null,
  editorSection: null,
  jump: 0,
  source: "scripted",
  draft: "",
  speakAnswers: true,
  errorCode: null,
  catalog: null,
  catalogError: null,
  definition: null,
  scenario: null,
  connection: "Connecting",
  hello: null,
  playback: initialPlayback,
  run: null,
  pending: null,
  announcedPermission: null,
  answers: {},
  outcome: null,
  error: null,
  theme: "system",
  inspectorTab: "steps",
  panel: "ask",
  exportOpen: false,
}));
const get = useWorkbench.getState;
export const update = useWorkbench.setState;
export function dispatch(a: Action) {
  const previous = get().playback;
  if (
    previous.narrating &&
    get().definition?.voice.enabled &&
    [
      "pause",
      "back",
      "forward",
      "seek",
      "selectStep",
      "inspectStation",
      "inspectEarlierRetrieval",
    ].includes(a.type)
  )
    browserSpeech().cancel();
  update((s) => {
    const next = playback(s.playback, a);
    const navigating = [
      "seek",
      "forward",
      "back",
      "play",
      "selectStep",
    ].includes(a.type);
    const announced = s.announcedPermission;
    return {
      playback: next,
      announcedPermission:
        announced &&
        !navigating &&
        (next.events[next.playhead]?.seq ?? -1) <
          (announced.outerSeq ?? announced.seq)
          ? announced
          : null,
    };
  });
  const state = get();
  if (
    a.type === "tick" &&
    state.playback.narrating &&
    state.speakAnswers &&
    state.definition?.voice.enabled &&
    state.playback.playhead > previous.furthestStep
  ) {
    const words = narration(state.playback.events[state.playback.playhead]);
    if (words) browserSpeech().say(words);
  }
}
export function setSpeakAnswers(enabled: boolean) {
  if (!enabled) browserSpeech().cancel();
  update({ speakAnswers: enabled });
}
let queued: Run | null = null;
let active = false;
let stopping = false;
let reset: "queued" | "sent" | null = null;
let loadGeneration = 0;

function clearRun() {
  dispatch({ type: "reset" });
  update({
    run: null,
    pending: null,
    announcedPermission: null,
    answers: {},
    outcome: null,
  });
}

function clearConversation() {
  update(emptyConversation());
  if (get().run?.source === "live" && get().run !== queued) clearRun();
  if (get().errorCode === "conversation_full")
    update({ error: null, errorCode: null });
}

function showRun(run: Run) {
  dispatch({ type: "start" });
  update({
    run,
    definition: run.definition,
    ...(get().definition?.id !== run.definition.id && { speakAnswers: true }),
    source: run.source,
    ...(run.scenario ? { scenario: run.scenario } : {}),
    pending: null,
    announcedPermission: null,
    answers: {},
    outcome: null,
    error: null,
    errorCode: null,
    inspectorTab: "steps",
    panel: "ask",
  });
}

function sendQueued() {
  if (active || get().connection !== "Connected") return;
  if (reset) {
    if (reset === "queued") {
      reset = "sent";
      if (!connection.send({ type: "reset" })) connection.close();
    }
    return;
  }
  const run = queued;
  if (!run) return;
  queued = null;
  if (run.source === "live" && !get().hello?.live_available) {
    clearRun();
    return;
  }
  if (get().run !== run) showRun(run);
  const message: ClientMessage =
    run.source === "live"
      ? {
          type: "run",
          mode: "live",
          definition: run.definition,
          question: run.question,
          ...(run.heard && { heard: run.heard }),
        }
      : {
          type: "run",
          mode: "scripted",
          definition: run.definition,
          scenario_id: run.scenario.id,
        };
  if (!connection.send(message)) {
    connection.close();
    return;
  }
  active = true;
  update(startQuestion(get(), run.definition, run.source));
  if (
    run.source === "live" &&
    !run.heard &&
    get().draft.trim() === run.question
  )
    update({ draft: "" });
}

export function newConversation() {
  if (get().connection !== "Connected") {
    if (queued?.source === "live") queued = null;
    clearConversation();
    return;
  }
  if (active || reset || queued) return;
  reset = "queued";
  sendQueued();
}

export function receive(message: ServerMessage) {
  switch (message.type) {
    case "hello":
      active = false;
      stopping = false;
      reset = null;
      clearConversation();
      update({ hello: message });
      sendQueued();
      break;
    case "reset_done":
      reset = null;
      clearConversation();
      sendQueued();
      break;
    case "event": {
      if (!active || !get().run || !get().playback.receiving) return;
      const event = message.event;
      dispatch({ type: "receive", event: event });
      const inner = event.type === "agent_event" ? event.event : event;
      const request = permissionNotice(event);
      if (request && !stopping) {
        update({
          announcedPermission: request,
          pending: {
            request,
            deadline:
              Date.now() + (get().hello?.permission_seconds ?? 60) * 1000,
          },
          panel: "ask",
        });
      }
      const pending = get().pending?.request;
      if (
        inner.type === "permission_decided" &&
        pending?.tool_use_id === inner.tool_use_id &&
        pending.callerId ===
          (event.type === "agent_event" ? event.tool_use_id : undefined)
      )
        update({ pending: null });
      break;
    }
    case "run_ended": {
      const hello = get().hello;
      if (hello) update({ hello: { ...hello, runs_left: message.runs_left } });
      const { run, playback } = get();
      if (active && run) {
        if (run.source === "live") {
          update({
            currentExchange: finishExchange(
              run.question,
              playback.events,
              message.outcome,
              message.history_messages,
            ),
          });
        }
        dispatch({ type: "end" });
        update({ outcome: message.outcome, pending: null });
      }
      active = false;
      stopping = false;
      sendQueued();
      break;
    }
    case "error":
      update({ error: message.message, errorCode: message.code });
      if (message.fatal) connection.close();
      else if (reset === "sent") {
        reset = null;
        sendQueued();
      } else if (
        active &&
        !get().playback.events.length &&
        [
          "busy",
          "unknown_scenario",
          "live_unavailable",
          "live_limit",
          "conversation_full",
          "rate_limited",
          "run_limit",
          "invalid_message",
        ].includes(message.code)
      ) {
        // A rejected question has no event stream or run_ended frame.
        active = false;
        stopping = false;
        dispatch({ type: "end" });
        update({ outcome: "failed" });
        sendQueued();
      }
      break;
  }
}
export const connection = new Connection(receive, (status) => {
  update({ connection: status });
  if (status === "Offline") {
    queued = null;
    active = false;
    stopping = false;
    reset = null;
    if (get().playback.receiving) {
      dispatch({ type: "end" });
      update({ pending: null, outcome: "failed" });
    }
  }
});
export async function loadCatalog() {
  const generation = ++loadGeneration;
  update({ catalogError: null });
  try {
    const catalog = await fetchCatalog();
    if (generation !== loadGeneration) return;
    const definition = catalog.presets[0];
    if (!definition) throw new Error("No harnesses are available.");
    update({
      catalog,
      origin: { kind: "showcase", definition },
      saved: storage(catalog).load(),
      rejected: {},
      problems: [],
      checking: false,
      saveError: null,
      pendingSwitch: null,
      definition,
      scenario:
        catalog.scenarios.find((s) => s.preset_id === definition.id) ?? null,
    });
    connection.connect();
  } catch (e) {
    if (generation === loadGeneration)
      update({
        catalogError:
          e instanceof Error ? e.message : "Could not load catalog.",
        connection: "Offline",
      });
  }
}
export function shutdown() {
  browserSpeech().cancel();
  loadGeneration++;
  cancelValidation();
  connection.close();
}
function stopActiveRun() {
  if (active && !stopping) {
    stopping = connection.send({ type: "stop" });
    if (!stopping) connection.close();
    update({ pending: null, announcedPermission: null });
  }
}

function storage(catalog = get().catalog) {
  return harnessStorage(
    () => window.localStorage,
    catalog?.presets.map((item) => item.id) ?? [],
  );
}

export function edited(state: State) {
  return (
    isEdited(state.definition, state.origin) ||
    Object.keys(state.rejected).length > 0
  );
}

let validationTimer: ReturnType<typeof setTimeout> | undefined;
let validation: AbortController | undefined;
function cancelValidation() {
  clearTimeout(validationTimer);
  validation?.abort();
}
export async function checkedProblems(
  definition: HarnessDefinition,
  signal?: AbortSignal,
) {
  const problems = localProblems(definition);
  try {
    const answer = await validateDefinition(definition, signal);
    if (answer.valid) return problems;
    return answer.problems.length
      ? answer.problems
      : [{ path: "", message: "The server rejected this harness." }];
  } catch (error) {
    if (error instanceof RejectedDefinition)
      return [{ path: "", message: error.message }];
    return problems;
  }
}
function checkLater(definition: HarnessDefinition) {
  cancelValidation();
  const controller = new AbortController();
  validation = controller;
  update({ problems: localProblems(definition), checking: true });
  validationTimer = setTimeout(async () => {
    const problems = await checkedProblems(definition, controller.signal);
    if (!controller.signal.aborted && get().definition === definition)
      update({ problems, checking: false });
  }, 400);
}

function clearDraftRun(resetHistory = true) {
  const { conversationDefinition } = get();
  browserSpeech().cancel();
  queued = null;
  stopActiveRun();
  clearRun();
  update({ ...emptyConversation(), error: null, errorCode: null });
  if (
    resetHistory &&
    conversationDefinition &&
    get().connection === "Connected" &&
    !reset
  ) {
    reset = "queued";
    sendQueued();
  }
}
function openDefinition(
  definition: HarnessDefinition,
  origin: Origin,
  resetHistory = true,
) {
  cancelValidation();
  clearDraftRun(resetHistory);
  const scenarios = get().catalog?.scenarios ?? [];
  update({
    definition,
    origin,
    scenario:
      scenarios.find((item) => item.preset_id === definition.id) ??
      scenarios[0] ??
      null,
    speakAnswers: true,
    inspectorTab: "harness",
    panel: "steps",
    editorSection: null,
    problems: [],
    checking: false,
    rejected: {},
    saveError: null,
    pendingSwitch: null,
  });
  if (origin?.kind !== "showcase") checkLater(definition);
}
function guardSwitch(action: () => void) {
  if (edited(get())) update({ pendingSwitch: action });
  else action();
}
export function confirmSwitch() {
  const action = get().pendingSwitch;
  update({ pendingSwitch: null });
  action?.();
}
export function createDraft(definition: HarnessDefinition) {
  guardSwitch(() => openDefinition(definition, null));
}
export function selectHarness(id: string) {
  const { catalog, saved, origin } = get();
  if (origin?.definition.id === id) return;
  const showcase = catalog?.presets.find((item) => item.id === id);
  const definition =
    showcase ?? saved.find((item) => item.definition.id === id)?.definition;
  if (definition)
    guardSwitch(() =>
      openDefinition(definition, {
        kind: showcase ? "showcase" : "saved",
        definition,
      }),
    );
}
export function discardDraft() {
  const origin = get().origin;
  const definition = origin?.definition ?? get().catalog?.presets[0];
  if (definition)
    openDefinition(definition, origin ?? { kind: "showcase", definition });
}
export function editDraft(
  definition: HarnessDefinition,
  path: string,
  text = "",
) {
  const rejected = { ...get().rejected };
  for (const key of Object.keys(rejected)) {
    if (key === path || key.startsWith(`${path}.`)) delete rejected[key];
  }
  const problem = localProblems(definition).find(
    (item) => item.path === path || item.path.startsWith(`${path}.`),
  );
  if (problem) {
    rejected[path] = { text, message: problem.message };
    update({ rejected });
    return;
  }
  acceptDraft(definition, rejected);
}
function acceptDraft(
  definition: HarnessDefinition,
  rejected: Record<string, RejectedField>,
) {
  const previous = get().definition;
  if (previous && definitionKey(previous) === definitionKey(definition)) {
    update({ rejected });
    return;
  }
  if (get().run || queued || get().conversationDefinition) clearDraftRun();
  update({ definition, rejected, saveError: null });
  checkLater(definition);
}
export function editList(path: ListPath, action: ListAction, index = 0) {
  const { definition, rejected } = get();
  if (!definition) return;
  const next = changeList(definition, path, action, index);
  if (next !== definition)
    acceptDraft(next, reorderFields(rejected, path, action, index));
}
export function editField(path: string, value: unknown, text = String(value)) {
  const definition = get().definition;
  if (definition) editDraft(replaceField(definition, path, value), path, text);
}
export function allProblems(state: State) {
  return [
    ...Object.entries(state.rejected).map(([path, field]) => ({
      path,
      message: field.message,
    })),
    ...state.problems.filter(
      (problem) => !Object.hasOwn(state.rejected, problem.path),
    ),
  ];
}
export function saveDraft(name?: string) {
  const { definition, origin, checking } = get();
  if (!definition || checking || allProblems(get()).length) return false;
  try {
    const result = storage().save(
      name === undefined ? definition : { ...definition, name },
      name !== undefined || origin?.kind !== "saved",
    );
    if (result.definition.id !== definition.id) clearDraftRun();
    update({
      ...result,
      origin: { kind: "saved", definition: result.definition },
      saveError: null,
    });
    return true;
  } catch (error) {
    update({
      saveError:
        error instanceof Error
          ? error.message
          : "Could not save in this browser",
    });
    return false;
  }
}
export function deleteDraft() {
  const { origin, catalog } = get();
  if (origin?.kind !== "saved" || !catalog?.presets[0]) return;
  try {
    update({ saved: storage().remove(origin.definition.id) });
    const definition = catalog.presets[0];
    openDefinition(definition, { kind: "showcase", definition });
  } catch {
    update({ saveError: "Could not save in this browser" });
  }
}
export function openSection(section: Section) {
  update({
    inspectorTab: "harness",
    panel: "steps",
    editorSection: section,
    jump: get().jump + 1,
  });
}

export function ask(
  definition = get().definition,
  selection: ScenarioSummary | string | null = get().source === "live"
    ? get().draft
    : get().scenario,
  heard?: LiveHeard,
) {
  if (!definition || selection === null) return;
  if (definition !== get().definition) {
    // Comparison buttons switch harnesses too, including the unsaved-change prompt.
    const preset = get().catalog?.presets.find(
      (item) => item.id === definition.id,
    );
    if (preset) {
      guardSwitch(() => {
        const previous = get().conversationDefinition;
        // A live run with a different definition resets history on the server.
        const resetsOnRun =
          typeof selection === "string" &&
          previous &&
          definitionKey(previous) !== definitionKey(preset);
        openDefinition(
          preset,
          { kind: "showcase", definition: preset },
          !resetsOnRun,
        );
        ask(preset, selection, heard);
      });
      return;
    }
    return;
  }
  if (get().checking || allProblems(get()).length) return;
  let run: Run;
  if (typeof selection === "string") {
    const question = selection.trim();
    if (
      !question ||
      question.length > 2000 ||
      (get().connection === "Connected" && !get().hello?.live_available)
    )
      return;
    run = {
      definition,
      source: "live",
      scenario: null,
      question,
      ...(heard && { heard }),
    };
  } else {
    run = {
      definition,
      source: "scripted",
      scenario: selection,
      question: selection.question,
    };
  }
  browserSpeech().cancel();
  dispatch({ type: "silence" });
  queued = run;
  if (active) {
    stopActiveRun();
    return;
  }
  showRun(run);
  if (get().connection === "Connected") sendQueued();
  else connection.connect();
}

export function stop() {
  browserSpeech().cancel();
  dispatch({ type: "silence" });
  if (queued) {
    queued = null;
    if (!active) {
      dispatch({ type: "end" });
      update({ outcome: "stopped" });
    }
  } else if (active) stopActiveRun();
  else dispatch({ type: "pause" });
}
export function respond(allow: boolean) {
  const pending = get().pending;
  if (!pending || Date.now() >= pending.deadline) return;
  const id = pending.request.tool_use_id;
  if (connection.send({ type: "permission", tool_use_id: id, allow })) {
    update((s) => ({
      answers: { ...s.answers, [permissionKey(pending.request)]: allow },
      pending: null,
    }));
  } else connection.close();
}
export function inspectStep(index: number) {
  dispatch({ type: "selectStep", index });
  update({ inspectorTab: "steps", panel: "steps" });
}
export function inspectStation(station: NodeId, latest: number) {
  if (!get().run && !get().playback.events.length) {
    const definition = get().definition;
    if (definition) openSection(sectionForStation(station, definition));
    return;
  }
  if (latest >= 0) {
    inspectStep(latest);
    return;
  }
  dispatch({ type: "inspectStation", station });
  update({ inspectorTab: "steps", panel: "steps" });
}
export function cycleTheme() {
  const next: Theme =
    get().theme === "system"
      ? "light"
      : get().theme === "light"
        ? "dark"
        : "system";
  update({ theme: next });
  if (next === "system") delete document.documentElement.dataset.theme;
  else document.documentElement.dataset.theme = next;
  try {
    localStorage.setItem("harness-builder-theme", next);
  } catch {}
}
