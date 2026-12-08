// Generated from the Python models by `pnpm gen:types`. Do not edit by hand.

export type InstructionPath = string;
export type SkillName = string;
export type HookOutput = LogHook | BlockHook | RedactHook;
export type _Detector = "email" | "secret_key";
export type JsonValue = unknown;
export type ClientMessage = Run | Permission | Stop | Reset;
export type HookInput = LogHookInput | BlockHookInput | RedactHookInput;
export type Event =
  | RunStarted
  | InstructionsLoaded
  | PlanUpdated
  | FinishChecked
  | CacheChecked
  | CacheStored
  | NodeStarted
  | ContextCompacted
  | ContextRetrieved
  | AnswerChecked
  | SpeechHeard
  | SpeechSpoken
  | ContextBuilt
  | ModelCalled
  | ModelFailed
  | ToolRouted
  | PermissionRequested
  | PermissionDecided
  | HookRan
  | ToolResultTruncated
  | ToolFinished
  | LoopChecked
  | RunFinished
  | SubAgentStarted
  | SubAgentEvent
  | SubAgentFinished;
export type MatchKind = "exact" | "semantic";
export type Rejection = "below_threshold" | DetailMismatch;
export type DetailMismatch = "different_numbers" | "different_negation";
export type StoreReason = "stored" | "follow_up" | "not_completed" | "not_grounded" | "used_a_tool" | "too_long";
export type NodeKind =
  | "listen"
  | "cache"
  | "retrieve"
  | "check_answer"
  | "speak"
  | "compaction"
  | "build_context"
  | "call_model"
  | "route_tool"
  | "permission_gate"
  | "hook"
  | "run_tool"
  | "truncate_result"
  | "loop_control";
export type SearchMode = "keyword" | "vector" | "hybrid";
export type SpeechSource = "deepgram" | "browser" | "typed" | "scripted";
export type ContentBlock = TextBlock | ToolUseBlock | ToolResultBlock | ProviderBlock;
export type _ResponseBlock = TextBlock | ToolUseBlock | ProviderBlock;
export type StopReason = "end_turn" | "tool_use" | "max_tokens" | "refusal";
export type ToolKind = "function" | "api" | "mcp" | "skill" | "plan" | "agent";
export type RunStatus =
  | "completed"
  | "max_output_tokens"
  | "refused"
  | "max_turns"
  | "token_budget"
  | "unknown_tool"
  | "model_error"
  | "unclear_speech";
export type ChildEvent =
  | RunStarted
  | InstructionsLoaded
  | PlanUpdated
  | FinishChecked
  | CacheChecked
  | CacheStored
  | NodeStarted
  | ContextCompacted
  | ContextRetrieved
  | AnswerChecked
  | SpeechHeard
  | SpeechSpoken
  | ContextBuilt
  | ModelCalled
  | ModelFailed
  | ToolRouted
  | PermissionRequested
  | PermissionDecided
  | HookRan
  | ToolResultTruncated
  | ToolFinished
  | LoopChecked
  | RunFinished;
export type ServerMessage = Hello | ResetDone | EventMessage | RunEnded | ErrorMessage;
export type Outcome = "finished" | "stopped" | "timed_out" | "failed";
export type ErrorCode =
  | "invalid_message"
  | "message_too_large"
  | "busy"
  | "no_run"
  | "unknown_scenario"
  | "live_unavailable"
  | "conversation_full"
  | "live_limit"
  | "run_limit"
  | "rate_limited"
  | "no_pending_permission"
  | "run_too_large"
  | "session_expired"
  | "idle"
  | "internal";

export interface SharedTypes {
  ApiError: ApiError;
  Catalog: Catalog;
  ClientEnvelope: ClientEnvelope;
  DefinitionCheck: DefinitionCheck;
  ExportRequest: ExportRequest;
  ExportResponse: ExportResponse;
  Recording: Recording;
  ServerEnvelope: ServerEnvelope;
  Transcript: Transcript;
}
/**
 * A refusal from an HTTP endpoint, with a sentence that can be shown as it is.
 */
export interface ApiError {
  code: string;
  message: string;
}
/**
 * Everything the app offers before a visitor builds anything of their own.
 */
export interface Catalog {
  presets: HarnessDefinition[];
  scenarios: ScenarioSummary[];
  skills: SkillSummary[];
  tools: ToolSpec[];
}
/**
 * Versioned description of a harness and its behavior.
 */
export interface HarnessDefinition {
  cache: AnswerCacheConfig;
  context: ContextConfig;
  description: string;
  finish: FinishConfig;
  id: string;
  loop: LoopConfig;
  model: ModelConfig;
  name: string;
  permissions: PermissionsConfig;
  plan: PlanConfig;
  retrieval: RetrievalConfig;
  schema_version: 1;
  skills: SkillsConfig;
  sub_agents: SubAgentsConfig;
  tools: ToolsConfig;
  voice: VoiceConfig;
}
/**
 * Matching, expiry and admission policy for reusable answers.
 */
export interface AnswerCacheConfig {
  enabled: boolean;
  guard_details: boolean;
  match: "exact" | "semantic";
  min_similarity: number;
  store_tool_answers: boolean;
  ttl_seconds: number;
}
/**
 * Instructions supplied with every model request.
 */
export interface ContextConfig {
  compaction: CompactionConfig;
  /**
   * @maxItems 5
   */
  instruction_files:
    | []
    | [InstructionPath]
    | [InstructionPath, InstructionPath]
    | [InstructionPath, InstructionPath, InstructionPath]
    | [InstructionPath, InstructionPath, InstructionPath, InstructionPath]
    | [InstructionPath, InstructionPath, InstructionPath, InstructionPath, InstructionPath];
  system_prompt: string;
  truncation: TruncationConfig;
}
/**
 * When to compact history and how much of the conversation to keep.
 */
export interface CompactionConfig {
  enabled: boolean;
  keep_last_messages: number;
  keep_question: boolean;
  trigger_tokens: number;
}
/**
 * Maximum tool result prefix retained before adding an omission marker.
 */
export interface TruncationConfig {
  enabled: boolean;
  keep: "head" | "head_and_tail";
  max_result_chars: number;
}
export interface FinishConfig {
  max_send_backs: number;
  require_plan_done: boolean;
  /**
   * @maxItems 5
   */
  require_tools:
    | []
    | [string]
    | [string, string]
    | [string, string, string]
    | [string, string, string, string]
    | [string, string, string, string, string];
}
/**
 * Run-wide limits checked after a tool turn.
 */
export interface LoopConfig {
  max_turns: number;
  token_budget: number | null;
}
/**
 * Model selection and per-call output limit.
 */
export interface ModelConfig {
  adapter: "scripted" | "hosted" | "own_key";
  cache_prompt: boolean;
  max_output_tokens: number;
}
/**
 * Default policy for calls to enabled tools.
 */
export interface PermissionsConfig {
  default: "allow" | "ask" | "deny";
  /**
   * @maxItems 50
   */
  rules: PermissionRule[];
}
/**
 * A decision for calls matching a tool and optional input pattern.
 */
export interface PermissionRule {
  decision: "allow" | "ask" | "deny";
  field: string | null;
  pattern: string | null;
  tool: string;
}
export interface PlanConfig {
  enabled: boolean;
  max_steps: number;
}
/**
 * Search and citation policy for the current question.
 */
export interface RetrievalConfig {
  enabled: boolean;
  keep: number;
  min_score: number;
  mode: "keyword" | "vector" | "hybrid";
  on_ungrounded: "flag" | "retry";
  require_citations: boolean;
  rerank: boolean;
  rewrite: boolean;
  top_k: number;
}
/**
 * Ordered selection of registered skills to advertise.
 */
export interface SkillsConfig {
  /**
   * @maxItems 20
   */
  enabled:
    | []
    | [SkillName]
    | [SkillName, SkillName]
    | [SkillName, SkillName, SkillName]
    | [SkillName, SkillName, SkillName, SkillName]
    | [SkillName, SkillName, SkillName, SkillName, SkillName]
    | [SkillName, SkillName, SkillName, SkillName, SkillName, SkillName]
    | [SkillName, SkillName, SkillName, SkillName, SkillName, SkillName, SkillName]
    | [SkillName, SkillName, SkillName, SkillName, SkillName, SkillName, SkillName, SkillName]
    | [SkillName, SkillName, SkillName, SkillName, SkillName, SkillName, SkillName, SkillName, SkillName]
    | [SkillName, SkillName, SkillName, SkillName, SkillName, SkillName, SkillName, SkillName, SkillName, SkillName]
    | [
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName
      ]
    | [
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName
      ]
    | [
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName
      ]
    | [
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName
      ]
    | [
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName
      ]
    | [
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName
      ]
    | [
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName
      ]
    | [
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName
      ]
    | [
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName
      ]
    | [
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName
      ];
}
export interface SubAgentsConfig {
  max_runs: number;
  /**
   * @maxItems 5
   */
  offered:
    | []
    | [SubAgent]
    | [SubAgent, SubAgent]
    | [SubAgent, SubAgent, SubAgent]
    | [SubAgent, SubAgent, SubAgent, SubAgent]
    | [SubAgent, SubAgent, SubAgent, SubAgent, SubAgent];
}
/**
 * One isolated task worker and its allowed tools.
 */
export interface SubAgent {
  description: string;
  max_turns: number;
  name: string;
  system_prompt: string;
  /**
   * @maxItems 30
   */
  tools: string[];
}
/**
 * Ordered tool selection and handling of unknown tool calls.
 */
export interface ToolsConfig {
  /**
   * @maxItems 50
   */
  enabled: string[];
  /**
   * @maxItems 20
   */
  hooks:
    | []
    | [HookOutput]
    | [HookOutput, HookOutput]
    | [HookOutput, HookOutput, HookOutput]
    | [HookOutput, HookOutput, HookOutput, HookOutput]
    | [HookOutput, HookOutput, HookOutput, HookOutput, HookOutput]
    | [HookOutput, HookOutput, HookOutput, HookOutput, HookOutput, HookOutput]
    | [HookOutput, HookOutput, HookOutput, HookOutput, HookOutput, HookOutput, HookOutput]
    | [HookOutput, HookOutput, HookOutput, HookOutput, HookOutput, HookOutput, HookOutput, HookOutput]
    | [HookOutput, HookOutput, HookOutput, HookOutput, HookOutput, HookOutput, HookOutput, HookOutput, HookOutput]
    | [
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput
      ]
    | [
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput
      ]
    | [
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput
      ]
    | [
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput
      ]
    | [
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput
      ]
    | [
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput
      ]
    | [
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput
      ]
    | [
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput
      ]
    | [
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput
      ]
    | [
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput
      ]
    | [
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput,
        HookOutput
      ];
  on_unknown_tool: "error_result" | "stop";
  reuse_results: boolean;
}
/**
 * Emit a message before or after a matching tool runs.
 */
export interface LogHook {
  message: string;
  tool: string;
  type: "log";
  when: "before_tool" | "after_tool";
}
/**
 * Prevent a tool call whose input matches the glob.
 */
export interface BlockHook {
  field: string | null;
  message: string;
  pattern: string;
  tool: string;
  type: "block";
}
/**
 * Replace literal terms and detected values in a tool result.
 */
export interface RedactHook {
  detect: _Detector[];
  replacement: string;
  /**
   * @maxItems 50
   */
  terms: string[];
  tool: string;
  type: "redact";
}
/**
 * Confidence threshold and limits for a spoken reply.
 */
export interface VoiceConfig {
  enabled: boolean;
  filler: string;
  max_spoken_chars: number;
  min_confidence: number;
}
/**
 * A scripted question a visitor can run, without its script.
 */
export interface ScenarioSummary {
  id: string;
  preset_id: string;
  question: string;
  shows: string[];
  spoken: boolean;
  title: string;
}
/**
 * The skill index entry visible before running a harness.
 */
export interface SkillSummary {
  description: string;
  name: string;
}
/**
 * The tool description and JSON Schema offered to a model.
 */
export interface ToolSpec {
  description: string;
  input_schema: {
    [k: string]: JsonValue;
  };
  kind: "function" | "api" | "mcp" | "skill" | "plan" | "agent";
  name: string;
  read_only: boolean;
  source: string | null;
}
/**
 * Carries the union of messages a page may send over the session connection.
 */
export interface ClientEnvelope {
  message: ClientMessage;
}
/**
 * Run a harness on a scripted example or a visitor's question.
 */
export interface Run {
  definition: HarnessDefinitionInput;
  heard?: LiveHeard | null;
  mode: "scripted" | "live";
  question?: string | null;
  scenario_id?: string | null;
  type?: "run";
}
/**
 * Versioned description of a harness and its behavior.
 */
export interface HarnessDefinitionInput {
  cache?: AnswerCacheConfigInput;
  context?: ContextConfigInput;
  description?: string;
  finish?: FinishConfigInput;
  id: string;
  loop?: LoopConfigInput;
  model?: ModelConfigInput;
  name: string;
  permissions?: PermissionsConfigInput;
  plan?: PlanConfigInput;
  retrieval?: RetrievalConfigInput;
  schema_version?: 1;
  skills?: SkillsConfigInput;
  sub_agents?: SubAgentsConfigInput;
  tools?: ToolsConfigInput;
  voice?: VoiceConfigInput;
}
/**
 * Matching, expiry and admission policy for reusable answers.
 */
export interface AnswerCacheConfigInput {
  enabled?: boolean;
  guard_details?: boolean;
  match?: "exact" | "semantic";
  min_similarity?: number;
  store_tool_answers?: boolean;
  ttl_seconds?: number;
}
/**
 * Instructions supplied with every model request.
 */
export interface ContextConfigInput {
  compaction?: CompactionConfigInput;
  /**
   * @maxItems 5
   */
  instruction_files?:
    | []
    | [InstructionPath]
    | [InstructionPath, InstructionPath]
    | [InstructionPath, InstructionPath, InstructionPath]
    | [InstructionPath, InstructionPath, InstructionPath, InstructionPath]
    | [InstructionPath, InstructionPath, InstructionPath, InstructionPath, InstructionPath];
  system_prompt?: string;
  truncation?: TruncationConfigInput;
}
/**
 * When to compact history and how much of the conversation to keep.
 */
export interface CompactionConfigInput {
  enabled?: boolean;
  keep_last_messages?: number;
  keep_question?: boolean;
  trigger_tokens?: number;
}
/**
 * Maximum tool result prefix retained before adding an omission marker.
 */
export interface TruncationConfigInput {
  enabled?: boolean;
  keep?: "head" | "head_and_tail";
  max_result_chars?: number;
}
export interface FinishConfigInput {
  max_send_backs?: number;
  require_plan_done?: boolean;
  /**
   * @maxItems 5
   */
  require_tools?:
    | []
    | [string]
    | [string, string]
    | [string, string, string]
    | [string, string, string, string]
    | [string, string, string, string, string];
}
/**
 * Run-wide limits checked after a tool turn.
 */
export interface LoopConfigInput {
  max_turns?: number;
  token_budget?: number | null;
}
/**
 * Model selection and per-call output limit.
 */
export interface ModelConfigInput {
  adapter?: "scripted" | "hosted" | "own_key";
  cache_prompt?: boolean;
  max_output_tokens?: number;
}
/**
 * Default policy for calls to enabled tools.
 */
export interface PermissionsConfigInput {
  default?: "allow" | "ask" | "deny";
  /**
   * @maxItems 50
   */
  rules?: PermissionRuleInput[];
}
/**
 * A decision for calls matching a tool and optional input pattern.
 */
export interface PermissionRuleInput {
  decision: "allow" | "ask" | "deny";
  field?: string | null;
  pattern?: string | null;
  tool?: string;
}
export interface PlanConfigInput {
  enabled?: boolean;
  max_steps?: number;
}
/**
 * Search and citation policy for the current question.
 */
export interface RetrievalConfigInput {
  enabled?: boolean;
  keep?: number;
  min_score?: number;
  mode?: "keyword" | "vector" | "hybrid";
  on_ungrounded?: "flag" | "retry";
  require_citations?: boolean;
  rerank?: boolean;
  rewrite?: boolean;
  top_k?: number;
}
/**
 * Ordered selection of registered skills to advertise.
 */
export interface SkillsConfigInput {
  /**
   * @maxItems 20
   */
  enabled?:
    | []
    | [SkillName]
    | [SkillName, SkillName]
    | [SkillName, SkillName, SkillName]
    | [SkillName, SkillName, SkillName, SkillName]
    | [SkillName, SkillName, SkillName, SkillName, SkillName]
    | [SkillName, SkillName, SkillName, SkillName, SkillName, SkillName]
    | [SkillName, SkillName, SkillName, SkillName, SkillName, SkillName, SkillName]
    | [SkillName, SkillName, SkillName, SkillName, SkillName, SkillName, SkillName, SkillName]
    | [SkillName, SkillName, SkillName, SkillName, SkillName, SkillName, SkillName, SkillName, SkillName]
    | [SkillName, SkillName, SkillName, SkillName, SkillName, SkillName, SkillName, SkillName, SkillName, SkillName]
    | [
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName
      ]
    | [
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName
      ]
    | [
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName
      ]
    | [
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName
      ]
    | [
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName
      ]
    | [
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName
      ]
    | [
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName
      ]
    | [
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName
      ]
    | [
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName
      ]
    | [
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName,
        SkillName
      ];
}
export interface SubAgentsConfigInput {
  max_runs?: number;
  /**
   * @maxItems 5
   */
  offered?:
    | []
    | [SubAgentInput]
    | [SubAgentInput, SubAgentInput]
    | [SubAgentInput, SubAgentInput, SubAgentInput]
    | [SubAgentInput, SubAgentInput, SubAgentInput, SubAgentInput]
    | [SubAgentInput, SubAgentInput, SubAgentInput, SubAgentInput, SubAgentInput];
}
/**
 * One isolated task worker and its allowed tools.
 */
export interface SubAgentInput {
  description: string;
  max_turns?: number;
  name: string;
  system_prompt?: string;
  /**
   * @maxItems 30
   */
  tools: string[];
}
/**
 * Ordered tool selection and handling of unknown tool calls.
 */
export interface ToolsConfigInput {
  /**
   * @maxItems 50
   */
  enabled?: string[];
  /**
   * @maxItems 20
   */
  hooks?:
    | []
    | [HookInput]
    | [HookInput, HookInput]
    | [HookInput, HookInput, HookInput]
    | [HookInput, HookInput, HookInput, HookInput]
    | [HookInput, HookInput, HookInput, HookInput, HookInput]
    | [HookInput, HookInput, HookInput, HookInput, HookInput, HookInput]
    | [HookInput, HookInput, HookInput, HookInput, HookInput, HookInput, HookInput]
    | [HookInput, HookInput, HookInput, HookInput, HookInput, HookInput, HookInput, HookInput]
    | [HookInput, HookInput, HookInput, HookInput, HookInput, HookInput, HookInput, HookInput, HookInput]
    | [HookInput, HookInput, HookInput, HookInput, HookInput, HookInput, HookInput, HookInput, HookInput, HookInput]
    | [
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput
      ]
    | [
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput
      ]
    | [
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput
      ]
    | [
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput
      ]
    | [
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput
      ]
    | [
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput
      ]
    | [
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput
      ]
    | [
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput
      ]
    | [
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput
      ]
    | [
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput,
        HookInput
      ];
  on_unknown_tool?: "error_result" | "stop";
  reuse_results?: boolean;
}
/**
 * Emit a message before or after a matching tool runs.
 */
export interface LogHookInput {
  message?: string;
  tool?: string;
  type?: "log";
  when: "before_tool" | "after_tool";
}
/**
 * Prevent a tool call whose input matches the glob.
 */
export interface BlockHookInput {
  field?: string | null;
  message?: string;
  pattern: string;
  tool?: string;
  type?: "block";
}
/**
 * Replace literal terms and detected values in a tool result.
 */
export interface RedactHookInput {
  detect?: _Detector[];
  replacement?: string;
  /**
   * @maxItems 50
   */
  terms?: string[];
  tool?: string;
  type?: "redact";
}
/**
 * Confidence threshold and limits for a spoken reply.
 */
export interface VoiceConfigInput {
  enabled?: boolean;
  filler?: string;
  max_spoken_chars?: number;
  min_confidence?: number;
}
export interface LiveHeard {
  confidence: number;
  duration_ms: number;
  source: "deepgram" | "browser" | "typed";
}
/**
 * Answer one outstanding permission request.
 */
export interface Permission {
  allow: boolean;
  tool_use_id: string;
  type?: "permission";
}
/**
 * Cancel the current run.
 */
export interface Stop {
  type?: "stop";
}
/**
 * Start a fresh live conversation.
 */
export interface Reset {
  type?: "reset";
}
/**
 * Whether a harness definition can be run, and why not.
 */
export interface DefinitionCheck {
  /**
   * @maxItems 50
   */
  problems: DefinitionProblem[];
  valid: boolean;
}
/**
 * One thing wrong with a harness definition, and where.
 */
export interface DefinitionProblem {
  message: string;
  path: string;
}
/**
 * A harness definition and the form to export it in.
 */
export interface ExportRequest {
  definition: HarnessDefinitionInput;
  format: "json" | "python" | "markdown";
}
/**
 * An exported harness as text, with a suggested file name.
 */
export interface ExportResponse {
  content: string;
  filename: string;
  format: "json" | "python" | "markdown";
  media_type: string;
}
/**
 * Versioned initial conditions and observed events for a run.
 */
export interface Recording {
  definition: HarnessDefinition;
  events: Event[];
  format_version: 1;
  heard: Heard | null;
  history: Message[];
  /**
   * @maxItems 5
   */
  instructions:
    | []
    | [LoadedInstruction]
    | [LoadedInstruction, LoadedInstruction]
    | [LoadedInstruction, LoadedInstruction, LoadedInstruction]
    | [LoadedInstruction, LoadedInstruction, LoadedInstruction, LoadedInstruction]
    | [LoadedInstruction, LoadedInstruction, LoadedInstruction, LoadedInstruction, LoadedInstruction];
  question: string;
  retrieval: RetrievalResult | null;
  /**
   * @maxItems 20
   */
  skills:
    | []
    | [Skill]
    | [Skill, Skill]
    | [Skill, Skill, Skill]
    | [Skill, Skill, Skill, Skill]
    | [Skill, Skill, Skill, Skill, Skill]
    | [Skill, Skill, Skill, Skill, Skill, Skill]
    | [Skill, Skill, Skill, Skill, Skill, Skill, Skill]
    | [Skill, Skill, Skill, Skill, Skill, Skill, Skill, Skill]
    | [Skill, Skill, Skill, Skill, Skill, Skill, Skill, Skill, Skill]
    | [Skill, Skill, Skill, Skill, Skill, Skill, Skill, Skill, Skill, Skill]
    | [Skill, Skill, Skill, Skill, Skill, Skill, Skill, Skill, Skill, Skill, Skill]
    | [Skill, Skill, Skill, Skill, Skill, Skill, Skill, Skill, Skill, Skill, Skill, Skill]
    | [Skill, Skill, Skill, Skill, Skill, Skill, Skill, Skill, Skill, Skill, Skill, Skill, Skill]
    | [Skill, Skill, Skill, Skill, Skill, Skill, Skill, Skill, Skill, Skill, Skill, Skill, Skill, Skill]
    | [Skill, Skill, Skill, Skill, Skill, Skill, Skill, Skill, Skill, Skill, Skill, Skill, Skill, Skill, Skill]
    | [Skill, Skill, Skill, Skill, Skill, Skill, Skill, Skill, Skill, Skill, Skill, Skill, Skill, Skill, Skill, Skill]
    | [
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill
      ]
    | [
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill
      ]
    | [
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill
      ]
    | [
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill,
        Skill
      ];
}
/**
 * Identify the harness and the question that began this run.
 */
export interface RunStarted {
  elapsed_ms: number;
  harness_id: string;
  harness_name: string;
  history_messages: number;
  question: string;
  run_id: string;
  seq: number;
  type: "run_started";
}
export interface InstructionsLoaded {
  elapsed_ms: number;
  files: InstructionFile[];
  run_id: string;
  seq: number;
  type: "instructions_loaded";
}
export interface InstructionFile {
  characters: number;
  found: boolean;
  path: InstructionPath;
  truncated: boolean;
}
export interface PlanUpdated {
  elapsed_ms: number;
  run_id: string;
  seq: number;
  steps: PlanStep[];
  tool_use_id: string;
  turn: number;
  type: "plan_updated";
}
export interface PlanStep {
  status: "pending" | "in_progress" | "completed";
  step: string;
}
export interface FinishChecked {
  action: "accepted" | "sent_back" | "flagged";
  duration_ms: number;
  elapsed_ms: number;
  missing_tools: string[];
  passed: boolean;
  run_id: string;
  seq: number;
  turn: number;
  type: "finish_checked";
  unfinished_steps: string[];
}
export interface CacheChecked {
  age_seconds: number | null;
  duration_ms: number;
  elapsed_ms: number;
  hit: boolean;
  kind: MatchKind | null;
  matched_question: string | null;
  rejected: Rejection | null;
  run_id: string;
  semantic_available: boolean;
  seq: number;
  similarity: number | null;
  skipped: "follow_up" | null;
  type: "cache_checked";
}
export interface CacheStored {
  duration_ms: number;
  elapsed_ms: number;
  reason: StoreReason;
  run_id: string;
  seq: number;
  stored: boolean;
  type: "cache_stored";
}
/**
 * Mark the start of one node's work.
 */
export interface NodeStarted {
  elapsed_ms: number;
  node: NodeKind;
  run_id: string;
  seq: number;
  tool_use_id: string | null;
  turn: number;
  type: "node_started";
}
/**
 * Report the prefix replaced and the context estimates on each side of the cut.
 */
export interface ContextCompacted {
  duration_ms: number;
  elapsed_ms: number;
  kept_question: boolean;
  removed_messages: number;
  run_id: string;
  seq: number;
  tokens_after: ContextTokens;
  tokens_before: ContextTokens;
  turn: number;
  type: "context_compacted";
}
/**
 * Token estimates for each part of a model request.
 */
export interface ContextTokens {
  history: number;
  system: number;
  tools: number;
}
export interface ContextRetrieved {
  candidates: number;
  dropped: number;
  duration_ms: number;
  elapsed_ms: number;
  embedder: string | null;
  mode_used: SearchMode;
  /**
   * @maxItems 20
   */
  passages:
    | []
    | [RetrievedPassage]
    | [RetrievedPassage, RetrievedPassage]
    | [RetrievedPassage, RetrievedPassage, RetrievedPassage]
    | [RetrievedPassage, RetrievedPassage, RetrievedPassage, RetrievedPassage]
    | [RetrievedPassage, RetrievedPassage, RetrievedPassage, RetrievedPassage, RetrievedPassage]
    | [RetrievedPassage, RetrievedPassage, RetrievedPassage, RetrievedPassage, RetrievedPassage, RetrievedPassage]
    | [
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage
      ]
    | [
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage
      ]
    | [
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage
      ]
    | [
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage
      ]
    | [
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage
      ]
    | [
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage
      ]
    | [
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage
      ]
    | [
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage
      ]
    | [
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage
      ]
    | [
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage
      ]
    | [
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage
      ]
    | [
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage
      ]
    | [
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage
      ]
    | [
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage
      ];
  queries: string[];
  run_id: string;
  seq: number;
  tokens: number;
  type: "context_retrieved";
}
export interface RetrievedPassage {
  id: string;
  keyword_rank: number | null;
  number: number;
  score: number;
  source: string;
  text: string;
  vector_rank: number | null;
}
export interface AnswerChecked {
  action: "accepted" | "retry" | "flagged";
  citations: number[];
  duration_ms: number;
  elapsed_ms: number;
  grounded: boolean;
  run_id: string;
  seq: number;
  turn: number;
  type: "answer_checked";
  unknown: number[];
}
export interface SpeechHeard {
  confidence: number;
  duration_ms: number;
  elapsed_ms: number;
  run_id: string;
  seq: number;
  source: SpeechSource;
  transcript: string;
  type: "speech_heard";
  understood: boolean;
}
export interface SpeechSpoken {
  elapsed_ms: number;
  estimated_ms: number;
  kind: "filler" | "answer";
  run_id: string;
  seq: number;
  text: string;
  turn: number | null;
  type: "speech_spoken";
}
/**
 * Snapshot the context about to be offered to the model.
 */
export interface ContextBuilt {
  duration_ms: number;
  elapsed_ms: number;
  messages: Message[];
  run_id: string;
  seq: number;
  system_prompt: string;
  tokens: ContextTokens;
  tools: ToolSpec[];
  turn: number;
  type: "context_built";
}
/**
 * An ordered set of content blocks from one participant.
 */
export interface Message {
  content: ContentBlock[];
  role: "user" | "assistant";
}
/**
 * Plain conversation text.
 */
export interface TextBlock {
  text: string;
  type: "text";
}
/**
 * A model's request to call a named tool.
 */
export interface ToolUseBlock {
  id: string;
  input: {
    [k: string]: JsonValue;
  };
  name: string;
  type: "tool_use";
}
/**
 * The result of one tool use, linked by ID.
 */
export interface ToolResultBlock {
  content: string;
  is_error: boolean;
  tool_use_id: string;
  type: "tool_result";
}
/**
 * Opaque provider data carried through the conversation.
 */
export interface ProviderBlock {
  data: {
    [k: string]: JsonValue;
  };
  provider: string;
  type: "provider";
}
/**
 * Record an adapter response and the usage charged for this call.
 */
export interface ModelCalled {
  duration_ms: number;
  elapsed_ms: number;
  model: string;
  prefix: PrefixReport;
  response: ModelResponse;
  run_id: string;
  seq: number;
  turn: number;
  type: "model_called";
  usage: Usage;
  usage_estimated: boolean;
}
/**
 * Estimated model-visible tokens shared with the previous request in this run.
 */
export interface PrefixReport {
  broken_by: ("tools" | "system" | "history") | null;
  reused_tokens: number;
  total_tokens: number;
}
/**
 * Assistant content, the reason generation ended, and optional measured usage.
 */
export interface ModelResponse {
  content: _ResponseBlock[];
  stop_reason: StopReason;
  usage: Usage | null;
}
/**
 * Input, output and cache token counts for model calls.
 */
export interface Usage {
  cache_creation_input_tokens: number;
  cache_read_input_tokens: number;
  input_tokens: number;
  output_tokens: number;
}
/**
 * Record an adapter exception ending the run.
 */
export interface ModelFailed {
  duration_ms: number;
  elapsed_ms: number;
  error: string;
  model: string;
  prefix: PrefixReport;
  run_id: string;
  seq: number;
  turn: number;
  type: "model_failed";
}
/**
 * Identify whether a requested tool is registered and enabled.
 */
export interface ToolRouted {
  duration_ms: number;
  elapsed_ms: number;
  kind: ToolKind | null;
  known: boolean;
  run_id: string;
  seq: number;
  source: string | null;
  tool_name: string;
  tool_use_id: string;
  turn: number;
  type: "tool_routed";
}
/**
 * Expose the call awaiting a resolver's decision.
 */
export interface PermissionRequested {
  elapsed_ms: number;
  input: {
    [k: string]: JsonValue;
  };
  run_id: string;
  seq: number;
  tool_name: string;
  tool_use_id: string;
  turn: number;
  type: "permission_requested";
}
/**
 * Record the permission decision and who supplied it.
 */
export interface PermissionDecided {
  decision: "allow" | "deny";
  duration_ms: number;
  elapsed_ms: number;
  rule_index: number | null;
  run_id: string;
  seq: number;
  source: "default" | "rule" | "user" | "no_resolver";
  tool_name: string;
  tool_use_id: string;
  turn: number;
  type: "permission_decided";
}
/**
 * Identify a hook and its effect on the call or result.
 */
export interface HookRan {
  duration_ms: number;
  elapsed_ms: number;
  hook_index: number;
  hook_type: "log" | "block" | "redact";
  message: string;
  outcome: "logged" | "passed" | "blocked" | "redacted" | "unchanged" | "failed";
  replacements: number;
  result: ToolResultBlock | null;
  run_id: string;
  seq: number;
  tool_name: string;
  tool_use_id: string;
  turn: number;
  type: "hook_ran";
  when: "before_tool" | "after_tool";
}
/**
 * Report the visible prefix length and the result sent on to the model.
 */
export interface ToolResultTruncated {
  duration_ms: number;
  elapsed_ms: number;
  kept_chars: number;
  original_chars: number;
  result: ToolResultBlock;
  run_id: string;
  seq: number;
  tool_name: string;
  tool_use_id: string;
  turn: number;
  type: "tool_result_truncated";
}
/**
 * Record the raw tool result before after-hooks and truncation.
 */
export interface ToolFinished {
  duration_ms: number;
  elapsed_ms: number;
  result: ToolResultBlock;
  reused: boolean;
  run_id: string;
  seq: number;
  tool_name: string;
  tool_use_id: string;
  turn: number;
  type: "tool_finished";
}
/**
 * Explain why the loop will continue or finish.
 */
export interface LoopChecked {
  decision: "continue" | "stop";
  duration_ms: number;
  elapsed_ms: number;
  reason: RunStatus | null;
  run_id: string;
  seq: number;
  total_tokens: number;
  turn: number;
  type: "loop_checked";
}
/**
 * Report the final outcome and cumulative usage.
 */
export interface RunFinished {
  answer: string;
  cached: boolean;
  duration_ms: number;
  elapsed_ms: number;
  error: string | null;
  finish_passed: boolean | null;
  grounded: boolean | null;
  plan: PlanStep[];
  run_id: string;
  seq: number;
  spoken: string | null;
  status: RunStatus;
  turns: number;
  type: "run_finished";
  usage: Usage;
}
export interface SubAgentStarted {
  agent: string;
  definition: HarnessDefinition;
  elapsed_ms: number;
  run_id: string;
  seq: number;
  task: string;
  tool_use_id: string;
  turn: number;
  type: "agent_started";
}
export interface SubAgentEvent {
  agent: string;
  elapsed_ms: number;
  event: ChildEvent;
  run_id: string;
  seq: number;
  tool_use_id: string;
  turn: number;
  type: "agent_event";
}
export interface SubAgentFinished {
  agent: string;
  answer_chars: number;
  changed: boolean;
  duration_ms: number;
  elapsed_ms: number;
  peak_context_tokens: number;
  run_id: string;
  seq: number;
  status: RunStatus;
  tool_use_id: string;
  turn: number;
  turns: number;
  type: "agent_finished";
  usage: Usage;
}
export interface Heard {
  confidence: number;
  duration_ms: number;
  source: SpeechSource;
}
/**
 * Keep the visible prefix and original size so replay never needs the omitted text.
 */
export interface LoadedInstruction {
  characters: number;
  path: InstructionPath;
  text: string | null;
}
export interface RetrievalResult {
  candidates: number;
  dropped: number;
  embedder: string | null;
  mode_used: SearchMode;
  /**
   * @maxItems 20
   */
  passages:
    | []
    | [RetrievedPassage]
    | [RetrievedPassage, RetrievedPassage]
    | [RetrievedPassage, RetrievedPassage, RetrievedPassage]
    | [RetrievedPassage, RetrievedPassage, RetrievedPassage, RetrievedPassage]
    | [RetrievedPassage, RetrievedPassage, RetrievedPassage, RetrievedPassage, RetrievedPassage]
    | [RetrievedPassage, RetrievedPassage, RetrievedPassage, RetrievedPassage, RetrievedPassage, RetrievedPassage]
    | [
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage
      ]
    | [
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage
      ]
    | [
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage
      ]
    | [
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage
      ]
    | [
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage
      ]
    | [
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage
      ]
    | [
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage
      ]
    | [
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage
      ]
    | [
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage
      ]
    | [
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage
      ]
    | [
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage
      ]
    | [
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage
      ]
    | [
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage
      ]
    | [
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage,
        RetrievedPassage
      ];
}
/**
 * Instructions registered by the application and read on demand.
 */
export interface Skill {
  description: string;
  instructions: string;
  name: SkillName;
}
/**
 * Carries the union of messages the server sends over the session connection.
 */
export interface ServerEnvelope {
  message: ServerMessage;
}
/**
 * Identify the session and advertise its limits.
 */
export interface Hello {
  embeddings: "openai" | "local";
  live_available: boolean;
  live_model: string | null;
  max_message_bytes: number;
  permission_seconds: number;
  runs_left: number;
  session_id: string;
  speech_available: boolean;
  type: "hello";
}
/**
 * Confirm the live conversation has been cleared.
 */
export interface ResetDone {
  type: "reset_done";
}
/**
 * Carry one event from the harness stream.
 */
export interface EventMessage {
  event: Event;
  type: "event";
}
/**
 * Report the last run's outcome and remaining session allowance.
 */
export interface RunEnded {
  history_messages: number;
  outcome: Outcome;
  run_id: string | null;
  runs_left: number;
  type: "run_ended";
}
/**
 * Explain a refusal or failure and whether the session is closing.
 */
export interface ErrorMessage {
  code: ErrorCode;
  fatal: boolean;
  message: string;
  type: "error";
}
/**
 * What speech-to-text heard in one recording.
 */
export interface Transcript {
  confidence: number;
  duration_ms: number;
  transcript: string;
}

/** Any event a harness run can emit. */
export type HarnessEvent = Recording["events"][number];
