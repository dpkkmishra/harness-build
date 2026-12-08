import { EyeOff } from "lucide-react";
import type {
  CacheChecked,
  ContextTokens,
  FinishChecked,
  HarnessDefinition,
  HarnessEvent,
  PrefixReport,
  ProviderBlock,
  RetrievedPassage,
  SubAgentFinished,
  Usage,
} from "@/generated/harness-builder";
import type { Delegation } from "@/lib/delegation";
import {
  describe as describeEvent,
  num,
  percentage,
  seconds,
  total,
} from "@/lib/describe";
import { toolInput } from "@/lib/events";
import { quantity } from "@/lib/graph";
import { PlanChecklist } from "./PlanChecklist";
import { Chip, Code } from "./ui/controls";
import { PlaySpeech } from "./VoiceControls";

function ScoreMeter({ value, floor }: { value: number; floor?: number }) {
  return (
    <div aria-hidden="true" className="score-meter">
      <span style={{ width: percentage(value) }} />
      {floor !== undefined && <i style={{ left: percentage(floor) }} />}
    </div>
  );
}
function CacheOutcome({
  event,
  floor,
}: {
  event: CacheChecked;
  floor: number;
}) {
  return (
    <>
      <p>{describeEvent(event)}</p>
      {event.matched_question && (
        <>
          <h4>{event.hit ? "Matched question" : "Closest question"}</h4>
          <p>{event.matched_question}</p>
        </>
      )}
      {event.similarity !== null && (
        <>
          <ScoreMeter value={event.similarity} floor={floor} />
          <p>
            {percentage(event.similarity)} alike. Minimum {percentage(floor)}.
          </p>
        </>
      )}
      {event.age_seconds !== null && <p>{storedAgo(event.age_seconds)}</p>}
      {!event.semantic_available && !event.skipped && (
        <p>Semantic matching was unavailable. Only exact matching was used.</p>
      )}
    </>
  );
}
function storedAgo(seconds: number): string {
  if (seconds < 1) return "Stored less than a second ago.";
  const whole = Math.round(seconds);
  if (whole < 90)
    return `Stored ${whole} ${whole === 1 ? "second" : "seconds"} ago.`;
  return `Stored ${Math.round(whole / 60)} minutes ago.`;
}
function PromptPrefix({
  prefix,
  usage,
}: {
  prefix: PrefixReport;
  usage?: Usage;
}) {
  const parts = {
    tools: "tools",
    system: "system prompt",
    history: "earlier messages",
  };
  return (
    <section>
      <h4>Prompt prefix</h4>
      <ScoreMeter
        value={prefix.reused_tokens / Math.max(1, prefix.total_tokens)}
      />
      <p>
        {num(prefix.reused_tokens)} of {num(prefix.total_tokens)} tokens reused.
      </p>
      <p>
        {prefix.broken_by
          ? `The ${parts[prefix.broken_by]} changed, so the provider's cache starts again from there.`
          : "Everything before the new messages was unchanged, so a provider can read it from its cache."}
      </p>
      {usage &&
        (usage.cache_read_input_tokens > 0 ||
          usage.cache_creation_input_tokens > 0) && (
          <dl>
            <dt>Read from cache</dt>
            <dd>{num(usage.cache_read_input_tokens)}</dd>
            <dt>Written to cache</dt>
            <dd>{num(usage.cache_creation_input_tokens)}</dd>
          </dl>
        )}
    </section>
  );
}
function FinishOutcome({
  event,
  finish,
}: {
  event: FinishChecked;
  finish: HarnessDefinition["finish"];
}) {
  const passed = finish.require_tools.filter(
    (tool) => !event.missing_tools.includes(tool),
  );
  return (
    <>
      <h4>
        {
          {
            accepted: "Accepted",
            sent_back: "Sent back to the model",
            flagged:
              "Shown with a warning: the checks did not pass and no send-backs were left",
          }[event.action]
        }
      </h4>
      {event.passed && <p>All finish checks passed.</p>}
      {finish.require_plan_done && !event.unfinished_steps.length && (
        <p>No unfinished plan steps.</p>
      )}
      {passed.length > 0 && <p>Tools passed: {passed.join(", ")}.</p>}
      {event.unfinished_steps.length > 0 && (
        <>
          <h4>Unfinished steps</h4>
          <ul>
            {Array.from(event.unfinished_steps.entries(), ([index, step]) => (
              <li key={`${index}-${step}`}>{step}</li>
            ))}
          </ul>
        </>
      )}
      {event.missing_tools.length > 0 && (
        <p>Not passed yet: {event.missing_tools.join(", ")}.</p>
      )}
    </>
  );
}
function ranks(passage: RetrievedPassage) {
  if (passage.keyword_rank && passage.vector_rank)
    return `keyword #${passage.keyword_rank}, vector #${passage.vector_rank}`;
  if (passage.keyword_rank) return "keyword only";
  if (passage.vector_rank) return "vector only";
  return "";
}
function ProviderData({ block }: { block: ProviderBlock }) {
  const type = block.data.type;
  if (type === "thinking" || type === "redacted_thinking") {
    return (
      <div className="hidden-reasoning">
        <EyeOff size={15} aria-hidden="true" />
        <div>
          <strong>Hidden reasoning</strong>
          <small>
            The model reasoned before replying. The reasoning is not readable;
            the harness passes it back unchanged on the next call.
          </small>
        </div>
      </div>
    );
  }
  return (
    <details>
      <summary>
        Provider data ({typeof type === "string" && type ? type : "unknown"})
      </summary>
      <Code value={block.data} />
    </details>
  );
}

function TokenBar({
  tokens,
  trigger,
}: {
  tokens: ContextTokens;
  trigger: number | null;
}) {
  const sum = total(tokens);
  const scale = Math.max(sum, trigger ?? 0, 1);
  return (
    <>
      <div className="token-bar">
        {(["system", "tools", "history"] as const).map((key) => (
          <i
            key={key}
            className={key}
            style={{ width: `${(100 * tokens[key]) / scale}%` }}
          />
        ))}
        {trigger !== null && (
          <b
            title={`Compaction at ${num(trigger)} tokens`}
            style={{ left: `calc(${(100 * trigger) / scale}% - 2px)` }}
          />
        )}
      </div>
      <dl>
        {(["system", "tools", "history"] as const).map((key) => (
          <div className="metric" key={key}>
            <dt>
              <i className={`token-key ${key}`} aria-hidden="true" />
              {
                {
                  system: "System prompt",
                  tools: "Tools",
                  history: "Conversation",
                }[key]
              }
            </dt>
            <dd>{num(tokens[key])}</dd>
          </div>
        ))}
        <dt>Total tokens</dt>
        <dd>{num(sum)}</dd>
      </dl>
      {trigger !== null && <small>Compaction at {num(trigger)} tokens</small>}
    </>
  );
}
function AgentReport({
  event,
  delegation,
}: {
  event: SubAgentFinished;
  delegation?: Delegation;
}) {
  const main = delegation?.mainContext ?? 0;
  const peak = event.peak_context_tokens;
  const scale = Math.max(peak, main, 1);
  return (
    <>
      <h4>Context</h4>
      <p>
        {event.agent} at its largest: {quantity(peak, "token")}
      </p>
      <ScoreMeter value={peak / scale} />
      <p>Main loop when it delegated: {quantity(main, "token")}</p>
      <ScoreMeter value={main / scale} />
      <p>
        Returned to the main loop: {quantity(event.answer_chars, "character")}
      </p>
      <dl>
        <dt>Tokens in</dt>
        <dd>{num(event.usage.input_tokens)}</dd>
        <dt>Tokens out</dt>
        <dd>{num(event.usage.output_tokens)}</dd>
      </dl>
      <p>
        {describeEvent(event, {}, delegation?.start.definition.loop.max_turns)}
      </p>
      <p>{event.changed ? "It changed something" : "It changed nothing"}</p>
    </>
  );
}
type Props = {
  delegation?: Delegation;
  events: HarnessEvent[];
  index: number;
  definition: HarnessDefinition;
};
export function StepDetails({ events, index, definition, delegation }: Props) {
  const event = events[index];
  const content = () => {
    switch (event.type) {
      case "agent_started":
        return (
          <>
            <h4>Task</h4>
            <p className="agent-task">{event.task}</p>
            <dl>
              <dt>Tools</dt>
              <dd>{event.definition.tools.enabled.join(", ") || "None"}</dd>
              <dt>Turn limit</dt>
              <dd>{event.definition.loop.max_turns}</dd>
            </dl>
            <p>
              It starts with an empty context: it sees the task and nothing else
              from this conversation.
            </p>
            <p>
              The permission rules and hooks of this harness apply to everything
              it does.
            </p>
          </>
        );
      case "agent_finished":
        return <AgentReport event={event} delegation={delegation} />;
      case "cache_checked":
        return (
          <CacheOutcome event={event} floor={definition.cache.min_similarity} />
        );
      case "cache_stored":
        return <p>{describeEvent(event)}</p>;
      case "instructions_loaded":
        return (
          <ul>
            {Array.from(event.files.entries(), ([index, file]) => (
              <li key={`${index}-${file.path}`}>
                {file.path} ·{" "}
                {file.found
                  ? `${num(file.characters)} characters${file.truncated ? ", cut" : ""}`
                  : "not found"}
              </li>
            ))}
          </ul>
        );
      case "plan_updated":
        return <PlanChecklist steps={event.steps} />;
      case "finish_checked":
        return <FinishOutcome event={event} finish={definition.finish} />;
      case "context_retrieved":
        return (
          <>
            <h4>Queries searched</h4>
            <ul>
              {event.queries.map((query) => (
                <li key={query}>{query}</li>
              ))}
            </ul>
            <p>
              {event.mode_used} search
              {event.embedder &&
                ` · ${event.embedder === "local-hash" ? "local stand-in" : event.embedder}`}
            </p>
            <h4>Handbook sources</h4>
            <ol className="source-list">
              {event.passages.map((passage) => (
                <li key={passage.number}>
                  <strong>
                    [{passage.number}] {passage.source}
                  </strong>
                  <ScoreMeter value={passage.score} />
                  <small>
                    {percentage(passage.score)} · {ranks(passage)}
                  </small>
                  <p>{passage.text}</p>
                </li>
              ))}
            </ol>
            <p>
              {num(event.dropped)} dropped. {num(event.tokens)} tokens added.
            </p>
          </>
        );
      case "answer_checked":
        return (
          <>
            <h4>
              {
                {
                  accepted: "Accepted",
                  retry: "Sent back",
                  flagged: "Flagged",
                }[event.action]
              }
            </h4>
            <p>
              {event.citations.length
                ? "Citations found "
                : "No citations found."}
              {event.citations.map((number) => (
                <Chip key={number}>[{number}]</Chip>
              ))}
            </p>
            {event.unknown.length > 0 && (
              <p>
                Sources not given{" "}
                {event.unknown.map((number) => (
                  <Chip tone="stop" key={number}>
                    [{number}]
                  </Chip>
                ))}
              </p>
            )}
          </>
        );
      case "speech_heard":
        return (
          <>
            <h4>Transcript</h4>
            <p>{event.transcript}</p>
            <ScoreMeter
              value={event.confidence}
              floor={definition.voice.min_confidence}
            />
            <p>
              {percentage(event.confidence)} confidence. Minimum{" "}
              {percentage(definition.voice.min_confidence)}.
            </p>
            <p>
              {
                {
                  deepgram: "Deepgram",
                  browser: "this browser",
                  typed: "typed",
                  scripted: "scripted",
                }[event.source]
              }{" "}
              · {event.duration_ms / 1000} s
            </p>
          </>
        );
      case "speech_spoken":
        return (
          <>
            <p>{event.text}</p>
            <small>About {seconds(event.estimated_ms)} s</small>
            {event.kind === "answer" && <PlaySpeech text={event.text} />}
          </>
        );
      case "context_built":
        return (
          <>
            <h4>Context window</h4>
            <TokenBar
              tokens={event.tokens}
              trigger={
                definition.context.compaction.enabled
                  ? definition.context.compaction.trigger_tokens
                  : null
              }
            />
            <h4>System prompt</h4>
            <Code value={event.system_prompt} />
            {Array.from(event.messages.entries()).map(
              ([messageIndex, message]) => (
                <section key={`message-${messageIndex}`}>
                  {/* One heading per message, however many parts it has. */}
                  <h4>
                    {message.role === "assistant"
                      ? "Assistant"
                      : message.content.every(
                            (block) => block.type === "tool_result",
                          )
                        ? "Tool result"
                        : "You"}
                  </h4>
                  {Array.from(message.content.entries()).map(
                    ([blockIndex, block]) =>
                      block.type === "text" ? (
                        <p key={`block-${blockIndex}`}>{block.text}</p>
                      ) : block.type === "provider" ? (
                        <ProviderData
                          key={`block-${blockIndex}`}
                          block={block}
                        />
                      ) : (
                        <Code key={`block-${blockIndex}`} value={block} />
                      ),
                  )}
                </section>
              ),
            )}
          </>
        );
      case "context_compacted":
        return (
          <dl>
            <dt>Before</dt>
            <dd>{num(total(event.tokens_before))} tokens</dd>
            <dt>After</dt>
            <dd>{num(total(event.tokens_after))} tokens</dd>
            <dt>Messages removed</dt>
            <dd>{event.removed_messages}</dd>
            <dt>Question kept</dt>
            <dd>{event.kept_question ? "Yes" : "No"}</dd>
          </dl>
        );
      case "model_called":
        return (
          <>
            {Array.from(event.response.content.entries()).map(
              ([blockIndex, block]) => (
                <div key={`response-${blockIndex}`}>
                  {block.type === "text" ? (
                    <p>{block.text}</p>
                  ) : block.type === "tool_use" ? (
                    <>
                      <h4>{block.name}</h4>
                      <Code value={block.input} />
                    </>
                  ) : (
                    <ProviderData block={block} />
                  )}
                </div>
              ),
            )}
            <dl>
              <dt>Model</dt>
              <dd>{event.model}</dd>
              <dt>Stop reason</dt>
              <dd>
                {
                  {
                    end_turn: "End of turn",
                    tool_use: "Tool call",
                    max_tokens: "Output token limit",
                    refusal: "Refusal",
                  }[event.response.stop_reason]
                }
              </dd>
              <dt>Tokens in {event.usage_estimated && "(estimated)"}</dt>
              <dd>{num(event.usage.input_tokens)}</dd>
              <dt>Tokens out {event.usage_estimated && "(estimated)"}</dt>
              <dd>{num(event.usage.output_tokens)}</dd>
            </dl>
            <PromptPrefix prefix={event.prefix} usage={event.usage} />
          </>
        );
      case "permission_requested":
      case "permission_decided":
        return (
          <>
            <h4>{event.tool_name}</h4>
            <Code value={toolInput(event, events, index)} />
            {event.type === "permission_decided" &&
              event.rule_index !== null && (
                <>
                  <h4>Rule {event.rule_index}</h4>
                  <Code
                    value={definition.permissions.rules[event.rule_index]}
                  />
                </>
              )}
          </>
        );
      case "hook_ran":
        return (
          <>
            <h4>
              Hook {event.hook_index} on {event.tool_name}
            </h4>
            <Code value={definition.tools.hooks[event.hook_index]} />
            {event.result && (
              <>
                <h4>Result after hook</h4>
                <Code value={event.result.content} />
              </>
            )}
          </>
        );
      case "tool_finished":
        return (
          <>
            <h4>{event.tool_name} input</h4>
            <Code value={toolInput(event, events, index)} />
            {event.reused && <p>Reused</p>}
            <h4>Raw result</h4>
            <Code limit={4000} value={event.result.content} />
          </>
        );
      case "tool_result_truncated":
        return (
          <>
            <h4>Shortened result</h4>
            <Code value={event.result.content} />
          </>
        );
      case "tool_routed":
        return (
          <dl>
            <dt>Tool</dt>
            <dd>{event.tool_name}</dd>
            <dt>Kind</dt>
            <dd>{event.kind ?? "Unknown"}</dd>
            <dt>Source</dt>
            <dd>{event.source ?? "None"}</dd>
            <dt>Enabled</dt>
            <dd>{event.known ? "Yes" : "No"}</dd>
          </dl>
        );
      case "loop_checked":
        return (
          <dl>
            <dt>Turn</dt>
            <dd>
              {event.turn} of {definition.loop.max_turns}
            </dd>
            <dt>Tokens used</dt>
            <dd>{num(event.total_tokens)}</dd>
          </dl>
        );
      case "run_started":
        return (
          <>
            <h4>{event.harness_name}</h4>
            <p>{event.question}</p>
            <p>
              {event.history_messages > 0
                ? `${event.history_messages} earlier messages from this conversation`
                : "A new conversation"}
            </p>
          </>
        );
      case "run_finished":
        return (
          <>
            <p>
              {event.answer ||
                event.error ||
                "The run stopped before the model answered."}
            </p>
            {event.cached && <p>Answered from the cache</p>}
            <PlanChecklist steps={event.plan} />
            {event.finish_passed !== null && (
              <p>
                Finish checks: {event.finish_passed ? "passed" : "not passed"}
              </p>
            )}
            {/* A sentence, so it gets its own block: in the grid it squeezed the labels. */}
            {event.spoken && (
              <section className="spoken-form">
                <h4>Spoken as</h4>
                <p>{event.spoken}</p>
              </section>
            )}
            <dl>
              {event.grounded != null && (
                <>
                  <dt>Grounded</dt>
                  <dd>{event.grounded ? "yes" : "no"}</dd>
                </>
              )}
              <dt>Turns</dt>
              <dd>{event.turns}</dd>
              <dt>Tokens in</dt>
              <dd>{num(event.usage.input_tokens)}</dd>
              <dt>Tokens out</dt>
              <dd>{num(event.usage.output_tokens)}</dd>
            </dl>
          </>
        );
      case "model_failed":
        return (
          <>
            <h4>{event.model}</h4>
            <p>{event.error}</p>
            <PromptPrefix prefix={event.prefix} />
          </>
        );
    }
  };
  return (
    <div className="inspector-content">
      {content()}
      <dl className="event-identity">
        {"turn" in event &&
          event.turn !== null &&
          event.type !== "loop_checked" && (
            <>
              <dt>Turn</dt>
              <dd>{event.turn}</dd>
            </>
          )}
        {"tool_use_id" in event && event.tool_use_id && (
          <>
            <dt>Tool call</dt>
            <dd>{event.tool_use_id}</dd>
          </>
        )}
        {(event.type === "run_started" || event.type === "run_finished") && (
          <>
            <dt>Run</dt>
            <dd>{event.run_id}</dd>
          </>
        )}
      </dl>
      <small className="step-timing">
        {event.elapsed_ms} ms elapsed
        {"duration_ms" in event && `, ${event.duration_ms} ms duration`}
      </small>
    </div>
  );
}
