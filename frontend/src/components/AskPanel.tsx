import {
  Check,
  ChevronDown,
  Circle,
  CornerDownLeft,
  Eye,
  MessageSquare,
  Mic,
  Square,
  Unplug,
  X,
} from "lucide-react";
import { useEffect, useRef } from "react";
import { apiBaseUrl } from "@/lib/api";
import { problemSection } from "@/lib/checks";
import { permissionKey } from "@/lib/delegation";
import { percentage } from "@/lib/describe";
import type { Snapshot } from "@/lib/snapshot";
import { browserSpeech } from "@/lib/speech";
import {
  allProblems,
  ask,
  dispatch,
  inspectStep,
  loadCatalog,
  newConversation,
  openSection,
  setSpeakAnswers,
  stop,
  update,
  useWorkbench,
} from "@/lib/store";
import { PermissionCard } from "./PermissionCard";
import { PlanChecklist } from "./PlanChecklist";
import { Button, IconButton } from "./ui/controls";
import { Microphone, PlaySpeech } from "./VoiceControls";
export function Unreachable() {
  return (
    <section className="unreachable">
      <Unplug />
      <h2>Can't reach the Harness Builder server</h2>
      <p>{apiBaseUrl()}</p>
      <p>Start it from the backend folder, then try again.</p>
      <pre className="code">uv run uvicorn src.main:app --port 8421</pre>
      <Button onClick={() => void loadCatalog()}>Try again</Button>
    </section>
  );
}
const memoryNotice = "The model will not remember this exchange.";

function QuestionBubble({
  text,
  spoken,
  confidence,
}: {
  text: string;
  spoken?: boolean;
  confidence?: number;
}) {
  return (
    <p className="bubble">
      {spoken && <Mic size={14} role="img" aria-label="Spoken question" />}{" "}
      {text}
      {confidence !== undefined && (
        <small>Heard with {percentage(confidence)} confidence</small>
      )}
    </p>
  );
}

function Answer({
  text,
  cached,
  selectSources,
}: {
  text: string;
  cached?: boolean;
  selectSources?: () => void;
}) {
  const parts = [];
  let offset = 0;
  for (const match of text.matchAll(/\[(\d+)\]/g)) {
    parts.push(text.slice(offset, match.index));
    parts.push(
      selectSources ? (
        <button
          key={match.index}
          type="button"
          className="chip citation"
          aria-label={`Source ${match[1]}`}
          onClick={selectSources}
        >
          {match[0]}
        </button>
      ) : (
        <span className="chip" key={match.index}>
          {match[0]}
        </span>
      ),
    );
    offset = match.index + match[0].length;
  }
  return (
    <p className="assistant-answer">
      {parts}
      {text.slice(offset)}{" "}
      {cached && <span className="chip">From the cache</span>}
    </p>
  );
}

function SpokenForm({ text }: { text: string }) {
  return (
    <section className="spoken-form">
      <h4>Spoken as</h4>
      <p>{text}</p>
      <PlaySpeech text={text} />
    </section>
  );
}

function OwnQuestion({
  disabled,
  offerNewConversation,
  receiving,
}: {
  disabled: boolean;
  offerNewConversation: boolean;
  receiving: boolean;
}) {
  const hello = useWorkbench((state) => state.hello);
  const draft = useWorkbench((state) => state.draft);
  if (!hello?.live_available) {
    return (
      <section className="own-question">
        <h3>This server answers scripted questions only</h3>
        <p className="muted">
          To ask your own, run Harness Builder with a model key. The README
          shows how.
        </p>
      </section>
    );
  }
  return (
    <div className="own-question">
      <div className="own-question-head">
        <label htmlFor="own-question">Your question</label>
        {/* Beside the box, because it decides what the next question joins. */}
        {offerNewConversation && (
          <button
            type="button"
            className="text-button"
            disabled={receiving}
            onClick={newConversation}
          >
            New conversation
          </button>
        )}
      </div>
      <textarea
        id="own-question"
        aria-describedby="question-help"
        rows={3}
        maxLength={2000}
        disabled={disabled}
        value={draft}
        onChange={(event) => update({ draft: event.target.value })}
        onKeyDown={(event) => {
          if (
            event.key !== "Enter" ||
            event.shiftKey ||
            event.nativeEvent.isComposing
          )
            return;
          event.preventDefault();
          if (!disabled) ask();
        }}
      />
      <small id="question-help">
        Answered by {hello.live_model}. The harness on the canvas decides what
        it may do.
      </small>
      {draft.length >= 1800 && (
        <small className="character-count">{draft.length} / 2000</small>
      )}
    </div>
  );
}

export function AskPanel({ view }: { view: Snapshot }) {
  const catalog = useWorkbench((state) => state.catalog);
  const scenario = useWorkbench((state) => state.scenario);
  const run = useWorkbench((state) => state.run);
  const playback = useWorkbench((state) => state.playback);
  const pending = useWorkbench((state) => state.pending);
  const answers = useWorkbench((state) => state.answers);
  const outcome = useWorkbench((state) => state.outcome);
  const error = useWorkbench((state) => state.error);
  const source = useWorkbench((state) => state.source);
  const draft = useWorkbench((state) => state.draft);
  const problemCount = useWorkbench((state) => allProblems(state).length);
  const checking = useWorkbench((state) => state.checking);
  const blocked = problemCount > 0 || checking;
  const liveAvailable = useWorkbench((state) => state.hello?.live_available);
  const conversation = useWorkbench((state) => state.conversation);
  const currentExchange = useWorkbench((state) => state.currentExchange);
  const errorCode = useWorkbench((state) => state.errorCode);
  const speakAnswers = useWorkbench((state) => state.speakAnswers);
  const speechAvailable = useWorkbench(
    (state) => state.hello?.speech_available ?? false,
  );
  const transcript = useRef<HTMLDivElement>(null);
  const permissionId = pending?.request.tool_use_id;
  const final = view.status;
  useEffect(() => {
    if (permissionId || final)
      transcript.current?.scrollIntoView?.({ block: "nearest" });
  }, [permissionId, final]);
  if (!catalog) return null;
  const definition = view.definition;
  const busy = playback.receiving || playback.mode === "playing";
  const questions = (own: boolean) =>
    catalog.scenarios
      .filter((question) => (question.preset_id === definition.id) === own)
      .map((question) => (
        <button
          type="button"
          className="question-option"
          aria-pressed={question.id === scenario?.id}
          key={question.id}
          onClick={() => update({ scenario: question })}
        >
          <span className="selector">
            {question.id === scenario?.id ? (
              <Check size={11} />
            ) : (
              <Circle size={12} />
            )}
          </span>
          <span>
            <small>
              {question.spoken && (
                <Mic size={13} aria-label="Spoken question" role="img" />
              )}{" "}
              {question.title}
            </small>
            <span>{question.question}</span>
            {!own && (
              <small className="origin">
                {
                  catalog.presets.find(
                    (preset) => preset.id === question.preset_id,
                  )?.name
                }
              </small>
            )}
          </span>
        </button>
      ));
  const hearing = view.transcript.heard;
  const confidence =
    hearing && hearing.source !== "typed" ? hearing.confidence : undefined;
  const retrievalStep = view.transcript.retrievalStep;
  const entries = view.transcript.permissions;
  const ended =
    Boolean(final) ||
    (!playback.receiving &&
      outcome &&
      playback.playhead === playback.events.length - 1);
  const earlier = run?.source === "live" ? conversation : [];
  const noAnswerNote =
    run?.source === "live" && currentExchange
      ? currentExchange.note
      : "The run stopped before the model answered.";
  const hasConversation = conversation.length > 0 || currentExchange !== null;
  return (
    <section className="sheet ask-panel">
      <div className="panel-title">
        <MessageSquare size={17} />
        <h2>Ask</h2>
      </div>
      <div className="panel-scroll ask-body">
        <div
          role="radiogroup"
          aria-label="Question source"
          className="question-source"
        >
          {(["scripted", "live"] as const).map((option) => (
            <label key={option}>
              <input
                type="radio"
                name="question-source"
                checked={source === option}
                onChange={() => update({ source: option })}
              />
              <span>
                {option === "scripted"
                  ? "Scripted questions"
                  : "Your own question"}
              </span>
            </label>
          ))}
        </div>
        {source === "live" ? (
          <OwnQuestion
            disabled={busy}
            offerNewConversation={
              hasConversation && errorCode !== "conversation_full"
            }
            receiving={playback.receiving}
          />
        ) : (
          <>
            <div className="question-list">{questions(true)}</div>
            <details className="other-questions" open>
              <summary>
                Written for other harnesses
                <ChevronDown size={14} />
              </summary>
              <div className="question-list">{questions(false)}</div>
            </details>
            {scenario && (
              <section className="look">
                <h3>
                  <Eye size={15} />
                  What to look for
                </h3>
                <ul>
                  {scenario.shows.map((description) => (
                    <li key={description}>{description}</li>
                  ))}
                </ul>
              </section>
            )}
          </>
        )}
        {problemCount > 0 && (
          <p className="problem-notice">
            Fix {problemCount} {problemCount === 1 ? "problem" : "problems"} in
            the Harness tab first{" "}
            <Button
              onClick={() =>
                openSection(
                  problemSection(allProblems(useWorkbench.getState())[0].path),
                )
              }
            >
              Show problem
            </Button>
          </p>
        )}
        <div className="ask-actions">
          <Button
            disabled={
              (!busy && blocked) ||
              (source === "live" &&
                (!liveAvailable || (!busy && !draft.trim())))
            }
            className={busy ? "ask-button" : "ask-button primary"}
            onClick={() => (busy ? stop() : ask())}
          >
            {busy ? <Square size={14} /> : <CornerDownLeft size={16} />}{" "}
            {busy ? "Stop" : "Ask"}
          </Button>
          {definition.voice.enabled &&
            source === "live" &&
            liveAvailable &&
            !busy &&
            !blocked && (
              <Microphone key={definition.id} server={speechAvailable} />
            )}
        </div>
        {definition.voice.enabled && browserSpeech().canSpeak && (
          <label className="speak-switch">
            <input
              type="checkbox"
              role="switch"
              aria-checked={speakAnswers}
              checked={speakAnswers}
              onChange={(event) => setSpeakAnswers(event.target.checked)}
            />{" "}
            Speak answers
          </label>
        )}
        {error && (
          <div role="alert" className="notice">
            <div>
              {error}
              {errorCode === "conversation_full" && (
                <Button disabled={playback.receiving} onClick={newConversation}>
                  New conversation
                </Button>
              )}
            </div>
            <IconButton
              label="Dismiss error"
              onClick={() => update({ error: null, errorCode: null })}
            >
              <X size={14} />
            </IconButton>
          </div>
        )}
        {(run || entries.length > 0) && (
          <div className="transcript" ref={transcript}>
            <h3>Transcript</h3>
            {Array.from(earlier.entries()).map(([index, exchange]) => (
              <div className="earlier-exchange" key={`exchange-${index}`}>
                <QuestionBubble
                  text={exchange.question}
                  spoken={exchange.confidence !== undefined}
                  confidence={exchange.confidence}
                />
                {exchange.answer && (
                  <Answer
                    cached={exchange.cached}
                    text={exchange.answer}
                    selectSources={
                      exchange.retrieval &&
                      (() => {
                        if (exchange.retrieval) {
                          dispatch({
                            type: "inspectEarlierRetrieval",
                            event: exchange.retrieval,
                          });
                          update({ inspectorTab: "steps", panel: "steps" });
                        }
                      })
                    }
                  />
                )}
                {exchange.spoken && <SpokenForm text={exchange.spoken} />}
                {exchange.note && <p className="muted">{exchange.note}</p>}
                {!exchange.remembered && <small>{memoryNotice}</small>}
              </div>
            ))}
            <QuestionBubble
              text={view.transcript.question || run?.question || ""}
              confidence={confidence}
              spoken={Boolean(
                run?.scenario?.spoken ||
                  confidence !== undefined ||
                  (run?.source === "live" &&
                    run.heard &&
                    run.heard.source !== "typed"),
              )}
            />
            {view.transcript.delegations.map(({ index, sentence }) => (
              <p className="muted" key={index}>
                {sentence}
              </p>
            ))}
            <PlanChecklist steps={view.transcript.plan} />
            {run?.source === "live" && playback.receiving && !ended && (
              <small aria-live="polite">{view.activity}</small>
            )}
            {entries.map(({ request, decision }) => {
              const key = permissionKey(request);
              if (pending && permissionKey(pending.request) === key)
                return (
                  <PermissionCard
                    key={key}
                    request={request}
                    agent={request.agent}
                    deadline={pending.deadline}
                  />
                );
              const sent = Object.hasOwn(answers, key);
              return (
                <p className="permission-line" key={key}>
                  {sent
                    ? `You ${answers[key] ? "allowed" : "refused"} ${request.tool_name}${request.agent ? ` for ${request.agent}` : ""}.`
                    : decision
                      ? `No answer in time; ${request.tool_name} was refused.`
                      : `Permission requested for ${request.tool_name}${request.agent ? ` for ${request.agent}` : ""}.`}
                </p>
              );
            })}
            {view.transcript.answer ? (
              <Answer
                cached={view.transcript.cached}
                text={view.transcript.answer}
                selectSources={
                  retrievalStep === null
                    ? undefined
                    : () => inspectStep(retrievalStep)
                }
              />
            ) : ended && !error && noAnswerNote ? (
              <p className="muted">{noAnswerNote}</p>
            ) : null}
            {view.transcript.spoken && (
              <SpokenForm text={view.transcript.spoken} />
            )}
            {ended &&
              run?.source === "live" &&
              currentExchange &&
              !currentExchange.remembered && <small>{memoryNotice}</small>}
            {ended && run && (
              <div className="rerun">
                <h3>Run this question on</h3>
                {catalog.presets
                  .filter((preset) => preset.id !== definition.id)
                  .map((preset) => (
                    <Button
                      key={preset.id}
                      onClick={() => ask(preset, run.scenario ?? run.question)}
                    >
                      {preset.name}
                    </Button>
                  ))}
              </div>
            )}
          </div>
        )}
      </div>
    </section>
  );
}
