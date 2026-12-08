"""Declarative configuration for the nodes of a harness."""

from typing import Literal

from pydantic import Field, field_validator

from ._model import Model
from .hooks import Hook
from .instructions import InstructionPath
from .permissions import PermissionRule
from .plan import PlanConfig
from .skills import SkillsConfig
from .tools import RESERVED_TOOLS, ToolName


class CompactionConfig(Model):
    """When to compact history and how much of the conversation to keep."""

    enabled: bool = False
    trigger_tokens: int = Field(default=4000, ge=1)
    keep_last_messages: int = Field(default=4, ge=1, le=100)
    keep_question: bool = True


class TruncationConfig(Model):
    """Maximum tool result prefix retained before adding an omission marker."""

    enabled: bool = False
    keep: Literal["head", "head_and_tail"] = "head"
    max_result_chars: int = Field(default=2000, ge=1, le=1_000_000)


class ContextConfig(Model):
    """Instructions supplied with every model request."""

    instruction_files: list[InstructionPath] = Field(default_factory=list, max_length=5)
    system_prompt: str = Field(default="", max_length=20_000)
    compaction: CompactionConfig = Field(default_factory=CompactionConfig)
    truncation: TruncationConfig = Field(default_factory=TruncationConfig)


class ModelConfig(Model):
    """Model selection and per-call output limit."""

    cache_prompt: bool = False
    adapter: Literal["scripted", "hosted", "own_key"] = "scripted"
    max_output_tokens: int = Field(default=1024, ge=1, le=128_000)


class ToolsConfig(Model):
    """Ordered tool selection and handling of unknown tool calls."""

    enabled: list[ToolName] = Field(default_factory=list, max_length=50)
    reuse_results: bool = False
    on_unknown_tool: Literal["error_result", "stop"] = "error_result"
    hooks: list[Hook] = Field(default_factory=list, max_length=20)

    @field_validator("enabled")
    @classmethod
    def _unique_names(cls, names: list[str]) -> list[str]:
        if len(set(names)) != len(names):
            raise ValueError("Enabled tool names must be unique.")
        return names


class PermissionsConfig(Model):
    """Default policy for calls to enabled tools."""

    default: Literal["allow", "ask", "deny"] = "allow"
    rules: list[PermissionRule] = Field(default_factory=list, max_length=50)


class LoopConfig(Model):
    """Run-wide limits checked after a tool turn."""

    max_turns: int = Field(default=8, ge=1, le=100)
    token_budget: int | None = Field(default=None, ge=1)


class RetrievalConfig(Model):
    """Search and citation policy for the current question."""

    enabled: bool = False
    mode: Literal["keyword", "vector", "hybrid"] = "hybrid"
    rewrite: bool = True
    top_k: int = Field(default=8, ge=1, le=50)
    rerank: bool = True
    keep: int = Field(default=4, ge=1, le=20)
    min_score: float = Field(default=0.0, ge=0, le=1)
    require_citations: bool = True
    on_ungrounded: Literal["flag", "retry"] = "retry"


class VoiceConfig(Model):
    """Confidence threshold and limits for a spoken reply."""

    enabled: bool = False
    min_confidence: float = Field(default=0.6, ge=0, le=1)
    max_spoken_chars: int = Field(default=400, ge=50, le=2000)
    filler: str = Field(default="One moment while I check.", max_length=120)


class AnswerCacheConfig(Model):
    """Matching, expiry and admission policy for reusable answers."""

    enabled: bool = False
    match: Literal["exact", "semantic"] = "exact"
    min_similarity: float = Field(default=0.94, ge=0.5, le=1)
    guard_details: bool = True
    ttl_seconds: int = Field(default=900, ge=1, le=86_400)
    store_tool_answers: bool = False


class FinishConfig(Model):
    require_plan_done: bool = False
    require_tools: list[ToolName] = Field(default_factory=list, max_length=5)
    max_send_backs: int = Field(default=2, ge=0, le=5)

    @property
    def enabled(self) -> bool:
        return self.require_plan_done or bool(self.require_tools)


class SubAgent(Model):
    """One isolated task worker and its allowed tools."""

    name: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,39}$")
    description: str = Field(min_length=1, max_length=300)
    system_prompt: str = Field(default="", max_length=8000)
    tools: list[ToolName] = Field(max_length=30)
    max_turns: int = Field(default=6, ge=1, le=30)

    @field_validator("tools")
    @classmethod
    def _allowed_tools(cls, names: list[str]) -> list[str]:
        if len(set(names)) != len(names):
            raise ValueError("Sub-agent tools must be unique.")
        if RESERVED_TOOLS.intersection(names):
            raise ValueError("Sub-agents cannot use delegate, update_plan or load_skill.")
        return names


class SubAgentsConfig(Model):
    offered: list[SubAgent] = Field(default_factory=list, max_length=5)
    max_runs: int = Field(default=3, ge=1, le=10)

    def find(self, name: object) -> SubAgent | None:
        return next((agent for agent in self.offered if agent.name == name), None)

    @field_validator("offered")
    @classmethod
    def _unique_names(cls, agents: list[SubAgent]) -> list[SubAgent]:
        if len({agent.name for agent in agents}) != len(agents):
            raise ValueError("Sub-agent names must be unique.")
        return agents


class HarnessDefinition(Model):
    """Versioned description of a harness and its behavior."""

    schema_version: Literal[1] = 1
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,62}$")
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=500)
    context: ContextConfig = Field(default_factory=ContextConfig)
    model: ModelConfig = Field(default_factory=ModelConfig)
    tools: ToolsConfig = Field(default_factory=ToolsConfig)
    plan: PlanConfig = Field(default_factory=PlanConfig)
    sub_agents: SubAgentsConfig = Field(default_factory=SubAgentsConfig)
    finish: FinishConfig = Field(default_factory=FinishConfig)
    skills: SkillsConfig = Field(default_factory=SkillsConfig)
    permissions: PermissionsConfig = Field(default_factory=PermissionsConfig)
    loop: LoopConfig = Field(default_factory=LoopConfig)
    retrieval: RetrievalConfig = Field(default_factory=RetrievalConfig)
    cache: AnswerCacheConfig = Field(default_factory=AnswerCacheConfig)
    voice: VoiceConfig = Field(default_factory=VoiceConfig)
