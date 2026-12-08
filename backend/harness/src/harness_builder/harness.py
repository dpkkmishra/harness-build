"""Run the agent loop, exposing the start and outcome of every node."""

import json
import time
from collections.abc import (
    AsyncGenerator,
    AsyncIterator,
    Callable,
    Generator,
    Iterable,
    Iterator,
    Sequence,
)
from contextlib import aclosing
from typing import TYPE_CHECKING, Literal, TypedDict
from uuid import uuid4

from pydantic import Field

from ._model import Model
from .cache import MAX_ANSWER, MAX_QUESTION, AnswerCache, CacheLookup, scope_key
from .compaction import compact
from .definition import HarnessDefinition
from .events import (
    AnswerChecked,
    CacheChecked,
    CacheStored,
    ContextBuilt,
    ContextCompacted,
    ContextRetrieved,
    Event,
    FinishChecked,
    HookRan,
    InstructionsLoaded,
    LoopChecked,
    ModelCalled,
    ModelFailed,
    NodeKind,
    NodeStarted,
    PermissionDecided,
    PermissionRequested,
    PlanUpdated,
    RunFinished,
    RunStarted,
    RunStatus,
    SpeechHeard,
    SpeechSpoken,
    StoreReason,
    SubAgentEvent,
    SubAgentFinished,
    SubAgentStarted,
    ToolFinished,
    ToolResultTruncated,
    ToolRouted,
)
from .hooks import (
    TOO_LARGE_MESSAGE,
    BlockHook,
    LogHook,
    RedactHook,
    RedactionTooLargeError,
    block_matches,
    hook_applies,
    redact,
)
from .instructions import InstructionSource, LoadedInstruction, load_instructions
from .messages import (
    Message,
    ModelResponse,
    TextBlock,
    ToolResultBlock,
    ToolUseBlock,
    Usage,
)
from .models import ModelAdapter, ModelRequest
from .permissions import PermissionRequest, PermissionResolver, evaluate_rules
from .plan import PlanTool
from .retrieval import CITATION, RetrievalResult, Retriever, keywords
from .skills import Skill, indexed_prompt, offered_skills, skill_tool
from .sub_agents import delegate_spec, prepare_child, report
from .tokens import (
    ContextTokens,
    context_tokens,
    estimate_response_tokens,
    estimate_text_tokens,
    prefix_report,
)
from .tools import RESERVED_TOOLS, Tool, ToolCall, ToolError, ToolRegistry, ToolSpec
from .truncation import truncate_result
from .voice import Heard, speakable

_NO_SOURCES = "No sources matched this question. Say that the sources do not cover it."
_CITE_AGAIN = (
    "Your answer must cite the sources by number, like [1], and use only what they say. Rewrite it."
)
_UNCLEAR = "Sorry, I did not catch that. Could you say it again?"


if TYPE_CHECKING:
    from .recording import Recording


def _new_run_id() -> str:
    return uuid4().hex


class RunResult(Model):
    """Final outcome, conversation and complete event stream of one run."""

    run_id: str
    definition: HarnessDefinition
    status: RunStatus
    answer: str
    turns: int
    usage: Usage
    error: str | None
    events: list[Event]
    messages: list[Message]
    history: list[Message]
    instructions: list[LoadedInstruction] = Field(default_factory=list, max_length=5)
    skills: list[Skill] = Field(default_factory=list, max_length=20)
    retrieval: RetrievalResult | None = None
    heard: Heard | None = None

    def recording(self) -> "Recording":
        """Capture this run's definition, initial input and events for replay."""
        # Imported here because the recording module builds on this one.
        from .recording import Recording

        first = self.events[0] if self.events else None
        if not isinstance(first, RunStarted):
            raise ValueError("A recording requires a RunStarted event.")
        return Recording(
            definition=self.definition,
            question=first.question,
            history=self.history,
            events=self.events,
            skills=self.skills,
            instructions=self.instructions,
            retrieval=self.retrieval,
            heard=self.heard,
        )


# Reading instructions and updating a plan affect only the current conversation.
_BOOKKEEPING = ("plan", "skill")


class Harness:
    """Execute a definition with the supplied model, tools and permission resolver."""

    _reserved_tools = RESERVED_TOOLS

    def __init__(
        self,
        definition: HarnessDefinition,
        *,
        model: ModelAdapter,
        tools: ToolRegistry | Iterable[Tool] = (),
        skills: Iterable[Skill] = (),
        instructions: InstructionSource | None = None,
        retriever: Retriever | None = None,
        answer_cache: AnswerCache | None = None,
        permission_resolver: PermissionResolver | None = None,
        clock: Callable[[], float] = time.monotonic,
        run_id_factory: Callable[[], str] = _new_run_id,
    ) -> None:
        self.definition = definition
        self.instructions = instructions
        self.retriever = retriever
        self.answer_cache = answer_cache
        self.model = model
        self.tools = tools if isinstance(tools, ToolRegistry) else ToolRegistry(tools)
        for name in self._reserved_tools:
            if name in self.tools:
                raise ValueError(f"The tool name {name} is reserved.")
        self.skills = offered_skills(definition.skills, skills)
        self.permission_resolver = permission_resolver
        self.clock = clock
        self.run_id_factory = run_id_factory

    def begin(
        self, question: str, *, history: Sequence[Message] = (), heard: Heard | None = None
    ) -> "Run":
        """Prepare a run whose conversation can be inspected while streaming."""
        return Run(self, question, history, heard)

    def stream(
        self, question: str, *, history: Sequence[Message] = (), heard: Heard | None = None
    ) -> AsyncIterator[Event]:
        """Yield each event as its node starts or produces a result."""
        return self.begin(question, history=history, heard=heard).stream()

    async def run(
        self, question: str, *, history: Sequence[Message] = (), heard: Heard | None = None
    ) -> RunResult:
        """Consume the event stream and retain its final conversation."""
        run = self.begin(question, history=history, heard=heard)
        return await run.collect()


class _Stamp(TypedDict):
    run_id: str
    seq: int
    elapsed_ms: int


class _FinishedStamp(_Stamp):
    duration_ms: int


def _milliseconds(seconds: float) -> int:
    return round(seconds * 1000)


class _Timeline:
    """Read the clock only at run start and at node boundaries."""

    def __init__(self, clock: Callable[[], float], run_id: str) -> None:
        self.clock = clock
        self.run_id = run_id
        self.start = self.now = self.node_start = clock()
        self.seq = 0
        self.elapsed_ms = 0

    def stamp(self, elapsed_ms: int | None = None) -> _Stamp:
        """Use the current reading and advance the event sequence."""
        if elapsed_ms is None:
            elapsed_ms = _milliseconds(self.now - self.start)
        # Independent millisecond rounding on the two timelines can differ by one.
        self.elapsed_ms = max(self.elapsed_ms, elapsed_ms)
        stamp = _Stamp(run_id=self.run_id, seq=self.seq, elapsed_ms=self.elapsed_ms)
        self.seq += 1
        return stamp

    def begin(self, node: NodeKind, turn: int, tool_use_id: str | None = None) -> NodeStarted:
        """Read the clock immediately before this node starts."""
        self.now = self.node_start = self.clock()
        return NodeStarted(**self.stamp(), node=node, turn=turn, tool_use_id=tool_use_id)

    def outcome(self) -> _Stamp:
        self.now = self.clock()
        return self.stamp()

    def end(self) -> _FinishedStamp:
        """Stamp the node outcome and measure its duration from the same reading."""
        return {**self.outcome(), "duration_ms": _milliseconds(self.now - self.node_start)}


class Run:
    """State owned by one stream, including its conversation after the last turn."""

    def __init__(
        self,
        harness: Harness,
        question: str,
        history: Sequence[Message],
        heard: Heard | None = None,
    ) -> None:
        self.harness = harness
        self.definition = harness.definition
        self._tools = {
            name: tool
            for name in self.definition.tools.enabled
            if (tool := harness.tools.get(name)) is not None
        }
        self._plan = PlanTool(self.definition.plan) if self.definition.plan.enabled else None
        if self._plan is not None:
            self._tools["update_plan"] = self._plan
        self._offered = {name: tool.spec for name, tool in self._tools.items()}
        agents = self.definition.sub_agents.offered
        self._delegate_spec = delegate_spec(agents) if agents else None
        if self._delegate_spec is not None:
            self._offered["delegate"] = self._delegate_spec
        self._child_runs = 0
        self._usage = Usage(input_tokens=0, output_tokens=0)
        if harness.skills:
            self._tools["load_skill"] = skill_tool(harness.skills)
            self._offered["load_skill"] = self._tools["load_skill"].spec
        self._specs = list(self._offered.values())
        self._skill_names = {skill.name for skill in harness.skills}
        self.instructions: list[LoadedInstruction] = []
        self._system = ""
        self._missing_tools: set[str] = set()
        self._finish_send_backs = 0
        self._finish_passed = False if self.definition.finish.enabled else None
        self._citation_retried = False
        self.retrieval: RetrievalResult | None = None
        self.heard = heard
        self.question = question
        self.history = list(history)
        self._messages = list(history)
        self._status: RunStatus | None = None
        self._started = False
        self._cache = harness.answer_cache if self.definition.cache.enabled else None
        self._scope = ""
        self._cached_answer: str | None = None
        self._tool_finished = False
        self._results: dict[tuple[str, str], str] = {}

    @property
    def messages(self) -> list[Message]:
        """Return an independent snapshot of the conversation so far."""
        return [message.model_copy(deep=True) for message in self._messages]

    @property
    def status(self) -> RunStatus | None:
        """Return the reason the run stopped, or None while it is unfinished."""
        return self._status

    async def collect(self) -> RunResult:
        """Consume this stream into a result suitable for recording."""
        events = [event async for event in self.stream()]
        last = events[-1]
        if not isinstance(last, RunFinished):
            raise RuntimeError("Run ended without a RunFinished event.")
        return RunResult(
            run_id=last.run_id,
            definition=self.definition,
            status=last.status,
            answer=last.answer,
            turns=last.turns,
            usage=last.usage,
            error=last.error,
            events=events,
            messages=self.messages,
            history=self.history,
            retrieval=self.retrieval,
            heard=self.heard,
            skills=self.harness.skills,
            instructions=self.instructions,
        )

    async def stream(self) -> AsyncGenerator[Event]:
        """Execute this run once and yield observations at each node boundary."""
        if self._started:
            raise RuntimeError("This run has already started.")
        self._started = True
        if not self.question.strip():
            raise ValueError("The question must contain non-whitespace text.")
        timeline = _Timeline(self.harness.clock, self.harness.run_id_factory())
        yield RunStarted(
            **timeline.stamp(),
            harness_id=self.definition.id,
            harness_name=self.definition.name,
            question=self.question,
            history_messages=len(self._messages),
        )
        context = self.definition.context
        if context.instruction_files:
            # Replay supplies the original bounded snapshots before the run starts.
            if not self.instructions:
                self.instructions = load_instructions(
                    context.instruction_files, self.harness.instructions
                )
            yield InstructionsLoaded(
                **timeline.stamp(), files=[f.metadata() for f in self.instructions]
            )
        sections = [context.system_prompt, *(f.section() for f in self.instructions)]
        self._system = indexed_prompt("\n\n".join(filter(None, sections)), self.harness.skills)
        if self._cache is not None:
            self._scope = scope_key(
                self.definition,
                self.harness.model.name,
                instruction_prompt=self._system if self.instructions else "",
            )
        async for event in self._prepare_question(timeline):
            yield event
        grounded = None
        error = None
        answer = self._cached_answer or ""
        previous: ModelRequest | None = None
        turn = 0
        while self._status is None:
            turn += 1
            for event in self._compact(timeline, turn):
                yield event
            yield timeline.begin("build_context", turn)
            request = ModelRequest(
                cache_prompt=self.definition.model.cache_prompt,
                system=self._system,
                messages=self._messages,
                tools=self._specs,
                max_output_tokens=self.definition.model.max_output_tokens,
            )
            tokens = self._context_tokens(request.messages)
            yield ContextBuilt(
                **timeline.end(),
                turn=turn,
                system_prompt=request.system,
                messages=request.messages,
                tools=request.tools,
                tokens=tokens,
            )

            yield timeline.begin("call_model", turn)
            prefix = prefix_report(previous, request, tokens=tokens)
            previous = request
            try:
                response = await self.harness.model.complete(request)
            except Exception as exc:
                error = str(exc) or type(exc).__name__
                self._status = "model_error"
                yield ModelFailed(
                    **timeline.end(),
                    turn=turn,
                    model=self.harness.model.name,
                    error=error,
                    prefix=prefix,
                )
                break
            call_usage = response.usage or Usage(
                input_tokens=tokens.total, output_tokens=estimate_response_tokens(response)
            )
            self._usage += call_usage
            yield ModelCalled(
                **timeline.end(),
                turn=turn,
                model=self.harness.model.name,
                response=response,
                usage=call_usage,
                usage_estimated=response.usage is None,
                prefix=prefix,
            )
            answer = response.text()
            self._messages.append(Message(role="assistant", content=[*response.content]))
            if response.stop_reason == "tool_use":
                async with aclosing(
                    self._process_tools(timeline, turn, response.tool_uses())
                ) as events:
                    async for event in events:
                        yield event
            retry = False
            if response.stop_reason == "end_turn":
                for event in self._answer_checks(timeline, turn, answer):
                    yield event
                    if isinstance(event, AnswerChecked):
                        grounded = event.grounded
                        retry = event.action == "retry"
                    elif isinstance(event, FinishChecked):
                        retry = event.action == "sent_back"
            yield timeline.begin("loop_control", turn)
            self._status = self._stop_reason(response, turn, self._usage, retry)
            yield LoopChecked(
                **timeline.end(),
                turn=turn,
                decision="continue" if self._status is None else "stop",
                reason=self._status,
                total_tokens=self._usage.total,
            )

        voice = self.definition.voice
        if not voice.enabled:
            answer = next((m.text() for m in reversed(self._messages) if m.role == "assistant"), "")
        if self._status == "unclear_speech":
            answer = _UNCLEAR
            self._messages.append(Message(role="assistant", content=[TextBlock(text=answer)]))
        if self._cache is not None and self._cached_answer is None:
            yield timeline.begin("cache", turn)
            reason = self._store_reason(answer, grounded)
            if reason == "stored":
                try:
                    await self._cache.store(
                        self.question, answer, scope=self._scope, now=timeline.now
                    )
                except Exception:
                    reason = "not_completed"
            yield CacheStored(**timeline.end(), stored=reason == "stored", reason=reason)
        spoken = None
        if voice.enabled and answer:
            yield timeline.begin("speak", turn)
            spoken = speakable(answer, voice.max_spoken_chars)
            yield SpeechSpoken(
                **timeline.outcome(),
                kind="answer",
                turn=None,
                text=spoken,
                estimated_ms=round(len(spoken.split()) * 1000 / 2.5),
            )
        stamp = timeline.stamp()
        yield RunFinished(
            **stamp,
            grounded=grounded,
            plan=self._plan.steps if self._plan else [],
            finish_passed=self._finish_passed,
            cached=self._cached_answer is not None,
            spoken=spoken,
            status=self._status,
            answer=answer,
            turns=turn,
            usage=self._usage,
            error=error,
            duration_ms=stamp["elapsed_ms"],
        )

    async def _lookup(self, cache: AnswerCache, now: float) -> CacheLookup:
        if self.history or self._status is not None:
            return CacheLookup()
        try:
            return await cache.lookup(
                self.question, scope=self._scope, config=self.definition.cache, now=now
            )
        except Exception:
            return CacheLookup()

    def _store_reason(self, answer: str, grounded: bool | None) -> StoreReason:
        if self.history:
            return "follow_up"
        if self._status != "completed" or self._finish_passed is False:
            return "not_completed"
        if grounded is False:
            return "not_grounded"
        if self._tool_finished and not self.definition.cache.store_tool_answers:
            return "used_a_tool"
        if len(self.question) > MAX_QUESTION or len(answer) > MAX_ANSWER:
            return "too_long"
        return "stored"

    async def _prepare_question(self, timeline: _Timeline) -> AsyncIterator[Event]:
        """Listen before searching, then append the exact question and its sources."""
        if self.definition.voice.enabled:
            yield timeline.begin("listen", 0)
            heard = self.heard or Heard(confidence=1, duration_ms=0, source="typed")
            self.heard = heard
            understood = heard.confidence >= self.definition.voice.min_confidence
            yield SpeechHeard(
                **timeline.outcome(),
                transcript=self.question,
                confidence=heard.confidence,
                duration_ms=heard.duration_ms,
                source=heard.source,
                understood=understood,
            )
            if not understood:
                self._status = "unclear_speech"

        if self._cache is not None:
            yield timeline.begin("cache", 0)
            lookup = await self._lookup(self._cache, timeline.now)
            yield CacheChecked(
                **timeline.end(),
                skipped="follow_up" if self.history else None,
                hit=lookup.hit,
                kind=lookup.kind,
                matched_question=lookup.matched_question,
                similarity=lookup.similarity,
                age_seconds=lookup.age_seconds,
                rejected=lookup.rejected,
                semantic_available=lookup.semantic_available,
            )
            if lookup.hit and lookup.answer is not None:
                self._status = "completed"
                self._cached_answer = lookup.answer
                if self.definition.finish.enabled:
                    # A cache hit has no model turn, outstanding plan or changes.
                    self._finish_passed = True
                self._messages.extend(
                    [
                        Message.user_text(self.question),
                        Message(role="assistant", content=[TextBlock(text=lookup.answer)]),
                    ]
                )
                return

        question = Message.user_text(self.question)
        if self.definition.retrieval.enabled and self._status is None:
            yield timeline.begin("retrieve", 0)
            queries = [self.question]
            if self.definition.retrieval.rewrite:
                rewrite = keywords(self.question)
                if rewrite and rewrite != self.question:
                    queries.append(rewrite)
            self.retrieval = await self._retrieve(queries)
            result = self.retrieval
            sources = _NO_SOURCES
            if result.passages:
                sources = "Sources (cite them by number, like [1]):\n" + "\n".join(
                    f"[{p.number}] {p.source}: {p.text}" for p in result.passages
                )
            question = Message(role="user", content=[*question.content, TextBlock(text=sources)])
            yield ContextRetrieved(
                **timeline.end(),
                queries=queries,
                mode_used=result.mode_used,
                embedder=result.embedder,
                candidates=result.candidates,
                dropped=result.dropped,
                tokens=estimate_text_tokens(sources),
                passages=[p.model_copy(update={"text": p.text[:1200]}) for p in result.passages],
            )
        self._messages.append(question)

    async def _retrieve(self, queries: list[str]) -> RetrievalResult:
        if self.harness.retriever is not None:
            try:
                return await self.harness.retriever.retrieve(
                    self.question, queries, self.definition.retrieval
                )
            except Exception:  # noqa: S110 -- keep retriever diagnostics private
                pass
        return RetrievalResult(
            mode_used="keyword", embedder=None, candidates=0, dropped=0, passages=[]
        )

    def _answer_checks(self, timeline: _Timeline, turn: int, answer: str) -> Iterator[Event]:
        citation = self.retrieval if self.definition.retrieval.require_citations else None
        finish = self.definition.finish
        if not (citation and citation.passages) and not finish.enabled:
            return
        yield timeline.begin("check_answer", turn)
        if citation and citation.passages:
            check = self._check_answer(timeline, turn, answer, citation, self._citation_retried)
            yield check
            if check.action == "retry":
                self._citation_retried = True
                self._messages.append(Message.user_text(_CITE_AGAIN))
                return
        if finish.enabled:
            unfinished = (
                [step.step for step in self._plan.steps if step.status != "completed"]
                if self._plan and finish.require_plan_done
                else []
            )
            missing = [name for name in finish.require_tools if name in self._missing_tools]
            self._finish_passed = not (unfinished or missing)
            action: Literal["accepted", "sent_back", "flagged"] = "accepted"
            if not self._finish_passed:
                action = (
                    "sent_back" if self._finish_send_backs < finish.max_send_backs else "flagged"
                )
            outcome = FinishChecked(
                **timeline.end(),
                turn=turn,
                passed=self._finish_passed,
                unfinished_steps=unfinished,
                missing_tools=missing,
                action=action,
            )
            yield outcome
            if action == "sent_back":
                self._finish_send_backs += 1
                self._messages.append(Message.user_text(outcome.feedback()))

    def _check_answer(
        self, timeline: _Timeline, turn: int, answer: str, result: RetrievalResult, retried: bool
    ) -> AnswerChecked:
        citations = list(dict.fromkeys(int(m[1]) for m in CITATION.finditer(answer)))
        given = {p.number for p in result.passages}
        unknown = [n for n in citations if n not in given]
        grounded = bool(citations) and not unknown
        action: Literal["accepted", "retry", "flagged"] = "accepted"
        if not grounded:
            action = (
                "retry"
                if not retried and self.definition.retrieval.on_ungrounded == "retry"
                else "flagged"
            )
        return AnswerChecked(
            **timeline.end(),
            turn=turn,
            grounded=grounded,
            citations=citations,
            unknown=unknown,
            action=action,
        )

    def _context_tokens(self, messages: Sequence[Message]) -> ContextTokens:
        return context_tokens(self._system, self._specs, messages)

    def _compact(self, timeline: _Timeline, turn: int) -> Iterator[Event]:
        config = self.definition.context.compaction
        if not config.enabled:
            return
        before = self._context_tokens(self._messages)
        if before.total <= config.trigger_tokens:
            return
        result = compact(
            self._messages,
            keep_last_messages=config.keep_last_messages,
            keep_question=config.keep_question,
            # Unfinished work must survive the cut: the note carries the plan.
            plan=self._plan.lines() if self._plan and self._plan.unfinished() else (),
        )
        if result is None:
            return
        after = self._context_tokens(result.messages)
        if after.total >= before.total:
            # Removing so little that the note outweighs it would grow the context.
            return
        yield timeline.begin("compaction", turn)
        self._messages = result.messages
        yield ContextCompacted(
            **timeline.end(),
            turn=turn,
            removed_messages=result.removed_messages,
            kept_question=result.kept_question,
            tokens_before=before,
            tokens_after=after,
        )

    def _stop_reason(
        self, response: ModelResponse, turn: int, usage: Usage, retry: bool
    ) -> RunStatus | None:
        if self._status is not None:
            return self._status
        match response.stop_reason:
            case "end_turn" if not retry:
                return "completed"
            case "max_tokens":
                return "max_output_tokens"
            case "refusal":
                return "refused"
        loop = self.definition.loop
        if loop.token_budget is not None and usage.total >= loop.token_budget:
            return "token_budget"
        if turn >= loop.max_turns:
            return "max_turns"
        return None

    async def _process_tools(
        self,
        timeline: _Timeline,
        turn: int,
        uses: list[ToolUseBlock],
    ) -> AsyncGenerator[Event]:
        results: list[ToolResultBlock] = []
        filler = self.definition.voice.filler if self.definition.voice.enabled else ""
        for index, use in enumerate(uses):
            yield timeline.begin("route_tool", turn, use.id)
            call = ToolCall(id=use.id, name=use.name, input=use.input, turn=turn)
            spec = self._offered.get(call.name)
            source = spec.source if spec else None
            if spec and spec.kind == "skill":
                name = call.input.get("name")
                source = name if isinstance(name, str) and name in self._skill_names else None
            elif spec is not None and spec is self._delegate_spec:
                agent = self.definition.sub_agents.find(call.input.get("agent"))
                source = agent.name if agent else None
            yield ToolRouted(
                **timeline.end(),
                turn=turn,
                tool_use_id=call.id,
                tool_name=call.name,
                known=spec is not None,
                kind=spec.kind if spec else None,
                source=source,
            )
            if spec is None:
                if self.definition.tools.on_unknown_tool == "stop":
                    self._status = "unknown_tool"
                    results.extend(
                        ToolResultBlock(
                            tool_use_id=pending.id,
                            content="Not run: the run stopped.",
                            is_error=True,
                        )
                        for pending in uses[index:]
                    )
                    break
                results.append(
                    ToolResultBlock(
                        tool_use_id=call.id, content=f"Unknown tool: {call.name}", is_error=True
                    )
                )
                continue

            if filler:
                yield SpeechSpoken(
                    **timeline.stamp(),
                    kind="filler",
                    turn=turn,
                    text=filler,
                    estimated_ms=round(len(filler.split()) * 1000 / 2.5),
                )
                filler = ""
            async with aclosing(self._process_call(timeline, call, spec, results)) as events:
                async for event in events:
                    yield event
        self._messages.append(Message(role="user", content=[*results]))

    async def _process_call(
        self, timeline: _Timeline, call: ToolCall, spec: ToolSpec, results: list[ToolResultBlock]
    ) -> AsyncGenerator[Event]:
        yield timeline.begin("permission_gate", call.turn, call.id)
        config = self.definition.permissions
        verdict = evaluate_rules(config.rules, config.default, call)
        source: Literal["default", "rule", "user", "no_resolver"] = (
            "default" if verdict.rule_index is None else "rule"
        )
        allowed = verdict.decision == "allow"
        if verdict.decision == "ask":
            resolver = self.harness.permission_resolver
            if resolver is None:
                source = "no_resolver"
            else:
                source = "user"
                yield PermissionRequested(
                    **timeline.stamp(),
                    turn=call.turn,
                    tool_use_id=call.id,
                    tool_name=call.name,
                    input=call.input,
                )
                try:
                    allowed = await resolver.resolve(PermissionRequest(call=call, spec=spec))
                except Exception:
                    allowed = False
        yield PermissionDecided(
            **timeline.end(),
            turn=call.turn,
            tool_use_id=call.id,
            tool_name=call.name,
            decision="allow" if allowed else "deny",
            source=source,
            rule_index=verdict.rule_index,
        )
        if not allowed:
            results.append(
                ToolResultBlock(
                    tool_use_id=call.id,
                    content=f"Permission denied for tool: {call.name}",
                    is_error=True,
                )
            )
            return
        async with aclosing(self._execute(timeline, call, spec, results)) as events:
            async for event in events:
                yield event

    async def _execute(
        self, timeline: _Timeline, call: ToolCall, spec: ToolSpec, results: list[ToolResultBlock]
    ) -> AsyncGenerator[Event]:
        for event in self._before_hooks(timeline, call):
            yield event
            if isinstance(event, HookRan) and event.outcome == "blocked":
                results.append(
                    ToolResultBlock(
                        tool_use_id=call.id,
                        content=f"Blocked by hook: {event.message}",
                        is_error=True,
                    )
                )
                return
        yield timeline.begin("run_tool", call.turn, call.id)
        if spec is self._delegate_spec:
            reused = False
            async with aclosing(self._delegate(timeline, call)) as child:
                async for item in child:
                    if isinstance(item, ToolResultBlock):
                        result = item
                        break
                    yield item
                else:
                    raise RuntimeError("Delegation ended without a tool result.")
        else:
            result, reused = await self._tool_result(call, self._tools[call.name])
            if not result.is_error and not spec.read_only and spec.kind not in _BOOKKEEPING:
                self._record_change()
        if spec.kind not in _BOOKKEEPING:
            # Reading a skill or updating the plan fetches nothing that could go stale.
            self._tool_finished = True
        yield ToolFinished(
            reused=reused,
            **timeline.end(),
            turn=call.turn,
            tool_use_id=call.id,
            tool_name=call.name,
            result=result,
        )
        required = self.definition.finish.require_tools
        if result.is_error:
            if call.name in required:
                # A required check that just failed has not passed, whatever came before it.
                self._missing_tools.add(call.name)
        else:
            # Updating the plan or reading a skill changes nothing a check depends on.
            if spec.kind not in _BOOKKEEPING:
                self._missing_tools.discard(call.name)
            if self._plan is not None and call.name == "update_plan":
                yield PlanUpdated(
                    **timeline.stamp(), turn=call.turn, tool_use_id=call.id, steps=self._plan.steps
                )
        for event in self._finish_result(timeline, call, result, results):
            yield event

    def _record_change(self) -> None:
        self._results.clear()
        self._missing_tools = set(self.definition.finish.require_tools)

    async def _delegate(
        self, timeline: _Timeline, call: ToolCall
    ) -> AsyncGenerator[SubAgentStarted | SubAgentEvent | SubAgentFinished | ToolResultBlock]:
        try:
            definition, task = prepare_child(
                self.definition, call, self._child_runs, self._usage.total
            )
        except ToolError as exc:
            yield ToolResultBlock(tool_use_id=call.id, content=str(exc), is_error=True)
            return
        self._child_runs += 1
        child = Harness(
            definition,
            model=self.harness.model,
            tools=self.harness.tools,
            permission_resolver=self.harness.permission_resolver,
            clock=self.harness.clock,
            run_id_factory=lambda: timeline.run_id,
        ).begin(task)
        start = timeline.stamp()
        yield SubAgentStarted(
            **start,
            turn=call.turn,
            tool_use_id=call.id,
            agent=definition.name,
            definition=definition,
            task=task,
        )
        peak = 0
        changed = False
        end = None
        async with aclosing(child.stream()) as events:
            async for event in events:
                if isinstance(event, SubAgentStarted | SubAgentEvent | SubAgentFinished):
                    raise RuntimeError("Nested delegation is unavailable.")
                if isinstance(event, ContextBuilt):
                    peak = max(peak, event.tokens.total)
                elif isinstance(event, ToolFinished) and not event.result.is_error:
                    changed |= not child._offered[event.tool_name].read_only
                yield SubAgentEvent(
                    **timeline.stamp(start["elapsed_ms"] + event.elapsed_ms),
                    turn=call.turn,
                    tool_use_id=call.id,
                    agent=definition.name,
                    event=event,
                )
                if isinstance(event, RunFinished):
                    end = event
        if end is None:
            raise RuntimeError("Sub-agent ended without a RunFinished event.")
        self._usage += end.usage
        if changed:
            self._record_change()
        result = report(call, definition, end)
        yield SubAgentFinished(
            **timeline.stamp(),
            turn=call.turn,
            tool_use_id=call.id,
            agent=definition.name,
            status=end.status,
            turns=end.turns,
            usage=end.usage,
            peak_context_tokens=peak,
            answer_chars=len(result.content),
            changed=changed,
            duration_ms=end.duration_ms,
        )
        yield result

    async def _tool_result(self, call: ToolCall, tool: Tool) -> tuple[ToolResultBlock, bool]:
        if (
            not self.definition.tools.reuse_results
            or not tool.spec.read_only
            or tool.spec.kind in _BOOKKEEPING
        ):
            return await _run_tool(tool, call), False

        key = (call.name, json.dumps(call.input, sort_keys=True, separators=(",", ":")))
        if key in self._results:
            return ToolResultBlock(tool_use_id=call.id, content=self._results[key]), True
        result = await _run_tool(tool, call)
        if not result.is_error:
            self._results[key] = result.content
            if len(self._results) > 100:
                del self._results[next(iter(self._results))]
        return result, False

    def _before_hooks(self, timeline: _Timeline, call: ToolCall) -> Iterator[NodeStarted | HookRan]:
        for index, hook in enumerate(self.definition.tools.hooks):
            if not hook_applies(hook, call) or isinstance(hook, RedactHook):
                continue
            if isinstance(hook, LogHook) and hook.when != "before_tool":
                continue
            yield timeline.begin("hook", call.turn, call.id)
            outcome: Literal["logged", "passed", "blocked"] = "logged"
            if isinstance(hook, BlockHook):
                outcome = "blocked" if block_matches(hook, call) else "passed"
            yield HookRan(
                **timeline.end(),
                turn=call.turn,
                tool_use_id=call.id,
                tool_name=call.name,
                hook_index=index,
                hook_type=hook.type,
                when="before_tool",
                outcome=outcome,
                message="" if outcome == "passed" else hook.message,
            )

    def _finish_result(
        self,
        timeline: _Timeline,
        call: ToolCall,
        result: ToolResultBlock,
        results: list[ToolResultBlock],
    ) -> Iterator[Event]:
        for index, hook in enumerate(self.definition.tools.hooks):
            if not hook_applies(hook, call) or isinstance(hook, BlockHook):
                continue
            if isinstance(hook, LogHook) and hook.when != "after_tool":
                continue
            yield timeline.begin("hook", call.turn, call.id)
            outcome: Literal["logged", "unchanged", "redacted", "failed"] = "logged"
            message = hook.message if isinstance(hook, LogHook) else ""
            count = 0
            changed = False
            if isinstance(hook, RedactHook):
                try:
                    content, count = redact(hook, result.content)
                except RedactionTooLargeError:
                    # The oversized text is never built; the model gets an error instead.
                    outcome, message, changed = "failed", TOO_LARGE_MESSAGE, True
                    result = ToolResultBlock(
                        tool_use_id=call.id, content=TOO_LARGE_MESSAGE, is_error=True
                    )
                else:
                    outcome, changed = ("redacted", True) if count else ("unchanged", False)
                    if count:
                        result = result.model_copy(update={"content": content})
            yield HookRan(
                **timeline.end(),
                turn=call.turn,
                tool_use_id=call.id,
                tool_name=call.name,
                hook_index=index,
                hook_type=hook.type,
                when="after_tool",
                outcome=outcome,
                message=message,
                replacements=count,
                result=result if changed else None,
            )

        final = yield from self._truncate(timeline, call, result)
        results.append(final)

    def _truncate(
        self, timeline: _Timeline, call: ToolCall, result: ToolResultBlock
    ) -> Generator[NodeStarted | ToolResultTruncated, None, ToolResultBlock]:
        config = self.definition.context.truncation
        if not config.enabled or len(result.content) <= config.max_result_chars:
            return result
        yield timeline.begin("truncate_result", call.turn, call.id)
        content = truncate_result(result.content, config.max_result_chars, config.keep)
        truncated = result.model_copy(update={"content": content})
        yield ToolResultTruncated(
            **timeline.end(),
            turn=call.turn,
            tool_use_id=call.id,
            tool_name=call.name,
            original_chars=len(result.content),
            kept_chars=config.max_result_chars,
            result=truncated,
        )
        return truncated


async def _run_tool(tool: Tool, call: ToolCall) -> ToolResultBlock:
    try:
        content = await tool.run(call)
    except ToolError as exc:
        return ToolResultBlock(tool_use_id=call.id, content=str(exc), is_error=True)
    except Exception as exc:
        return ToolResultBlock(
            tool_use_id=call.id, content=f"Tool failed: {type(exc).__name__}", is_error=True
        )
    return ToolResultBlock(tool_use_id=call.id, content=content)
