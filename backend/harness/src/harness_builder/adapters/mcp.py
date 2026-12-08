"""Bridge an open official MCP client to the Harness Builder server contract."""

from pydantic import JsonValue, ValidationError

try:
    from mcp import Client
    from mcp.types import CallToolResult
except ImportError as exc:
    raise ImportError("To use the MCP adapter, install harness-builder[mcp].") from exc

from ..mcp import McpResult, McpTool


class McpClientServer:
    """An MCP server reached through an open `mcp.Client`.

    The caller opens and closes the client.
    """

    def __init__(self, name: str, client: Client) -> None:
        self.name = name
        self._client = client

    async def list_tools(self) -> list[McpTool]:
        """Translate valid entries from the SDK's listing."""
        listing = await self._client.list_tools()
        tools = []
        for entry in listing.tools:
            try:
                tools.append(
                    McpTool(
                        name=entry.name,
                        read_only=bool(entry.annotations and entry.annotations.read_only_hint),
                        description=(entry.description or "")[:1000],
                        input_schema=entry.input_schema,
                    )
                )
            except ValidationError:
                continue
        return tools

    async def call_tool(self, name: str, arguments: dict[str, JsonValue]) -> McpResult:
        """Return text content and bounded descriptions of other content types."""
        try:
            result = await self._client.call_tool(name, arguments)
        except Exception as exc:
            return McpResult(text=type(exc).__name__, is_error=True)
        if not isinstance(result, CallToolResult):
            return McpResult(
                text="The MCP server asked for input this harness cannot give.", is_error=True
            )
        text = "\n".join(
            item.text if item.type == "text" else f"[{item.type} content omitted]"
            for item in result.content
        )
        return McpResult(text=text, is_error=result.is_error)
