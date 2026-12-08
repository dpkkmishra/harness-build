"""Request and response bodies of the HTTP API."""

from typing import Literal

from pydantic import Field

from harness_builder import HarnessDefinition, ToolSpec
from harness_builder._model import Model


class ApiModel(Model):
    """Strict, immutable base for API bodies: unknown fields are rejected."""


class ExportRequest(ApiModel):
    """A harness definition and the form to export it in."""

    definition: HarnessDefinition
    format: Literal["json", "python", "markdown"]


class ExportResponse(ApiModel):
    """An exported harness as text, with a suggested file name."""

    format: Literal["json", "python", "markdown"]
    filename: str
    media_type: str
    content: str


class ScenarioSummary(ApiModel):
    """A scripted question a visitor can run, without its script."""

    id: str
    preset_id: str
    title: str
    question: str
    shows: list[str]
    spoken: bool


class SkillSummary(ApiModel):
    """The skill index entry visible before running a harness."""

    name: str
    description: str


class Catalog(ApiModel):
    """Everything the app offers before a visitor builds anything of their own."""

    presets: list[HarnessDefinition]
    scenarios: list[ScenarioSummary]
    tools: list[ToolSpec]
    skills: list[SkillSummary]


class Transcript(ApiModel):
    """What speech-to-text heard in one recording."""

    transcript: str = Field(max_length=2000)
    confidence: float = Field(ge=0, le=1)
    duration_ms: int = Field(ge=0, le=120_000)


class ApiError(ApiModel):
    """A refusal from an HTTP endpoint, with a sentence that can be shown as it is."""

    code: str
    message: str


class DefinitionProblem(ApiModel):
    """One thing wrong with a harness definition, and where."""

    path: str = Field(max_length=200)
    message: str = Field(max_length=300)


class DefinitionCheck(ApiModel):
    """Whether a harness definition can be run, and why not."""

    valid: bool
    problems: list[DefinitionProblem] = Field(max_length=50)
