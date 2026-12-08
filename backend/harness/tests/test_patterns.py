"""Whole-string glob semantics and backtracking cost."""

from time import perf_counter

import pytest

from harness_builder import glob_match


@pytest.mark.parametrize(
    ("pattern", "text", "matches"),
    [
        ("", "", True),
        ("", "x", False),
        ("?", "", False),
        ("?", "😀", True),
        ("a", "a", True),
        ("a", "A", False),
        ("a", "aa", False),
        ("***", "", True),
        ("***", "any\ntext", True),
        ("a*b", "ab", True),
        ("a*b", "ax\nyb", True),
        ("a*?b", "ab", False),
        ("a*ab?", "aabaabx", True),
        (".[(+", ".[(+", True),
        (".", "x", False),
        ("[ab]", "a", False),
        ("*b", "*ab", True),
    ],
)
def test_match(pattern: str, text: str, matches: bool) -> None:
    """Only stars and question marks have special meaning."""
    assert glob_match(pattern, text) is matches


def test_many_stars_finish_quickly() -> None:
    """Repeated stars do not introduce recursive backtracking."""
    start = perf_counter()
    assert not glob_match("*a" * 20 + "b", "a" * 5000)
    assert perf_counter() - start < 1
