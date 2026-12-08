"""Model-facing tool descriptions and workspace-bound implementations."""

from collections.abc import Callable
from typing import cast

from ..actions import api_tools
from ..mcp import mcp_tools_from_listing
from ..skills import Skill
from ..tools import FunctionTool, Tool, ToolCall, ToolError, ToolRegistry, ToolSpec
from ._schema import string_inputs
from .apis import CLINIC_ACTIONS
from .calculator import CalculatorError, calculate
from .delivery_tests import delivery_tests
from .docs import search_documents
from .skills import DEMO_SKILLS
from .workspace import DemoWorkspace, WorkspaceError


def _spec(name: str, description: str, *required: str, optional: tuple[str, ...] = ()) -> ToolSpec:
    return ToolSpec(
        name=name,
        read_only=name
        in {
            "calculator",
            "list_files",
            "read_file",
            "search_docs",
            "list_notes",
            "current_time",
            "run_tests",
        },
        description=description,
        input_schema=string_inputs(*required, optional=optional),
    )


_FUNCTION_SPECS = (
    _spec("calculator", "Evaluate an arithmetic expression.", "expression"),
    _spec(
        "list_files", "List the paths and sizes of files matching a prefix.", optional=("prefix",)
    ),
    _spec("read_file", "Read the contents of one workspace file.", "path"),
    _spec(
        "write_file",
        "Create or replace a workspace file with the supplied text.",
        "path",
        "content",
    ),
    _spec("delete_file", "Delete a workspace file.", "path"),
    _spec("search_docs", "Find reference documents that match the words in a query.", "query"),
    _spec("add_note", "Save a numbered note in the workspace.", "text"),
    _spec("list_notes", "List saved notes in the order they were added."),
    _spec("current_time", "Return the fixed date and time of the workspace."),
    _spec("run_tests", "Check average delivery days for empty and nonempty orders."),
)


def _bind(spec: ToolSpec, function: Callable[..., str]) -> FunctionTool:
    properties = cast(dict[str, object], spec.input_schema["properties"])
    required = cast(list[str], spec.input_schema["required"])

    def invoke(call: ToolCall) -> str:
        arguments: dict[str, str] = {}
        for key, value in call.input.items():
            if key not in properties:
                raise ToolError(f"Unexpected argument: {key}")
            if not isinstance(value, str):
                raise ToolError(f"Expected a string for {key}.")
            arguments[key] = value
        for key in required:
            if key not in arguments:
                raise ToolError(f"Missing argument: {key}")
        try:
            return function(**arguments)
        except (CalculatorError, WorkspaceError) as exc:
            raise ToolError(str(exc)) from exc

    return FunctionTool(spec, invoke)


def _service_tools(workspace: DemoWorkspace) -> list[Tool]:
    return [
        *api_tools(workspace.clinic, CLINIC_ACTIONS),
        *mcp_tools_from_listing(workspace.crm, workspace.crm.tools),
    ]


DEMO_TOOL_SPECS = (
    *_FUNCTION_SPECS,
    *(tool.spec for tool in _service_tools(DemoWorkspace(seed=False))),
)


def demo_tools(workspace: DemoWorkspace) -> ToolRegistry:
    """Bind the demo tools to one workspace."""

    def list_files(prefix: str = "") -> str:
        files = workspace.list_files(prefix)
        return "\n".join(f"{path} ({size} characters)" for path, size in files) or "No files."

    def write_file(path: str, content: str) -> str:
        workspace.write_file(path, content)
        return f"Wrote {len(content)} characters to {path}."

    def delete_file(path: str) -> str:
        workspace.delete_file(path)
        return f"Deleted {path}."

    def search_docs(query: str) -> str:
        docs = search_documents(query)
        return "\n\n".join(f"{doc.title}: {doc.text}" for doc in docs) or "No matching documents."

    def list_notes() -> str:
        notes = enumerate(workspace.list_notes(), start=1)
        return "\n".join(f"{number}. {text}" for number, text in notes) or "No notes."

    functions: dict[str, Callable[..., str]] = {
        "calculator": calculate,
        "list_files": list_files,
        "read_file": workspace.read_file,
        "write_file": write_file,
        "delete_file": delete_file,
        "search_docs": search_docs,
        "add_note": lambda text: f"Saved note {workspace.add_note(text)}.",
        "list_notes": list_notes,
        "current_time": lambda: workspace.now,
        "run_tests": lambda: delivery_tests(workspace.read_file("src/app.py")),
    }
    return ToolRegistry(
        [
            *(_bind(spec, functions[spec.name]) for spec in _FUNCTION_SPECS),
            *_service_tools(workspace),
        ]
    )


def demo_skills() -> tuple[Skill, ...]:
    """Return the skills available to register in a demo harness."""
    return DEMO_SKILLS
