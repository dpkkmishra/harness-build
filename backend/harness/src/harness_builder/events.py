"""The ordered, discriminated event stream emitted by a harness."""

from typing import Annotated, Literal

from pydantic import Field, JsonValue, TypeAdapter

from ._model import Model
from .cache import MAX_QUESTION, MatchKind, Rejection
from .definition import HarnessDefinition
from .instructions import InstructionFile
from .messages import Message, ModelResponse, ToolResultBlock, Usage
from .plan import PlanStep
from .retrieval import RetrievedPassage, SearchMode
from .tokens import ContextTokens, PrefixReport
from .tools import ToolKind, ToolSpec
from .voice import SpeechSource

type NodeKind = Literal[
    "listen",
    "cache",
    "retrieve",
    "check_answer",
    "speak",
    "compaction",
    "build_context",
    "call_model",
    "route_tool",
    "permission_gate",
    "hook",
    "run_tool",
    "truncate_result",
    "loop_control",
]
type RunStatus = Literal[
    "completed",
    "max_output_tokens",
    "refused",
    "max_turns",
    "token_budget",
    "unknown_tool",
    "model_error",
    "unclear_speech",
]


class _Event(Model):
    type: str
    run_id: str
    seq: int
    elapsed_ms: int


class RunStarted(_Event):
    """Identify the harness and the question that began this run."""

    type: Literal["run_started"] = "run_started"
    harness_id: str
    harness_name: str
    question: str
    history_messages: int


class InstructionsLoaded(_Event):
    type: Literal["instructions_loaded"] = "instructions_loaded"
    files: list[InstructionFile]


class PlanUpdated(_Event):
    type: Literal["plan_updated"] = "plan_updated"
    turn: int
    tool_use_id: str
    steps: list[PlanStep]


class FinishChecked(_Event):
    type: Literal["finish_checked"] = "finish_checked"
    turn: int
    passed: bool
    unfinished_steps: list[str]
    missing_tools: list[str]
    action: Literal["accepted", "sent_back", "flagged"]
    duration_ms: int

    def feedback(self) -> str:
        lines = (
            [f"You have not finished: {', '.join(self.unfinished_steps)}."]
            if self.unfinished_steps
            else []
        )
        lines.extend(
            f"Run {name} and make sure it passes before you finish." for name in self.missing_tools
        )
        return " ".join(lines)


class NodeStarted(_Event):
    """Mark the start of one node's work."""

    type: Literal["node_started"] = "node_started"
    node: NodeKind
    turn: int
    tool_use_id: str | None = None


class SpeechHeard(_Event):
    type: Literal["speech_heard"] = "speech_heard"
    transcript: str
    confidence: float
    duration_ms: int
    source: SpeechSource
    understood: bool


class CacheChecked(_Event):
    type: Literal["cache_checked"] = "cache_checked"
    skipped: Literal["follow_up"] | None
    hit: bool
    kind: MatchKind | None
    matched_question: str | None = Field(max_length=MAX_QUESTION)
    similarity: float | None
    age_seconds: float | None
    rejected: Rejection | None
    semantic_available: bool
    duration_ms: int


type StoreReason = Literal[
    "stored", "follow_up", "not_completed", "not_grounded", "used_a_tool", "too_long"
]


class CacheStored(_Event):
    type: Literal["cache_stored"] = "cache_stored"
    stored: bool
    reason: StoreReason
    duration_ms: int


class ContextRetrieved(_Event):
    type: Literal["context_retrieved"] = "context_retrieved"
    queries: list[str]
    mode_used: SearchMode
    embedder: str | None
    candidates: int
    dropped: int
    passages: list[RetrievedPassage] = Field(max_length=20)
    tokens: int
    duration_ms: int


class AnswerChecked(_Event):
    type: Literal["answer_checked"] = "answer_checked"
    turn: int
    grounded: bool
    citations: list[int]
    unknown: list[int]
    action: Literal["accepted", "retry", "flagged"]
    duration_ms: int


class SpeechSpoken(_Event):
    type: Literal["speech_spoken"] = "speech_spoken"
    kind: Literal["filler", "answer"]
    turn: int | None
    text: str
    estimated_ms: int


class ContextCompacted(_Event):
    """Report the prefix replaced and the context estimates on each side of the cut."""

    type: Literal["context_compacted"] = "context_compacted"
    turn: int
    removed_messages: int
    kept_question: bool
    tokens_before: ContextTokens
    tokens_after: ContextTokens
    duration_ms: int


class ContextBuilt(_Event):
    """Snapshot the context about to be offered to the model."""

    type: Literal["context_built"] = "context_built"
    turn: int
    system_prompt: str
    messages: list[Message]
    tools: list[ToolSpec]
    tokens: ContextTokens
    duration_ms: int


class ModelCalled(_Event):
    """Record an adapter response and the usage charged for this call."""

    type: Literal["model_called"] = "model_called"
    turn: int
    model: str
    prefix: PrefixReport = Field(default_factory=PrefixReport)
    response: ModelResponse
    usage: Usage
    usage_estimated: bool
    duration_ms: int


class ModelFailed(_Event):
    """Record an adapter exception ending the run."""

    type: Literal["model_failed"] = "model_failed"
    turn: int
    model: str
    prefix: PrefixReport = Field(default_factory=PrefixReport)
    error: str
    duration_ms: int


class ToolRouted(_Event):
    """Identify whether a requested tool is registered and enabled."""

    type: Literal["tool_routed"] = "tool_routed"
    turn: int
    tool_use_id: str
    tool_name: str
    known: bool
    # A known tool in a recording without source metadata was a Python function.
    kind: ToolKind | None = Field(
        default_factory=lambda data: "function" if data.get("known") else None
    )
    source: str | None = Field(default=None, max_length=80)
    duration_ms: int


class PermissionRequested(_Event):
    """Expose the call awaiting a resolver's decision."""

    type: Literal["permission_requested"] = "permission_requested"
    turn: int
    tool_use_id: str
    tool_name: str
    input: dict[str, JsonValue]


class PermissionDecided(_Event):
    """Record the permission decision and who supplied it."""

    type: Literal["permission_decided"] = "permission_decided"
    turn: int
    tool_use_id: str
    tool_name: str
    decision: Literal["allow", "deny"]
    source: Literal["default", "rule", "user", "no_resolver"]
    rule_index: int | None = None
    duration_ms: int


class ToolFinished(_Event):
    """Record the raw tool result before after-hooks and truncation."""

    type: Literal["tool_finished"] = "tool_finished"
    turn: int
    tool_use_id: str
    tool_name: str
    result: ToolResultBlock
    reused: bool = False
    duration_ms: int


class HookRan(_Event):
    """Identify a hook and its effect on the call or result."""

    type: Literal["hook_ran"] = "hook_ran"
    turn: int
    tool_use_id: str
    tool_name: str
    hook_index: int
    hook_type: Literal["log", "block", "redact"]
    when: Literal["before_tool", "after_tool"]
    outcome: Literal["logged", "passed", "blocked", "redacted", "unchanged", "failed"]
    message: str
    replacements: int = 0
    result: ToolResultBlock | None = None
    duration_ms: int


class ToolResultTruncated(_Event):
    """Report the visible prefix length and the result sent on to the model."""

    type: Literal["tool_result_truncated"] = "tool_result_truncated"
    turn: int
    tool_use_id: str
    tool_name: str
    original_chars: int
    kept_chars: int
    result: ToolResultBlock
    duration_ms: int


class LoopChecked(_Event):
    """Explain why the loop will continue or finish."""

    type: Literal["loop_checked"] = "loop_checked"
    turn: int
    decision: Literal["continue", "stop"]
    reason: RunStatus | None
    total_tokens: int
    duration_ms: int


class RunFinished(_Event):
    """Report the final outcome and cumulative usage."""

    type: Literal["run_finished"] = "run_finished"
    status: RunStatus
    answer: str
    turns: int
    usage: Usage
    error: str | None = None
    duration_ms: int
    # Always present on the wire, so the page can rely on them: null when the
    # harness has no citation check, or no voice.
    grounded: bool | None = None
    spoken: str | None = None
    cached: bool = False
    plan: list[PlanStep] = Field(default_factory=list)
    finish_passed: bool | None = None


_SingleRunEvents = (
    RunStarted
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
)
type ChildEvent = Annotated[_SingleRunEvents, Field(discriminator="type")]


class SubAgentStarted(_Event):
    type: Literal["agent_started"] = "agent_started"
    turn: int
    tool_use_id: str
    agent: str
    task: str
    definition: HarnessDefinition


class SubAgentEvent(_Event):
    type: Literal["agent_event"] = "agent_event"
    turn: int
    tool_use_id: str
    agent: str
    event: ChildEvent


class SubAgentFinished(_Event):
    type: Literal["agent_finished"] = "agent_finished"
    turn: int
    tool_use_id: str
    agent: str
    status: RunStatus
    turns: int
    usage: Usage
    peak_context_tokens: int
    answer_chars: int
    changed: bool
    duration_ms: int


type Event = Annotated[
    _SingleRunEvents | SubAgentStarted | SubAgentEvent | SubAgentFinished,
    Field(discriminator="type"),
]

EVENT_ADAPTER = TypeAdapter(Event)
