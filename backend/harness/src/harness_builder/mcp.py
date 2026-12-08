"""Expose tools from an MCP server without depending on a specific transport."""

import re
from collections.abc import Sequence
from typing import Protocol

from pydantic import Field, JsonValue

from ._model import Model
from .tools import FunctionTool, Tool, ToolCall, ToolError, ToolSpec

_SERVER_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,19}")
_TOOL_PATTERN = r"^[a-zA-Z0-9_-]{1,40}$"


def _empty_schema() -> dict[str, JsonValue]:
    return {"type": "object", "properties": {}}


class McpTool(Model):
    """A tool in a server's listing, before namespacing."""

    name: str = Field(pattern=_TOOL_PATTERN)
    read_only: bool = False
    description: str = ""
    input_schema: dict[str, JsonValue] = Field(default_factory=_empty_schema)


class McpResult(Model):
    """The text and outcome of a remote tool call."""

    text: str
    is_error: bool = False


class McpServer(Protocol):
    """A named provider of MCP tool descriptions and results."""

    name: str

    async def list_tools(self) -> Sequence[McpTool]:
        """List the tools advertised by this server."""
        ...

    async def call_tool(self, name: str, arguments: dict[str, JsonValue]) -> McpResult:
        """Call a tool using its original name."""
        ...


def _check_server(name: str) -> None:
    if not isinstance(name, str) or not _SERVER_NAME.fullmatch(name):
        raise ValueError("Invalid MCP server name.")


def mcp_tool_name(server: str, tool: str) -> str:
    """Return the qualified name offered to the model."""
    return f"mcp__{server}__{tool}"


def _bind(server: McpServer, tool: McpTool, name: str) -> Tool:
    async def run(call: ToolCall) -> str:
        try:
            result = await server.call_tool(tool.name, call.input)
        except Exception:
            raise ToolError("The MCP server did not answer.") from None
        if result.is_error:
            raise ToolError(result.text)
        return result.text

    return FunctionTool(
        ToolSpec(
            name=name,
            description=tool.description[:1000],
            input_schema=tool.input_schema,
            # Only an explicit yes counts: read-only results may be reused.
            read_only=getattr(tool, "read_only", False) is True,
            kind="mcp",
            source=server.name,
        ),
        run,
    )


def mcp_tools_from_listing(
    server: McpServer, tools: Sequence[McpTool], *, allow: Sequence[str] | None = None
) -> list[Tool]:
    """Expose at most fifty distinct valid tools, optionally selected by their remote names."""
    _check_server(server.name)
    allowed = None if allow is None else set(allow)
    selected: dict[str, Tool] = {}
    for tool in tools:
        if not isinstance(tool.name, str) or not re.fullmatch(_TOOL_PATTERN, tool.name):
            continue
        if allowed is not None and tool.name not in allowed:
            continue
        name = mcp_tool_name(server.name, tool.name)
        # ToolSpec and ToolsConfig both cap the complete model-facing name at 64.
        if len(name) > 64 or name in selected:
            continue
        selected[name] = _bind(server, tool, name)
        if len(selected) == 50:
            break
    return list(selected.values())


async def mcp_tools(server: McpServer, *, allow: Sequence[str] | None = None) -> list[Tool]:
    """Discover and bind tools on an MCP server."""
    _check_server(server.name)
    try:
        listing = await server.list_tools()
    except Exception:
        raise ToolError("The MCP server did not answer.") from None
    return mcp_tools_from_listing(server, listing, allow=allow)
