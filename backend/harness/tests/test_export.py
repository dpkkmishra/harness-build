"""Exports must be faithful, and must stay well formed whatever text a definition holds."""

import ast
import builtins
import inspect
import json
import re
import runpy
from pathlib import Path

import pytest

from harness_builder import (
    BlockHook,
    CompactionConfig,
    ContextConfig,
    HarnessDefinition,
    LogHook,
    LoopConfig,
    PermissionRule,
    PermissionsConfig,
    RedactHook,
    ToolsConfig,
    ToolSpec,
    TruncationConfig,
    export_definition,
    to_json,
    to_markdown,
    to_python,
)

# Text chosen to break out of a docstring, a comment, a string literal, a table
# cell, an inline code span and a fenced block.
HOSTILE = (
    '"""\nimport builtins\nbuiltins.HARNESS_BUILDER_PWNED = True\n"""  \\ \' " {x} | `` ```` # <b>'
)


def full_definition() -> HarnessDefinition:
    """Every optional part switched on."""
    return HarnessDefinition(
        id="full",
        name="Full harness",
        description="Shows every part.",
        context=ContextConfig(
            system_prompt="You review code.\nYou may only read.",
            compaction=CompactionConfig(enabled=True, trigger_tokens=1200),
            truncation=TruncationConfig(enabled=True, max_result_chars=1500),
        ),
        tools=ToolsConfig(
            enabled=["list_files", "read_file"],
            on_unknown_tool="stop",
            hooks=[
                LogHook(when="before_tool", message="Tool call started"),
                BlockHook(tool="read_file", field="path", pattern="secrets/*"),
                RedactHook(terms=["Falcon", "Kestrel"], detect=["email", "secret_key"]),
                LogHook(when="after_tool"),
            ],
        ),
        permissions=PermissionsConfig(
            default="ask",
            rules=[
                PermissionRule(tool="read_file", decision="allow"),
                PermissionRule(tool="read_file", field="path", pattern="*.env", decision="deny"),
            ],
        ),
        loop=LoopConfig(max_turns=6, token_budget=20000),
    )


def hostile_definition() -> HarnessDefinition:
    """Hostile text in every free-text field, and awkward tool names."""
    return HarnessDefinition(
        id="hostile",
        name=HOSTILE[:80],
        description=HOSTILE,
        context=ContextConfig(system_prompt=HOSTILE),
        tools=ToolsConfig(
            enabled=["class", "1st", "a-b", "a_b", "read_file"],
            hooks=[
                LogHook(when="before_tool", message=HOSTILE),
                BlockHook(field="pa|th", pattern=HOSTILE, message=HOSTILE),
                RedactHook(terms=[HOSTILE, "a|b"], replacement="`|`"),
            ],
        ),
        permissions=PermissionsConfig(
            rules=[PermissionRule(tool="a-b", field="x|y", pattern=HOSTILE, decision="ask")]
        ),
    )


DEFINITIONS = [
    HarnessDefinition(id="plain", name="Plain"),
    full_definition(),
    hostile_definition(),
]


def run_script(source: str, folder: Path) -> dict[str, object]:
    """Save an exported script and load it as a module would be; return its globals."""
    path = folder / "exported.py"
    path.write_text(source)
    return runpy.run_path(str(path), run_name="exported")


@pytest.mark.parametrize("definition", DEFINITIONS, ids=lambda d: d.id)
def test_json_round_trips(definition: HarnessDefinition) -> None:
    text = to_json(definition)
    assert text.endswith("}\n")
    assert HarnessDefinition.model_validate_json(text) == definition
    assert list(json.loads(text)) == list(HarnessDefinition.model_fields)


@pytest.mark.parametrize("definition", DEFINITIONS, ids=lambda d: d.id)
async def test_python_script_rebuilds_the_definition_and_runs(
    definition: HarnessDefinition, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    namespace = run_script(to_python(definition), tmp_path)
    assert namespace["DEFINITION"] == definition
    tools = namespace.get("TOOLS", [])
    assert isinstance(tools, list)
    assert [tool.spec.name for tool in tools] == definition.tools.enabled
    main = namespace["main"]
    assert callable(main)
    running = main()
    assert inspect.isawaitable(running)
    await running
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "0 run_started"
    assert lines[-1].endswith("run_finished")


def test_python_script_contains_no_code_from_the_definition(tmp_path: Path) -> None:
    """Hostile text reaches the script only inside string literals."""
    source = to_python(hostile_definition())
    module = ast.parse(source)
    kinds = [type(node).__name__ for node in module.body]
    assert kinds == [
        "Expr",  # the docstring
        "Import",
        "ImportFrom",
        "Assign",  # DEFINITION
        *["FunctionDef"] * 5,
        "Assign",  # TOOLS
        "Assign",  # MODEL
        "AsyncFunctionDef",
        "If",
    ]
    imported = [
        alias.name
        for node in ast.walk(module)
        if isinstance(node, ast.Import | ast.ImportFrom)
        for alias in node.names
    ]
    assert "builtins" not in imported
    assert not hasattr(builtins, "HARNESS_BUILDER_PWNED")
    run_script(source, tmp_path)
    assert not hasattr(builtins, "HARNESS_BUILDER_PWNED")


def test_python_function_names_are_valid_and_unique() -> None:
    module = ast.parse(to_python(hostile_definition()))
    names = [node.name for node in module.body if isinstance(node, ast.FunctionDef)]
    assert names == ["tool_1", "tool_2", "tool_3", "tool_4", "tool_5"]


def test_python_script_uses_supplied_tool_specs(tmp_path: Path) -> None:
    spec = ToolSpec(
        name="read_file",
        description="Read one file.",
        input_schema={"type": "object", "properties": {"path": {"type": "string"}}},
    )
    namespace = run_script(to_python(full_definition(), specs=[spec]), tmp_path)
    tools = namespace["TOOLS"]
    assert isinstance(tools, list)
    assert tools[1].spec == spec
    assert tools[0].spec.description == "Describe what this tool does, for the model."


def test_python_script_without_tools_has_no_tool_section() -> None:
    source = to_python(HarnessDefinition(id="plain", name="Plain"))
    assert "TOOLS" not in source
    assert "FunctionTool" not in source


def outside_fences(markdown: str) -> list[str]:
    """Return the lines that are not inside a fenced block."""
    lines, fence = [], None
    for line in markdown.splitlines():
        marker = re.match(r"^(`{3,})", line)
        if fence is None and marker:
            fence = marker.group(1)
        elif fence is not None and line == fence:
            fence = None
        elif fence is None:
            lines.append(line)
    assert fence is None, "a fenced block was never closed"
    return lines


EXPECTED_HEADINGS = [
    "## At a glance",
    "## How one turn runs",
    "## Context",
    "### System prompt",
    "### Compaction",
    "### Tool result truncation",
    "## Model",
    "## Tools",
    "### Hooks",
    "## Skills",
    "## Permissions",
    "## Loop limits",
    "## Rebuild it with Harness Builder",
    "## Rebuild it on another platform",
    "## Definition",
]


@pytest.mark.parametrize("definition", DEFINITIONS, ids=lambda d: d.id)
def test_markdown_structure_survives_any_text(definition: HarnessDefinition) -> None:
    markdown = to_markdown(definition)
    lines = outside_fences(markdown)
    headings = [line for line in lines if line.startswith("#")]
    assert headings[0].startswith("# ")
    assert headings[1:] == EXPECTED_HEADINGS
    # Raw HTML may appear only inside an inline code span, where it is inert.
    without_code = re.sub(r"(`+)(?:(?!\1).)+\1", "", "\n".join(lines))
    assert "<b>" not in without_code
    for line in lines:
        if line.startswith("|"):
            cells = re.findall(r"(?<!\\)\|", line)
            assert len(cells) in {3, 5, 6}, line


@pytest.mark.parametrize("definition", DEFINITIONS, ids=lambda d: d.id)
def test_markdown_ends_with_a_loadable_definition(definition: HarnessDefinition) -> None:
    markdown = to_markdown(definition)
    body = markdown.split("## Definition\n", 1)[1].strip().splitlines()
    fence = body[-1]
    assert set(fence) == {"`"}
    assert len(fence) >= 3
    assert body[0] == f"{fence}json"
    assert HarnessDefinition.model_validate_json("\n".join(body[1:-1])) == definition


def test_markdown_fences_the_system_prompt_with_a_longer_fence() -> None:
    markdown = to_markdown(hostile_definition())
    section = markdown.split("### System prompt\n", 1)[1].split("### Compaction", 1)[0]
    fenced = section.strip().splitlines()
    assert fenced[0] == "`````text"
    assert fenced[-1] == "`````"
    assert "\n".join(fenced[1:-1]) == HOSTILE


def test_markdown_describes_each_part() -> None:
    markdown = to_markdown(full_definition())
    for expected in (
        "| Permissions | ask by default, 2 rules |",
        "| Compaction | on, above 1,200 tokens |",
        "| Limits | 6 turns, token budget: 20,000 tokens |",
        "1. Compact the conversation, if it is over the limit.",
        "   - Before hooks, in order. A block hook that matches stops the call.",
        "   - After hooks, in order.",
        "   - Truncate the result, if it is too long.",
        "| 1 | block | before the tool | `read_file` | Blocks the call when field `path` matches "
        "`secrets/*`. Message: Blocked by a hook. |",
        "Replaces the words `Falcon`, `Kestrel`, email addresses and known secret key formats "
        "with `[redacted]`",
        "| 3 | log | after the tool | every tool | Logs the call |",
        "| 1 | `read_file` | `path` | `*.env` | deny |",
        "- [ ] For an ask decision, pause and ask a person; without an answer, treat it as deny.",
        "- [ ] Stop once the run has used 20,000 tokens.",
    ):
        assert expected in markdown, expected


def test_markdown_for_a_plain_harness_says_what_is_off() -> None:
    markdown = to_markdown(HarnessDefinition(id="plain", name="Plain"))
    for expected in (
        "| Tools | 0 enabled |",
        "| Permissions | allow by default, 0 rules |",
        "| Limits | 8 turns, token budget: none |",
        "Off. The whole conversation is sent every turn.",
        "Off. Tool results are sent in full.",
        "- Enabled: none",
        "No rules: the default applies to every call.",
        "- [ ] Offer the model no tools.",
    ):
        assert expected in markdown, expected
    assert "Compact the conversation" not in markdown
    assert "hooks" not in markdown.split("## How one turn runs", 1)[1].split("## Context", 1)[0]
    assert markdown.count("None.") == 2


def test_export_definition_dispatches_on_format() -> None:
    definition = full_definition()
    assert export_definition(definition, "json") == to_json(definition)
    assert export_definition(definition, "python") == to_python(definition)
    assert export_definition(definition, "markdown") == to_markdown(definition)


async def test_export_all_sources_and_hostile_skill_text(tmp_path):
    from harness_builder import Skill, SkillsConfig
    from harness_builder.demo import DEMO_TOOL_SPECS

    names = ["calculator", "find_slots", "mcp__crm__recent_visits"]
    skill = Skill(name="advice", description=HOSTILE, instructions=HOSTILE)
    definition = HarnessDefinition(
        id="sources",
        name="Sources",
        skills=SkillsConfig(enabled=["advice"]),
        tools=ToolsConfig(enabled=names),
    )
    specs = [
        s.model_copy(
            update={"description": HOSTILE, "source": HOSTILE[:80] if s.kind == "api" else s.source}
        )
        for s in DEMO_TOOL_SPECS
        if s.name in names
    ]
    ns = run_script(to_python(definition, specs=specs, skills=[skill]), tmp_path)
    assert ns["DEFINITION"] == definition
    assert ns["SKILLS"] == [skill]
    tools = ns["TOOLS"]
    assert isinstance(tools, list) and [t.spec for t in tools] == specs
    main = ns["main"]
    assert callable(main)
    running = main()
    assert inspect.isawaitable(running)
    await running
    assert not hasattr(builtins, "HARNESS_BUILDER_PWNED")
    markdown = to_markdown(definition, specs=specs, skills=[skill])
    lines = outside_fences(markdown)
    assert [line for line in lines if line.startswith("##")] == EXPECTED_HEADINGS
    for kind in ("function", "api", "mcp", "skill"):
        assert any(f"| {kind} |" in line for line in lines)
    assert all("<b>" not in line for line in lines)
    assert "loaded on demand" in markdown and "- `advice`" in markdown


def _rebuild_checklist(preset_id):
    from harness_builder.demo import get_preset

    lines = to_markdown(get_preset(preset_id)).splitlines()
    return "\n".join(line for line in lines if line.startswith("- [ ]"))


@pytest.mark.parametrize(
    ("preset_id", "phrases"),
    [
        (
            "coding-agent",
            [
                "Load `AGENTS.md` into the system prompt once",
                "Mark the prompt for the provider's cache",
                "Reuse the result of a read-only tool",
                "replaces a plan of up to 12 steps",
                "keeping the start and the end",
                "the plan is complete and `run_tests` passed since the last change",
                "back to the model once, with the reason",
            ],
        ),
        (
            "cached-helpdesk",
            [
                "or one at least 0.94 alike by meaning with the same numbers and negations",
                "Never look up a follow-up question",
                "as numbered sources",
                "cites a source it was given; if not, send it back once",
                "Store the answer only for the first question",
            ],
        ),
        ("voice-receptionist", ["confidence under 0.6", "Say a short filler while tools run"]),
    ],
)
def test_the_rebuild_checklist_names_every_enabled_part(preset_id, phrases):
    checklist = _rebuild_checklist(preset_id)
    for phrase in phrases:
        assert phrase in checklist


def test_the_rebuild_checklist_leaves_out_parts_that_are_off():
    checklist = _rebuild_checklist("everyday-assistant")
    for phrase in ("answer cache", "plan", "Load", "numbered sources", "filler", "Reuse", "cache"):
        assert phrase not in checklist
    assert "keeping the start, and say" in _rebuild_checklist("long-run-researcher")


@pytest.mark.parametrize(
    ("limit", "phrase"),
    [(0, "it is never sent back"), (1, "back to the model once"), (3, "up to 3 times")],
)
def test_send_backs_read_as_a_sentence(limit, phrase):
    from harness_builder import FinishConfig, HarnessDefinition

    definition = HarnessDefinition(
        id="t", name="T", finish=FinishConfig(require_tools=["test"], max_send_backs=limit)
    )
    text = to_markdown(definition)
    assert phrase in text and " 1 times" not in text
    assert "A call that failed has not passed" in text
