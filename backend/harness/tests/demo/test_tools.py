"""The demo tools validate their declared inputs and return plain text."""

import pytest
from pydantic import JsonValue

from harness_builder import ToolCall, ToolError, ToolRegistry
from harness_builder.demo import DEMO_TOOL_SPECS, DemoWorkspace, demo_tools, search_documents

_INPUTS = {
    "calculator": (["expression"], []),
    "list_files": ([], ["prefix"]),
    "read_file": (["path"], []),
    "write_file": (["path", "content"], []),
    "delete_file": (["path"], []),
    "search_docs": (["query"], []),
    "add_note": (["text"], []),
    "list_notes": ([], []),
    "current_time": ([], []),
    "run_tests": ([], []),
}


async def _run(tools: ToolRegistry, name: str, **arguments: JsonValue) -> str:
    tool = tools.get(name)
    assert tool is not None
    return await tool.run(ToolCall(id="t1", name=name, input=arguments, turn=1))


def test_all_schemas() -> None:
    """The ordered schemas declare every required and optional string."""
    function_specs = [spec for spec in DEMO_TOOL_SPECS if spec.kind == "function"]
    assert [spec.name for spec in function_specs] == list(_INPUTS)
    assert demo_tools(DemoWorkspace()).specs(list(_INPUTS)) == function_specs
    for spec in function_specs:
        required, optional = _INPUTS[spec.name]
        assert spec.input_schema == {
            "type": "object",
            "properties": {key: {"type": "string"} for key in (*required, *optional)},
            "required": required,
            "additionalProperties": False,
        }


async def test_reads_and_writes_share_one_workspace() -> None:
    """File and note outputs reflect earlier calls to the same registry."""
    tools = demo_tools(DemoWorkspace(seed=False))
    assert await _run(tools, "current_time") == "2026-01-15T09:30:00Z"
    assert await _run(tools, "calculator", expression="6 * 7") == "42"
    assert await _run(tools, "list_files") == "No files."
    assert await _run(tools, "write_file", path="b", content="été") == "Wrote 3 characters to b."
    assert await _run(tools, "write_file", path="a", content="hi") == "Wrote 2 characters to a."
    assert await _run(tools, "read_file", path="b") == "été"
    assert await _run(tools, "list_files") == "a (2 characters)\nb (3 characters)"
    assert await _run(tools, "list_files", prefix="a") == "a (2 characters)"
    assert await _run(tools, "delete_file", path="a") == "Deleted a."
    assert await _run(tools, "list_files", prefix="a") == "No files."
    assert await _run(tools, "list_notes") == "No notes."
    assert await _run(tools, "add_note", text="First.") == "Saved note 1."
    assert await _run(tools, "add_note", text="Second.") == "Saved note 2."
    assert await _run(tools, "list_notes") == "1. First.\n2. Second."


async def test_document_results() -> None:
    """Each matching document occupies a paragraph."""
    tools = demo_tools(DemoWorkspace())
    docs = search_documents("the")
    assert len(docs) == 3
    assert await _run(tools, "search_docs", query="the") == "\n\n".join(
        f"{doc.title}: {doc.text}" for doc in docs
    )
    assert await _run(tools, "search_docs", query="zzz") == "No matching documents."


@pytest.mark.parametrize("name", _INPUTS)
async def test_argument_validation(name: str) -> None:
    """Check omitted, mistyped and extra fields before executing any tool."""
    tools = demo_tools(DemoWorkspace())
    required, optional = _INPUTS[name]
    args: dict[str, JsonValue] = dict.fromkeys(required, "text")
    for key in required:
        with pytest.raises(ToolError, match=f"^Missing argument: {key}$"):
            await _run(tools, name, **{k: v for k, v in args.items() if k != key})
    for key in (*required, *optional):
        with pytest.raises(ToolError, match=f"^Expected a string for {key}\\.$"):
            await _run(tools, name, **{**args, key: 1})
    with pytest.raises(ToolError, match=r"^Unexpected argument: extra$"):
        await _run(tools, name, **args, extra=True)


async def test_domain_errors_keep_their_message() -> None:
    """Expected failures cross the tool boundary as ToolError instances."""
    tools = demo_tools(DemoWorkspace())
    with pytest.raises(ToolError, match=r"^Cannot divide by zero\.$"):
        await _run(tools, "calculator", expression="1 / 0")
    with pytest.raises(ToolError, match=r"^No such file: missing$"):
        await _run(tools, "read_file", path="missing")


@pytest.mark.parametrize(
    ("body", "passed"),
    [
        ("if not orders:\n        return 0\n    return 12 / len(orders)", True),
        ("return 12 / len(orders) if orders else 0", True),
        ("if len(orders) == 0:\n        return 0\n    return 12 / len(orders)", True),
        ("return 12 / len(orders)\n    if not orders:\n        return 0", False),
        ("return helper(orders)", False),
        ("# if not orders: return 0\n    return 12 / len(orders)", False),
    ],
)
async def test_delivery_check_parses_the_function(body, passed):
    ws = DemoWorkspace()
    tools = demo_tools(ws)
    with pytest.raises(ToolError, match=r"average_delivery_days.*division by zero"):
        await _run(tools, "run_tests")
    ws.write_file(
        "src/app.py",
        "raise RuntimeError('never run this module')\n"
        "def helper(orders): return 12 / len(orders)\n"
        f"def average_delivery_days(orders):\n    {body}\n",
    )
    if passed:
        assert await _run(tools, "run_tests") == "2 passed"
    else:
        with pytest.raises(ToolError, match="average_delivery_days"):
            await _run(tools, "run_tests")


@pytest.mark.parametrize(("source", "reason"), [("def @", "parse"), ("x = 3", "missing")])
async def test_delivery_check_handles_incomplete_files(source, reason):
    ws = DemoWorkspace()
    ws.write_file("src/app.py", source)
    with pytest.raises(ToolError, match=reason):
        await _run(demo_tools(ws), "run_tests")
