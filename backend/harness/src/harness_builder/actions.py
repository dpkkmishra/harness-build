"""Expose declared HTTP actions through an application-supplied client."""

import json
import re
from collections.abc import Sequence
from typing import Literal, Protocol, Self
from urllib.parse import quote

from pydantic import Field, JsonValue, model_validator

from ._model import Model
from .tools import FunctionTool, Tool, ToolCall, ToolError, ToolName, ToolSpec

_PLACEHOLDER = re.compile(r"\{([a-z_][a-z0-9_]*)\}")


class ApiAction(Model):
    """A tool backed by a fixed HTTP method and a path template."""

    name: ToolName
    description: str = Field(min_length=1, max_length=1000)
    read_only: bool | None = None
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE"]
    path: str = Field(pattern=r"^/", max_length=200)
    input_schema: dict[str, JsonValue]

    @model_validator(mode="after")
    def _check_placeholders(self) -> Self:
        literal = _PLACEHOLDER.sub("", self.path)
        if "{" in literal or "}" in literal:
            raise ValueError("Invalid path placeholder.")
        properties = self.input_schema.get("properties")
        for name in _PLACEHOLDER.findall(self.path):
            if not isinstance(properties, dict) or name not in properties:
                raise ValueError(f"Path placeholder has no input property: {name}")
        return self


class ApiResponse(Model):
    """The HTTP status and optional JSON payload returned by the client."""

    status: int = Field(ge=100, le=599)
    body: JsonValue = None


class ApiClient(Protocol):
    """A named client that owns the endpoint and transport for its actions."""

    name: str

    async def request(
        self, method: str, path: str, *, query: dict[str, str], body: dict[str, JsonValue] | None
    ) -> ApiResponse:
        """Send a request to this client's API."""
        ...


def _scalar(name: str, value: JsonValue) -> str:
    if isinstance(value, list | dict):
        raise ToolError(f"Expected a scalar for {name}.")
    return str(value)


def _api_tool(client: ApiClient, action: ApiAction) -> Tool:
    async def run(call: ToolCall) -> str:
        remaining = call.input.copy()

        def substitute(match: re.Match[str]) -> str:
            name = match[1]
            if name not in call.input:
                raise ToolError(f"Missing path argument: {name}")
            remaining.pop(name, None)
            value = _scalar(name, call.input[name])
            # An empty value or a dot segment would let the path point somewhere else.
            if value in ("", ".", ".."):
                raise ToolError(f"Invalid path argument: {name}")
            return quote(value, safe="")

        path = _PLACEHOLDER.sub(substitute, action.path)
        query: dict[str, str] = {}
        body = None
        if action.method in ("GET", "DELETE"):
            query = {name: _scalar(name, value) for name, value in remaining.items()}
        else:
            body = remaining
        try:
            response = await client.request(action.method, path, query=query, body=body)
        except Exception:
            raise ToolError("The API did not answer.") from None
        text = f"HTTP {response.status}"
        if response.body is not None:
            text += "\n" + json.dumps(response.body, separators=(",", ":"), ensure_ascii=False)
        if response.status >= 400:
            raise ToolError(text)
        return text

    spec = ToolSpec(
        name=action.name,
        description=action.description,
        input_schema=action.input_schema,
        read_only=action.method == "GET" if action.read_only is None else action.read_only,
        kind="api",
        source=client.name,
    )
    return FunctionTool(spec, run)


def api_tools(client: ApiClient, actions: Sequence[ApiAction]) -> list[Tool]:
    """Bind each declared action to the given client in declaration order."""
    return [_api_tool(client, action) for action in actions]
