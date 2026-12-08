"""The public demo surface and the boundary around simulated tools."""

from pathlib import Path

from harness_builder import demo


def test_public_exports() -> None:
    """All demo entry points are available from the installed subpackage."""
    assert demo.__all__ == [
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
    assert all(hasattr(demo, name) for name in demo.__all__)


def test_demo_source_uses_no_real_io() -> None:
    """Check every source module, including the command line and package initializer."""
    forbidden = (
        "eval(",
        "exec(",
        "compile(",
        "open(",
        "import os",
        "import subprocess",
        "import socket",
        "import urllib",
        "import http",
        "import time",
        "pathlib",
    )
    for path in Path(demo.__file__).parent.rglob("*.py"):
        source = path.read_text(encoding="utf-8")
        for fragment in forbidden:
            assert fragment not in source, (path.name, fragment)
