"""Tool contracts, callable adaptation, and lookup by name."""

from collections.abc import Awaitable, Callable, Iterable, Sequence
from typing import Annotated, Literal, Protocol

from pydantic import Field, JsonValue

from ._model import Model

ToolName = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")]
type ToolKind = Literal["function", "api", "mcp", "skill", "plan", "agent"]
RESERVED_TOOLS = frozenset({"delegate", "load_skill", "update_plan"})


class ToolSpec(Model):
    """The tool description and JSON Schema offered to a model."""

    name: ToolName
    description: str
    input_schema: dict[str, JsonValue]
    read_only: bool = False
    kind: ToolKind = "function"
    source: str | None = Field(default=None, max_length=80)


class ToolCall(Model):
    """Arguments and conversation coordinates of a single tool use."""

    id: str
    name: str
    input: dict[str, JsonValue]
    turn: int


class ToolError(Exception):
    """A tool failure whose message can be returned to the model."""


class Tool(Protocol):
    """A named operation available to the harness."""

    spec: ToolSpec

    async def run(self, call: ToolCall) -> str:
        """Run the operation and return its result text."""
        ...


class FunctionTool:
    """Expose a synchronous or asynchronous callable as a tool."""

    def __init__(self, spec: ToolSpec, fn: Callable[[ToolCall], str | Awaitable[str]]) -> None:
        self.spec = spec
        self._fn = fn

    async def run(self, call: ToolCall) -> str:
        """Invoke the callable and await its result when necessary."""
        result = self._fn(call)
        if isinstance(result, str):
            return result
        return await result


class ToolRegistry:
    """Look up tools and build ordered lists of model-facing specs."""

    def __init__(self, tools: Iterable[Tool] = ()) -> None:
        self._tools: dict[str, Tool] = {}
        for tool in tools:
            self.register(tool)

    def register(self, tool: Tool) -> None:
        """Register a tool under its unique spec name."""
        if tool.spec.name in self._tools:
            raise ValueError(f"Duplicate tool: {tool.spec.name}")
        self._tools[tool.spec.name] = tool

    def get(self, name: str) -> Tool | None:
        """Look up a tool by name."""
        return self._tools.get(name)

    def specs(self, names: Sequence[str]) -> list[ToolSpec]:
        """Return registered specs in the requested order."""
        return [self._tools[name].spec for name in names if name in self._tools]

    def __contains__(self, name: object) -> bool:
        """Return whether a tool with this name is registered."""
        return name in self._tools

    def __len__(self) -> int:
        """Return the number of registered tools."""
        return len(self._tools)
