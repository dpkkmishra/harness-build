"""Exercise the official SDK over its in-process transport."""

from unittest.mock import AsyncMock, Mock

import pytest
from mcp import Client
from mcp.server.mcpserver import MCPServer
from mcp.types import CallToolResult, ImageContent, TextContent, ToolAnnotations

from harness_builder import McpResult, ToolFinished, mcp_tools
from harness_builder.adapters.mcp import McpClientServer

from .conftest import answer, events_of, make_harness, tool_turn, use


async def test_live_sdk():
    server = MCPServer("arithmetic")

    @server.tool(annotations=ToolAnnotations(read_only_hint=True))
    def add(a: int, b: int) -> str:
        """Add two integers."""
        return str(a + b)

    @server.tool()
    def picture() -> CallToolResult:
        """Return several items."""
        return CallToolResult(
            content=[
                TextContent(text="first"),
                ImageContent(data="YQ==", mime_type="image/png"),
                TextContent(text="last"),
            ]
        )

    async with Client(server) as client:
        adapter = McpClientServer("arithmetic", client)
        listing = {t.name: t for t in await adapter.list_tools()}
        assert set(listing) == {"add", "picture"}
        assert listing["add"].read_only and not listing["picture"].read_only
        assert listing["add"].description == "Add two integers."
        assert listing["add"].input_schema["required"] == ["a", "b"]
        assert await adapter.call_tool("add", {"a": 1, "b": 2}) == McpResult(text="3")
        assert (await adapter.call_tool("add", {})).is_error
        assert (await adapter.call_tool("unknown", {})).is_error
        assert await adapter.call_tool("picture", {}) == McpResult(
            text="first\n[image content omitted]\nlast"
        )
        (tool,) = await mcp_tools(adapter, allow=["add"])
        run = await make_harness(
            [tool_turn(use(name=tool.spec.name)), answer("done")],
            tools=[tool],
            enabled=[tool.spec.name],
        ).run("Add.")
        assert [e.result.content for e in events_of(run, ToolFinished)] == ["5"]


@pytest.mark.parametrize(
    ("value", "error", "expected"),
    [
        (object(), None, "The MCP server asked for input this harness cannot give."),
        (None, RuntimeError("private cause"), "RuntimeError"),
    ],
)
async def test_unexpected_sdk_outcomes(value, error, expected):
    client = Mock(call_tool=AsyncMock(return_value=value, side_effect=error))
    assert await McpClientServer("crm", client).call_tool("read", {}) == McpResult(
        text=expected, is_error=True
    )
