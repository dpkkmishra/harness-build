"""HTTP action templates, request binding and the client error boundary."""

from unittest.mock import AsyncMock
from urllib.parse import quote

import pytest
from pydantic import ValidationError

from harness_builder import ApiAction, ApiResponse, ToolCall, ToolError, api_tools


class Client:
    """Capture requests made by the action."""

    name = "clinic-api"

    def __init__(self):
        self.requests = AsyncMock(return_value=ApiResponse(status=204))

    async def request(self, method, path, *, query, body):
        return await self.requests(method, path, query=query, body=body)


def action(**overrides):
    return ApiAction.model_validate(
        {
            "name": "fetch",
            "description": "Fetch an item.",
            "method": "GET",
            "path": "/items/{id}/{id}",
            "input_schema": {"properties": {"id": {}}},
            **overrides,
        }
    )


def call(**inputs):
    return ToolCall(id="t1", name="fetch", turn=1, input=inputs)


@pytest.mark.parametrize(
    "path",
    [
        "",
        "items",
        "https://example.test/a",
        "/" + "a" * 200,
        "/{absent}",
        "/{a.b}",
        "/{ID}",
        "/{0}",
        "/{}",
        "/{id",
        "/x}",
        "/{{id}}",
    ],
)
def test_invalid_action_path(path):
    with pytest.raises(ValidationError):
        action(path=path)


@pytest.mark.parametrize("value", ["../x", "a/b", "%2e%2e", "two words", "茶", 13])
async def test_path_is_segment_encoded(value):
    client = Client()
    (tool,) = api_tools(client, [action()])
    assert (tool.spec.kind, tool.spec.source) == ("api", "clinic-api")
    await tool.run(call(id=value, page=2))
    encoded = quote(str(value), safe="")
    client.requests.assert_awaited_once_with(
        "GET", f"/items/{encoded}/{encoded}", query={"page": "2"}, body=None
    )
    assert client.requests.await_args is not None
    assert len(client.requests.await_args.args[1].split("/")) == 4


@pytest.mark.parametrize("method", ["GET", "DELETE", "POST", "PUT", "PATCH"])
async def test_remaining_arguments_and_response(method):
    client = Client()
    client.requests.return_value = ApiResponse(status=201, body={"saved": [1, True]})
    (tool,) = api_tools(client, [action(method=method)])
    query, body = ({"x": "3"}, None) if method in ("GET", "DELETE") else ({}, {"x": [3]})
    assert (
        await tool.run(call(id="a", x=3 if body is None else [3])) == 'HTTP 201\n{"saved":[1,true]}'
    )
    client.requests.assert_awaited_once_with(method, "/items/a/a", query=query, body=body)


@pytest.mark.parametrize(
    "inputs",
    [
        {},
        {"id": []},
        {"id": {}},
        {"id": "x", "q": []},
        {"id": "x", "q": {}},
        # An empty value or a dot segment would point the request at another path.
        {"id": ""},
        {"id": "."},
        {"id": ".."},
    ],
)
async def test_invalid_arguments_never_reach_the_client(inputs):
    client = Client()
    (tool,) = api_tools(client, [action()])
    with pytest.raises(ToolError):
        await tool.run(call(**inputs))
    client.requests.assert_not_awaited()


async def test_failed_status_and_exception():
    client = Client()
    (tool,) = api_tools(client, [action()])
    assert await tool.run(call(id=0)) == "HTTP 204"
    client.requests.return_value = ApiResponse(status=409, body={"error": "taken"})
    with pytest.raises(ToolError) as failed:
        await tool.run(call(id=0))
    assert str(failed.value) == 'HTTP 409\n{"error":"taken"}'
    client.requests.side_effect = RuntimeError("private")
    with pytest.raises(ToolError, match=r"^The API did not answer\.$"):
        await tool.run(call(id=0))


@pytest.mark.parametrize(
    ("method", "hint", "expected"),
    [("GET", None, True), ("POST", None, False), ("GET", False, False), ("POST", True, True)],
)
def test_read_only_default_and_override(method, hint, expected):
    (tool,) = api_tools(Client(), [action(method=method, read_only=hint)])
    assert tool.spec.read_only is expected
