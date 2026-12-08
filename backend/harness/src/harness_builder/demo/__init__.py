"""Tools, harness definitions and scripted scenarios for running Harness Builder locally."""

from .calculator import CalculatorError, calculate
from .docs import DOCUMENTS, Document, search_documents
from .knowledge import KNOWLEDGE, demo_retriever
from .presets import PRESETS, get_preset
from .scenarios import SCENARIOS, DemoScenario, get_scenario, run_scenario
from .skills import DEMO_SKILLS
from .tools import DEMO_TOOL_SPECS, demo_skills, demo_tools
from .workspace import DemoWorkspace, WorkspaceError

__all__ = [
    "DEMO_SKILLS",
    "DEMO_TOOL_SPECS",
    "DOCUMENTS",
    "KNOWLEDGE",
    "PRESETS",
    "SCENARIOS",
    "CalculatorError",
    "DemoScenario",
    "DemoWorkspace",
    "Document",
    "WorkspaceError",
    "calculate",
    "demo_retriever",
    "demo_skills",
    "demo_tools",
    "get_preset",
    "get_scenario",
    "run_scenario",
    "search_documents",
]
