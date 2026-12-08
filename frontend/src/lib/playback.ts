import type {
  ContextRetrieved,
  HarnessEvent,
} from "@/generated/harness-builder";
import { delegationId } from "./delegation";
import type { NodeId } from "./graph";

export type Speed = 0.5 | 1 | 2 | 4;
export type Selection =
  | { index: number }
  | { station: NodeId }
  | { earlierRetrieval: ContextRetrieved };
export type Playback = {
  events: HarnessEvent[];
  playhead: number;
  mainLoop: boolean;
  mode: "idle" | "playing" | "paused" | "ended";
  speed: Speed;
  receiving: boolean;
  // The first automatic pass can outlast the socket stream while buffered steps play.
  narrating: boolean;
  furthestStep: number;
  selection: Selection | null;
  closedStep: number | null;
};
export const initialPlayback: Playback = {
  events: [],
  playhead: -1,
  mainLoop: false,
  mode: "idle",
  speed: 1,
  narrating: false,
  receiving: false,
  furthestStep: -1,
  selection: null,
  closedStep: null,
};
export type Action =
  | {
      type:
        | "start"
        | "end"
        | "tick"
        | "play"
        | "silence"
        | "pause"
        | "forward"
        | "back"
        | "reset";
    }
  | { type: "chooseLoop"; mainLoop: boolean }
  | { type: "receive"; event: HarnessEvent }
  | { type: "seek"; index: number }
  | { type: "selectStep" | "closeStep"; index: number }
  | { type: "inspectStation"; station: NodeId }
  | { type: "inspectEarlierRetrieval"; event: ContextRetrieved }
  | { type: "closeSettings" }
  | { type: "speed"; speed: Speed };
export function interval(state: Playback, pendingId?: string | null) {
  if (
    pendingId &&
    state.events.slice(state.playhead + 1).some((event) => {
      const request = event.type === "agent_event" ? event.event : event;
      return (
        request.type === "permission_requested" &&
        request.tool_use_id === pendingId
      );
    })
  )
    return 60;
  return 480 / state.speed;
}
export function playback(state: Playback, action: Action): Playback {
  const last = state.events.length - 1;
  function keepMainLoop(index: number) {
    if (!state.mainLoop) return false;
    const call = delegationId(state.events[state.playhead]);
    if (call === null) return false;
    // A seek may cross another call, even if the model reused a tool id.
    for (
      let position = Math.min(state.playhead, index);
      position <= Math.max(state.playhead, index);
      position++
    ) {
      if (delegationId(state.events[position]) !== call) return false;
    }
    return true;
  }
  switch (action.type) {
    case "chooseLoop":
      return { ...state, mainLoop: action.mainLoop };
    case "reset":
      return { ...initialPlayback, speed: state.speed };
    case "start":
      return {
        ...initialPlayback,
        speed: state.speed,
        mode: "playing",
        receiving: true,
        narrating: true,
      };
    case "receive":
      return state.receiving
        ? { ...state, events: [...state.events, action.event] }
        : state;
    case "end":
      return {
        ...state,
        receiving: false,
        mode: state.playhead === last ? "ended" : state.mode,
      };
    case "tick": {
      if (state.mode !== "playing") return state;
      const playhead = Math.min(last, state.playhead + 1);
      return {
        ...state,
        playhead,
        mainLoop: keepMainLoop(playhead),
        furthestStep: Math.max(state.furthestStep, playhead),
        mode: playhead === last && !state.receiving ? "ended" : "playing",
      };
    }
    case "play":
      return last < 0 && !state.receiving
        ? state
        : {
            ...state,
            narrating: false,
            mainLoop:
              state.playhead === last && !state.receiving
                ? false
                : state.mainLoop,
            selection: null,
            closedStep: null,
            mode: last === 0 && !state.receiving ? "ended" : "playing",
            playhead:
              state.playhead === last && !state.receiving ? 0 : state.playhead,
          };
    case "silence":
      return { ...state, narrating: false };
    case "pause":
      return { ...state, mode: "paused", narrating: false };
    case "forward":
    case "back":
    case "seek":
    case "selectStep": {
      const target =
        action.type === "seek" || action.type === "selectStep"
          ? Math.trunc(action.index)
          : state.playhead + (action.type === "forward" ? 1 : -1);
      const playhead = Math.max(last < 0 ? -1 : 0, Math.min(last, target));
      return {
        ...state,
        narrating: false,
        mode: "paused",
        playhead,
        mainLoop:
          keepMainLoop(playhead) &&
          !(
            action.type === "selectStep" &&
            state.events[playhead]?.type === "agent_event"
          ),
        furthestStep: Math.max(state.furthestStep, state.playhead, playhead),
        selection: action.type === "selectStep" ? { index: playhead } : null,
        closedStep: null,
      };
    }
    case "closeStep":
      return { ...state, closedStep: action.index };
    case "inspectEarlierRetrieval":
      return {
        ...state,
        mode: "paused",
        narrating: false,
        selection: { earlierRetrieval: action.event },
      };
    case "inspectStation":
      return {
        ...state,
        mode: state.mode === "playing" ? "paused" : state.mode,
        narrating: false,
        selection: { station: action.station },
      };
    case "closeSettings":
      return { ...state, selection: null };
    case "speed":
      return { ...state, speed: action.speed };
  }
}
