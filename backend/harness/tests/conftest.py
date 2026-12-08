"""Deterministic inputs shared by the loop and replay tests."""

from collections.abc import Iterable, Sequence
from typing import Literal

from harness_builder import (
    CompactionConfig,
    ContextConfig,
    Event,
    FunctionTool,
    Harness,
    HarnessDefinition,
    Hook,
    LoopConfig,
    Message,
    ModelAdapter,
    ModelRequest,
    ModelResponse,
    PermissionRequest,
    PermissionResolver,
    PermissionRule,
    PermissionsConfig,
    RunResult,
    ScriptedModel,
    ScriptedTurn,
    TextBlock,
    Tool,
    ToolCall,
    ToolError,
    ToolsConfig,
    ToolSpec,
    ToolUseBlock,
    TruncationConfig,
)

QUESTION = "2 + 3?"
ADD_SPEC = ToolSpec(
    name="add",
    description="Add two integers.",
    input_schema={
        "type": "object",
        "properties": {"a": {"type": "integer"}, "b": {"type": "integer"}},
        "required": ["a", "b"],
    },
)


class FakeClock:
    """Advance by a fixed step on each clock read."""

    def __init__(self, step: float = 0.01) -> None:
        self.calls = 0
        self.step = step

    def __call__(self) -> float:
        """Return seconds from an arbitrary nonzero origin."""
        value = 12 + self.calls * self.step
        self.calls += 1
        return value


def fixed_id() -> str:
    """Return the run ID used in golden event streams."""
    return "run-1"


def add(call: ToolCall) -> str:
    """Add the two integer arguments."""
    a, b = call.input["a"], call.input["b"]
    if not isinstance(a, int) or not isinstance(b, int):
        raise ToolError("Expected two integers.")
    return str(a + b)


def failing_tool(error: BaseException) -> FunctionTool:
    """Use the add spec with an implementation that raises the supplied error."""

    def fail(call: ToolCall) -> str:
        raise error

    return FunctionTool(ADD_SPEC, fail)


def use(identifier: str = "a", name: str = "add") -> ToolUseBlock:
    """Make a tool use whose JSON argument order differs from sorted order."""
    return ToolUseBlock(id=identifier, name=name, input={"b": 3, "a": 2})


def tool_turn(*uses: ToolUseBlock) -> ModelResponse:
    """Make a response asking for one or more tools."""
    return ModelResponse(content=[*uses], stop_reason="tool_use")


def answer(text: str) -> ModelResponse:
    """Make a plain end-of-turn response."""
    return ModelResponse(content=[TextBlock(text=text)], stop_reason="end_turn")


def script() -> list[ScriptedTurn | ModelResponse]:
    """Ask for addition and branch on its result."""
    return [
        tool_turn(use()),
        ScriptedTurn(response=answer("Five."), on_tool_error=answer("Denied.")),
    ]


class Resolver:
    """Keep permission requests and return or raise the given outcome."""

    def __init__(self, outcome: bool | BaseException) -> None:
        self.outcome = outcome
        self.requests: list[PermissionRequest] = []

    async def resolve(self, request: PermissionRequest) -> bool:
        """Record a request before supplying its scripted outcome."""
        self.requests.append(request)
        if isinstance(self.outcome, BaseException):
            raise self.outcome
        return self.outcome


def make_harness(
    turns: Sequence[ScriptedTurn | ModelResponse] = (),
    *,
    policy: Literal["allow", "ask", "deny"] = "allow",
    rules: Sequence[PermissionRule] = (),
    hooks: Sequence[Hook] = (),
    compaction: CompactionConfig | None = None,
    truncation: TruncationConfig | None = None,
    unknown: Literal["error_result", "stop"] = "error_result",
    enabled: Sequence[str] = ("add",),
    max_turns: int = 8,
    budget: int | None = None,
    tools: Iterable[Tool] | None = None,
    model: ModelAdapter | None = None,
    resolver: PermissionResolver | None = None,
    clock: FakeClock | None = None,
) -> Harness:
    """Build a harness with deterministic time, identity and tool configuration."""
    definition = HarnessDefinition(
        id="math",
        name="Math",
        context=ContextConfig(
            system_prompt="Be brief.",
            compaction=compaction or CompactionConfig(),
            truncation=truncation or TruncationConfig(),
        ),
        tools=ToolsConfig(enabled=list(enabled), on_unknown_tool=unknown, hooks=list(hooks)),
        permissions=PermissionsConfig(default=policy, rules=list(rules)),
        loop=LoopConfig(max_turns=max_turns, token_budget=budget),
    )
    return Harness(
        definition,
        model=model if model is not None else ScriptedModel(turns),
        tools=[FunctionTool(ADD_SPEC, add)] if tools is None else tools,
        permission_resolver=resolver,
        clock=clock or FakeClock(),
        run_id_factory=fixed_id,
    )


def request(*messages: Message) -> ModelRequest:
    """Create a request with the given history."""
    return ModelRequest(system="", messages=[*messages], tools=[], max_output_tokens=10)


def events_of[T: Event](run: RunResult, kind: type[T]) -> list[T]:
    """Read all events of one concrete kind in stream order."""
    return [event for event in run.events if isinstance(event, kind)]


def assert_trace(run: RunResult, clock: FakeClock, expected: str) -> None:
    """Check a complete trace with one clock tick at each node boundary."""
    assert [event.type for event in run.events] == expected.split()
    assert [event.seq for event in run.events] == list(range(len(run.events)))
    assert {event.run_id for event in run.events} == {"run-1"}
    assert [event.elapsed_ms for event in run.events] == [
        *range(0, 10 * (len(run.events) - 1), 10),
        10 * (len(run.events) - 2),
    ]
    assert clock.calls == len(run.events) - 1
