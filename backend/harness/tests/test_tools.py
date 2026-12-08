"""Tool specification, registry and callable contracts."""

import pytest
from pydantic import ValidationError

from harness_builder import FunctionTool, ToolCall, ToolRegistry, ToolSpec

from .conftest import ADD_SPEC, add


@pytest.mark.parametrize("name", ["", "two words", "dotted.name", "a" * 65])
def test_invalid_names(name: str) -> None:
    """Tool names must fit the length limit and identifier alphabet."""
    with pytest.raises(ValidationError):
        ToolSpec(name=name, description="", input_schema={})


def test_registry_preserves_selection_order() -> None:
    """Spec selection retains order and registration enforces unique names."""
    first = FunctionTool(ADD_SPEC, add)
    other = FunctionTool(ToolSpec(name="B_0-", description="", input_schema={}), add)
    registry = ToolRegistry(iter([first, other]))
    assert "add" in registry and "missing" not in registry and len(registry) == 2
    assert registry.get("add") is first
    assert registry.get("missing") is None
    assert registry.specs(["B_0-", "missing", "add", "add"]) == [other.spec, ADD_SPEC, ADD_SPEC]
    with pytest.raises(ValueError, match="Duplicate tool: add"):
        registry.register(first)


async def test_sync_and_async_callables() -> None:
    """Both kinds of callable receive the entire tool call."""
    call = ToolCall(id="a", name="add", input={"a": 2, "b": 3}, turn=1)

    async def async_add(received: ToolCall) -> str:
        assert received is call
        return add(received)

    for fn in [add, async_add]:
        assert await FunctionTool(ADD_SPEC, fn).run(call) == "5"
