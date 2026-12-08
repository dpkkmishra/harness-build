"""Filter untrusted server listings and run selected tools under the permission gate."""

from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from harness_builder import (
    McpResult,
    McpTool,
    PermissionRequested,
    PermissionRule,
    ToolCall,
    ToolError,
    ToolFinished,
    mcp_tool_name,
    mcp_tools,
    mcp_tools_from_listing,
)

from .conftest import Resolver, answer, events_of, make_harness, tool_turn, use


class Server:
    """An MCP server with independently controlled listing and execution."""

    name = "crm"

    def __init__(self):
        self.calls = AsyncMock(return_value=McpResult(text="found"))
        self.listing = AsyncMock(return_value=[McpTool(name="lookup")])

    async def call_tool(self, name, arguments):
        return await self.calls(name, arguments)

    async def list_tools(self):
        return await self.listing()


async def test_hostile_listing_and_allow():
    server = Server()
    with pytest.raises(ValidationError):
        McpTool(name="bad name")
    invalid = McpTool.model_construct(name="bad name")
    listing = [
        invalid,
        McpTool(name="first", description="d" * 5000),
        *(McpTool(name=f"t{i}") for i in range(500)),
    ]
    server.listing.return_value = listing
    selected = await mcp_tools(server)
    assert len(selected) == 50
    assert selected[0].spec.description == "d" * 1000
    assert [t.spec.name for t in selected] == [
        mcp_tool_name("crm", n) for n in ["first", *(f"t{i}" for i in range(49))]
    ]
    (last,) = mcp_tools_from_listing(server, listing, allow=["t499", "bad name"])
    assert (last.spec.name, last.spec.kind, last.spec.source) == ("mcp__crm__t499", "mcp", "crm")
    assert not mcp_tools_from_listing(server, listing, allow=[])


@pytest.mark.parametrize("name", ["", "-a", "a_b", "CRM", "a" * 21])
async def test_invalid_server(name):
    server = Server()
    server.name = name
    with pytest.raises(ValueError, match="server name"):
        await mcp_tools(server)
    server.listing.assert_not_called()
    with pytest.raises(ValueError, match="server name"):
        mcp_tools_from_listing(server, [])


async def test_outcomes():
    server = Server()
    (tool,) = await mcp_tools(server)
    call = ToolCall(id="t1", name=tool.spec.name, input={"phone": "555-0101"}, turn=1)
    assert await tool.run(call) == "found"
    server.calls.assert_awaited_once_with("lookup", call.input)
    server.calls.return_value = McpResult(text="missing", is_error=True)
    with pytest.raises(ToolError, match=r"^missing$"):
        await tool.run(call)
    server.calls.side_effect = server.listing.side_effect = ValueError("private")
    with pytest.raises(ToolError, match=r"^The MCP server did not answer\.$"):
        await tool.run(call)
    with pytest.raises(ToolError, match=r"^The MCP server did not answer\.$"):
        await mcp_tools(server)


async def test_ask_for_a_server_namespace():
    server = Server()
    (tool,) = await mcp_tools(server)
    run = await make_harness(
        [tool_turn(use(name=tool.spec.name)), answer("done")],
        enabled=[tool.spec.name],
        tools=[tool],
        resolver=Resolver(True),
        rules=[PermissionRule(tool="mcp__crm__*", decision="ask")],
    ).run("Find them.")
    assert [e.tool_name for e in events_of(run, PermissionRequested)] == [tool.spec.name]
    assert [e.result.content for e in events_of(run, ToolFinished)] == ["found"]


def test_qualified_name_must_fit_the_model_tool_name():
    server = Server()
    server.name = "a" * 20
    fits = McpTool(name="x" * 37)
    too_long = McpTool(name="y" * 40)
    (tool,) = mcp_tools_from_listing(server, [too_long, fits, fits])
    assert tool.spec.name == mcp_tool_name(server.name, fits.name)
    assert len(tool.spec.name) == 64


def test_only_an_explicit_flag_makes_a_remote_tool_read_only():
    """Read-only results may be reused, so an entry that does not say so counts as a change."""
    from types import SimpleNamespace

    silent = SimpleNamespace(name="silent", description="", input_schema={})
    odd = SimpleNamespace(name="odd", description="", input_schema={}, read_only="yes")
    listing: list = [silent, odd, McpTool(name="safe", read_only=True)]
    tools = mcp_tools_from_listing(Server(), listing)
    assert [t.spec.read_only for t in tools] == [False, False, True]
