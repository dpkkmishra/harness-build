"""Serialize a run and replay its model, tool and permission outcomes."""

import json
from collections import deque
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from typing import Literal, Self

from pydantic import Field

from ._model import Model
from .cache import CacheLookup
from .definition import AnswerCacheConfig, HarnessDefinition, RetrievalConfig
from .events import (
    CacheChecked,
    CacheStored,
    ContextBuilt,
    Event,
    ModelCalled,
    ModelFailed,
    PermissionDecided,
    RunFinished,
    SubAgentEvent,
    ToolFinished,
)
from .harness import Harness, RunResult
from .instructions import LoadedInstruction
from .messages import Message, ModelResponse, ToolResultBlock
from .models import ModelAdapter, ModelError, ModelRequest
from .permissions import PermissionRequest
from .retrieval import RetrievalResult
from .skills import Skill
from .tools import RESERVED_TOOLS, FunctionTool, ToolCall, ToolError, ToolRegistry, ToolSpec
from .voice import Heard


class Recording(Model):
    """Versioned initial conditions and observed events for a run."""

    format_version: Literal[1] = 1
    definition: HarnessDefinition
    question: str
    history: list[Message] = Field(default_factory=list)
    instructions: list[LoadedInstruction] = Field(default_factory=list, max_length=5)
    skills: list[Skill] = Field(default_factory=list, max_length=20)
    retrieval: RetrievalResult | None = None
    heard: Heard | None = None
    events: list[Event]

    def to_json(self) -> str:
        """Write deterministic compact JSON, including nested JSON objects."""
        return json.dumps(self.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))

    @classmethod
    def from_json(cls, text: str) -> Self:
        """Validate and restore a recording from JSON."""
        return cls.model_validate_json(text)

    def _observations(self) -> Iterator[Event]:
        for event in self.events:
            yield event.event if isinstance(event, SubAgentEvent) else event

    def _model_outcomes(self) -> Iterator[ModelResponse | ModelError]:
        for event in self._observations():
            if isinstance(event, ModelCalled):
                yield event.response.model_copy(
                    update={"usage": None if event.usage_estimated else event.usage}
                )
            elif isinstance(event, ModelFailed):
                yield ModelError(event.error)

    def model_responses(self) -> list[ModelResponse]:
        """Read responses in order, preserving which calls supplied usage."""
        return [outcome for outcome in self._model_outcomes() if isinstance(outcome, ModelResponse)]

    def tool_results(self) -> dict[str, ToolResultBlock]:
        """Index results of executed tools by tool use ID."""
        return dict(self._tool_results())

    def _tool_results(self) -> Iterator[tuple[str, ToolResultBlock]]:
        for event in self._observations():
            if isinstance(event, ToolFinished):
                yield event.tool_use_id, event.result

    def permission_answers(self) -> dict[str, bool]:
        """Index answers from the original permission resolver."""
        return dict(self._permission_answers())

    def _permission_answers(self) -> Iterator[tuple[str, bool]]:
        for event in self._observations():
            if isinstance(event, PermissionDecided) and event.source == "user":
                yield event.tool_use_id, event.decision == "allow"


class _RecordedCache:
    """The recorded check and final answer are sufficient to replay without a live cache."""

    def __init__(self, check: CacheChecked, recording: Recording) -> None:
        last = recording.events[-1]
        self.lookup_result = CacheLookup(
            hit=check.hit,
            kind=check.kind,
            matched_question=check.matched_question,
            similarity=check.similarity,
            rejected=check.rejected,
            age_seconds=check.age_seconds,
            semantic_available=check.semantic_available,
            answer=last.answer if check.hit and isinstance(last, RunFinished) else None,
        )
        self.stored = any(isinstance(e, CacheStored) and e.stored for e in recording.events)

    async def lookup(
        self, question: str, *, scope: str, config: AnswerCacheConfig, now: float
    ) -> CacheLookup:
        return self.lookup_result

    async def store(self, question: str, answer: str, *, scope: str, now: float) -> None:
        if not self.stored:
            raise RuntimeError("The recorded cache store failed.")


class _RecordedRetriever:
    def __init__(self, result: RetrievalResult) -> None:
        self.result = result

    async def retrieve(
        self, question: str, queries: Sequence[str], config: RetrievalConfig
    ) -> RetrievalResult:
        return self.result


class ReplayModel:
    """Return recorded responses before delegating to an optional adapter."""

    name = "replay"

    def __init__(
        self, responses: Iterable[ModelResponse | ModelError], then: ModelAdapter | None = None
    ) -> None:
        self._responses = iter(responses)
        self._then = then

    async def complete(self, request: ModelRequest) -> ModelResponse:
        """Return the next recorded response or call the continuation."""
        response = next(self._responses, None)
        if isinstance(response, ModelError):
            raise response
        if response is not None:
            return response
        if self._then is not None:
            return await self._then.complete(request)
        raise ModelError("The recording has no more model responses.")


class _CallOutcomes[T]:
    """Replay repeated IDs in event order and keep the final value available by ID."""

    def __init__(self, entries: Iterable[tuple[str, T]]) -> None:
        self._by_id: dict[str, deque[T]] = {}
        for call_id, value in entries:
            self._by_id.setdefault(call_id, deque()).append(value)

    def get(self, call_id: str) -> T | None:
        """Return the next recorded occurrence for this ID."""
        values = self._by_id.get(call_id)
        if values is None:
            return None
        if len(values) > 1:
            return values.popleft()
        return values[0]


def replay_tools(recording: Recording, specs: Iterable[ToolSpec]) -> ToolRegistry:
    """Build tools that reproduce each recorded call's result."""
    specs = list(specs)
    names = {spec.name for spec in specs}
    results = _CallOutcomes(
        (event.tool_use_id, event.result)
        for event in recording._observations()
        if isinstance(event, ToolFinished) and not event.reused and event.tool_name in names
    )

    def recorded_result(call: ToolCall) -> str:
        result = results.get(call.id)
        if result is None:
            raise ToolError("No recorded result for this tool call.")
        if result.is_error:
            raise ToolError(result.content)
        return result.content

    return ToolRegistry(FunctionTool(spec, recorded_result) for spec in specs)


class ReplayPermissionResolver:
    """Resolve calls using recorded user decisions."""

    def __init__(self, answers: Mapping[str, bool] | Recording) -> None:
        entries = (
            answers._permission_answers() if isinstance(answers, Recording) else answers.items()
        )
        self._answers = _CallOutcomes(entries)

    async def resolve(self, request: PermissionRequest) -> bool:
        """Allow a call only when its recorded answer was affirmative."""
        return self._answers.get(request.call.id) is True


class _LegacyReplayHarness(Harness):
    """Before delegation, a recording could use an ordinary tool named delegate."""

    _reserved_tools = RESERVED_TOOLS - {"delegate"}


async def replay(
    recording: Recording,
    *,
    clock: Callable[[], float] | None = None,
    run_id_factory: Callable[[], str] | None = None,
) -> RunResult:
    """Recompute the run using recorded outcomes, identity and timings.

    Pass a clock to measure playback or an ID factory to label a fresh replay run.
    """
    if not recording.definition.sub_agents.offered and any(
        isinstance(event, ModelFailed) for event in recording.events
    ):
        raise ValueError("Cannot replay a recording containing a ModelFailed event.")
    specs = {
        spec.name: spec
        for event in recording._observations()
        if isinstance(event, ContextBuilt)
        for spec in event.tools
        if spec.name not in RESERVED_TOOLS
        or (
            not recording.definition.sub_agents.offered
            and spec.name == "delegate"
            and spec.kind != "agent"
        )
    }
    missing_resolver = any(
        isinstance(event, PermissionDecided) and event.source == "no_resolver"
        for event in recording._observations()
    )
    resolver = None if missing_resolver else ReplayPermissionResolver(recording)
    check = next((e for e in recording.events if isinstance(e, CacheChecked)), None)
    harness_type = _LegacyReplayHarness if "delegate" in specs else Harness
    harness = harness_type(
        recording.definition,
        answer_cache=_RecordedCache(check, recording) if check else None,
        model=ReplayModel(recording._model_outcomes()),
        tools=replay_tools(recording, specs.values()),
        skills=recording.skills,
        retriever=_RecordedRetriever(recording.retrieval) if recording.retrieval else None,
        permission_resolver=resolver,
        clock=clock or (lambda: 0.0),
        run_id_factory=run_id_factory or (lambda: recording.events[0].run_id),
    )
    run = harness.begin(recording.question, history=recording.history, heard=recording.heard)
    run.instructions = recording.instructions
    result = await run.collect()

    def restore(event: Event, original: Event) -> Event:
        if event.type != original.type:
            raise ValueError("Replay diverged from the recorded event stream.")
        metadata: dict[str, object] = {}
        if clock is None:
            metadata["elapsed_ms"] = original.elapsed_ms
            if hasattr(original, "duration_ms"):
                metadata["duration_ms"] = original.duration_ms
        if run_id_factory is None and isinstance(original, ModelCalled | ModelFailed):
            metadata["model"] = original.model
        if isinstance(event, SubAgentEvent) and isinstance(original, SubAgentEvent):
            metadata["event"] = restore(event.event, original.event)
        return event.model_copy(update=metadata)

    events = [
        restore(event, original)
        for event, original in zip(result.events, recording.events, strict=True)
    ]
    return result.model_copy(update={"events": events})
