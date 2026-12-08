"""On-demand instructions advertised in a harness's system prompt."""

from collections.abc import Iterable, Sequence
from typing import Annotated

from pydantic import Field, field_validator

from ._model import Model
from .tools import FunctionTool, ToolCall, ToolError, ToolSpec

type SkillName = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9-]{0,39}$")]


class Skill(Model):
    """Instructions registered by the application and read on demand."""

    name: SkillName
    description: str = Field(min_length=1, max_length=300)
    instructions: str = Field(min_length=1, max_length=20_000)


class SkillsConfig(Model):
    """Ordered selection of registered skills to advertise."""

    enabled: list[SkillName] = Field(default_factory=list, max_length=20)

    @field_validator("enabled")
    @classmethod
    def _unique_names(cls, names: list[str]) -> list[str]:
        if len(set(names)) != len(names):
            raise ValueError("Enabled skill names must be unique.")
        return names


def offered_skills(config: SkillsConfig, skills: Iterable[Skill]) -> list[Skill]:
    """Select registered skills in definition order."""
    registered: dict[str, Skill] = {}
    for skill in skills:
        if skill.name in registered:
            raise ValueError(f"Duplicate skill: {skill.name}")
        registered[skill.name] = skill
    return [registered[name] for name in config.enabled if name in registered]


def indexed_prompt(prompt: str, skills: Sequence[Skill]) -> str:
    """Append the skill index to the system prompt when skills are available."""
    if not skills:
        return prompt
    index = [
        "Skills",
        "Read a skill with the load_skill tool before doing the work it describes.",
        *(f"- {skill.name}: {skill.description}" for skill in skills),
    ]
    listing = "\n".join(index)
    return f"{prompt}\n\n{listing}" if prompt else listing


def skill_tool(skills: Sequence[Skill]) -> FunctionTool:
    """Build the loader for the skills offered in one harness."""
    instructions = {skill.name: skill.instructions for skill in skills}
    spec = ToolSpec(
        name="load_skill",
        kind="skill",
        description="Read the instructions for an offered skill.",
        input_schema={
            "type": "object",
            "properties": {"name": {"type": "string", "enum": list(instructions)}},
            "required": ["name"],
            "additionalProperties": False,
        },
    )

    def load(call: ToolCall) -> str:
        name = call.input.get("name")
        if isinstance(name, str) and name in instructions:
            return instructions[name]
        raise ToolError(f"Unknown skill. Offered skills: {', '.join(instructions)}.")

    return FunctionTool(spec, load)
