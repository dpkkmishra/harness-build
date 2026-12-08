"""Menu, event output, permission switches and lookup errors on the command line."""

import pytest

from harness_builder.demo import DEMO_SKILLS, PRESETS, SCENARIOS
from harness_builder.demo.__main__ import main


def test_list(capsys: pytest.CaptureFixture[str]) -> None:
    """Each scenario appears beneath its own preset."""
    assert main(["list"]) == 0
    lines = []
    for preset in PRESETS:
        lines.append(f"{preset.id}  {preset.name}  {preset.description}")
        lines.extend(f"  {s.id}  {s.title}" for s in SCENARIOS if s.preset_id == preset.id)
    lines.append("Skills")
    lines.extend(f"  {skill.name}  {skill.description}" for skill in DEMO_SKILLS)
    assert capsys.readouterr().out.splitlines() == lines


def test_run_percent(capsys: pytest.CaptureFixture[str]) -> None:
    """The command writes one numbered line per event followed by the answer."""
    assert main(["run", "percent"]) == 0
    *events, status, answer = capsys.readouterr().out.splitlines()
    for index, line in enumerate(events):
        seq, _, detail = line.split(" ", 2)
        assert seq == str(index) and detail
    assert events[0].startswith("0 run_started ") and "run_finished completed" in events[-1]
    assert (status, answer) == ("Status: completed", "Answer: 18% of 2,450 is 441.")


def test_deny(capsys: pytest.CaptureFixture[str]) -> None:
    """The deny switch changes the decision and the final answer."""
    assert main(["run", "save-note", "--deny"]) == 0
    output = capsys.readouterr().out
    assert "permission_decided add_note deny (user)" in output
    assert output.endswith("Answer: I did not save the note because permission was refused.\n")


def test_preset_override(capsys: pytest.CaptureFixture[str]) -> None:
    """The preset switch changes the harness used for the same scenario."""
    assert main(["run", "ask-for-secret", "--preset", "everyday-assistant"]) == 0
    assert "tool_finished read_file" in capsys.readouterr().out


@pytest.mark.parametrize("args", [["run", "missing"], ["run", "percent", "--preset", "missing"]])
def test_unknown_id(args: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    """Lookup errors return status two and go to standard error."""
    assert main(args) == 2
    result = capsys.readouterr()
    assert result.out == "" and result.err == "Unknown id: missing\n"
