"""Showcase definitions for the demo tools and handbook."""

from ..definition import (
    AnswerCacheConfig,
    CompactionConfig,
    ContextConfig,
    FinishConfig,
    HarnessDefinition,
    LoopConfig,
    ModelConfig,
    PermissionsConfig,
    RetrievalConfig,
    SubAgent,
    SubAgentsConfig,
    ToolsConfig,
    TruncationConfig,
    VoiceConfig,
)
from ..hooks import BlockHook, LogHook, RedactHook
from ..mcp import mcp_tool_name
from ..permissions import PermissionRule
from ..plan import PlanConfig
from ..skills import SkillsConfig
from .apis import CLINIC_ACTIONS
from .mcp_servers import CrmServer

_GROUNDED = HarnessDefinition(
    id="grounded-researcher",
    name="Grounded researcher",
    description=(
        "Grounded answers: a handbook is searched two ways and re-ranked, "
        "and an answer that does not cite its sources is sent back."
    ),
    context=ContextConfig(
        system_prompt="Answer from the numbered handbook sources. Cite each policy you use.",
        truncation=TruncationConfig(enabled=True),
    ),
    retrieval=RetrievalConfig(enabled=True, min_score=0.25),
    tools=ToolsConfig(enabled=["list_files", "read_file", "search_docs"]),
    skills=SkillsConfig(enabled=["cite-sources"]),
    permissions=PermissionsConfig(
        rules=[PermissionRule(tool=name, decision="deny") for name in ("write_file", "delete_file")]
    ),
)

PRESETS: tuple[HarnessDefinition, ...] = (
    HarnessDefinition(
        id="everyday-assistant",
        name="Everyday assistant",
        description="A balanced default: reading is allowed, saving asks first, "
        "and every tool call is logged.",
        context=ContextConfig(
            system_prompt="You work in a small project folder. Use tools when they help "
            "and keep your answers short."
        ),
        tools=ToolsConfig(
            enabled=[
                "calculator",
                "list_files",
                "read_file",
                "write_file",
                "search_docs",
                "add_note",
                "list_notes",
                "current_time",
            ],
            hooks=[
                LogHook(when="before_tool", message="Tool call started"),
                LogHook(when="after_tool", message="Tool call finished"),
            ],
        ),
        permissions=PermissionsConfig(
            rules=[
                PermissionRule(tool="write_file", decision="ask"),
                PermissionRule(tool="add_note", decision="ask"),
            ],
        ),
        loop=LoopConfig(max_turns=8),
    ),
    HarnessDefinition(
        id="locked-down-reviewer",
        name="Locked-down reviewer",
        description="Least privilege in three layers: only reading is allowed, secret files "
        "are blocked, and emails and keys are redacted.",
        context=ContextConfig(
            system_prompt="You review code. You may only read. Never reveal secrets."
        ),
        tools=ToolsConfig(
            enabled=["list_files", "read_file", "search_docs", "write_file"],
            on_unknown_tool="stop",
            hooks=[
                BlockHook(
                    tool="read_file",
                    field="path",
                    pattern="secrets/*",
                    message="Secret files are off limits.",
                ),
                BlockHook(
                    tool="read_file",
                    field="path",
                    pattern="*.env",
                    message="Secret files are off limits.",
                ),
                RedactHook(detect=["email", "secret_key"]),
            ],
        ),
        permissions=PermissionsConfig(
            default="deny",
            rules=[
                PermissionRule(tool=name, decision="allow")
                for name in ("list_files", "read_file", "search_docs")
            ],
        ),
        loop=LoopConfig(max_turns=6),
    ),
    HarnessDefinition(
        id="long-run-researcher",
        name="Long-run researcher",
        description="Context management: long results are truncated, old turns are compacted, "
        "and the question is carried forward.",
        context=ContextConfig(
            system_prompt="Research the question by reading files and documents. "
            "Work step by step and end with a short summary.",
            compaction=CompactionConfig(
                enabled=True, trigger_tokens=1200, keep_last_messages=4, keep_question=True
            ),
            truncation=TruncationConfig(enabled=True, max_result_chars=1500),
        ),
        tools=ToolsConfig(
            enabled=[
                "list_files",
                "read_file",
                "search_docs",
                "calculator",
                "add_note",
                "list_notes",
            ]
        ),
        loop=LoopConfig(max_turns=12, token_budget=20_000),
    ),
    _GROUNDED,
    HarnessDefinition(
        id="voice-receptionist",
        name="Voice receptionist",
        description=(
            "A phone agent: unclear speech never reaches the model, callers are looked up "
            "over MCP, and booking through the API waits for a yes."
        ),
        context=ContextConfig(
            system_prompt="You are on a phone call. Confirm the caller and time before booking."
        ),
        voice=VoiceConfig(enabled=True, max_spoken_chars=300),
        skills=SkillsConfig(enabled=["booking-calls", "plain-speech"]),
        tools=ToolsConfig(
            enabled=[
                *(a.name for a in CLINIC_ACTIONS),
                *(mcp_tool_name(CrmServer.name, t.name) for t in CrmServer.tools),
            ],
            hooks=[LogHook(when="before_tool", message="Receptionist tool call")],
        ),
        permissions=PermissionsConfig(
            rules=[
                PermissionRule(tool=name, decision="ask")
                for name in ("book_appointment", "cancel_appointment", "mcp__crm__add_note")
            ]
        ),
    ),
    _GROUNDED.model_copy(
        update={
            "id": "cached-helpdesk",
            "name": "Cached helpdesk",
            "description": "A handbook helpdesk reuses answers to repeated or reworded questions "
            "and checks numbers and negations before accepting a match.",
            "cache": AnswerCacheConfig(enabled=True, match="semantic"),
        },
        deep=True,
    ),
    HarnessDefinition(
        id="coding-agent",
        name="Coding agent",
        description="A coding agent reads project instructions, keeps a plan, asks before "
        "editing a file, and checks the tests before reporting a fix.",
        context=ContextConfig(
            system_prompt="Maintain the Parcel Desk project. Explain changes briefly.",
            instruction_files=["AGENTS.md"],
            compaction=CompactionConfig(enabled=True),
            truncation=TruncationConfig(enabled=True, keep="head_and_tail"),
        ),
        model=ModelConfig(cache_prompt=True),
        plan=PlanConfig(enabled=True),
        finish=FinishConfig(require_plan_done=True, require_tools=["run_tests"], max_send_backs=1),
        tools=ToolsConfig(
            enabled=["list_files", "read_file", "write_file", "run_tests"], reuse_results=True
        ),
        permissions=PermissionsConfig(
            rules=[
                PermissionRule(tool="write_file", decision="ask"),
                PermissionRule(tool="delete_file", decision="deny"),
                PermissionRule(
                    tool="read_file", field="path", pattern="secrets/*", decision="deny"
                ),
            ]
        ),
    ),
    HarnessDefinition(
        id="lead-with-sub-agents",
        name="Lead with sub-agents",
        description="Delegation with context isolation: the lead gives each sub-agent one task "
        "under its own rules and receives a short report.",
        context=ContextConfig(
            system_prompt="Hand file reading to the explorer and test runs to the checker. "
            "Keep your own context for deciding and answering."
        ),
        tools=ToolsConfig(enabled=["calculator", "list_files"]),
        permissions=PermissionsConfig(
            rules=[
                PermissionRule(
                    tool="read_file", field="path", pattern="secrets/*", decision="deny"
                ),
                PermissionRule(tool="write_file", decision="ask"),
            ]
        ),
        loop=LoopConfig(max_turns=6),
        sub_agents=SubAgentsConfig(
            offered=[
                SubAgent(
                    name="explorer",
                    description="Reads and searches project files. Use it for anything that means "
                    "opening a file; it returns a short report.",
                    system_prompt="Report in a few sentences with file names. "
                    "Never paste whole files.",
                    tools=["list_files", "read_file", "search_docs"],
                    max_turns=4,
                ),
                SubAgent(
                    name="checker",
                    description="Runs the project's tests with a clean context "
                    "and reports what passed or failed.",
                    system_prompt="Report the test result exactly. Suggest no fix.",
                    tools=["read_file", "run_tests"],
                    max_turns=3,
                ),
            ]
        ),
    ),
)


def get_preset(preset_id: str) -> HarnessDefinition:
    """Return the harness definition with the given id."""
    for preset in PRESETS:
        if preset.id == preset_id:
            return preset
    raise KeyError(preset_id)
