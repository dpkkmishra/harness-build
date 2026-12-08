"""Exact character limits and omission markers."""

from harness_builder import truncate_result


def test_truncation_boundaries() -> None:
    """Leave fitting results alone and count Unicode characters in the omitted tail."""
    assert truncate_result("ab", 3) is None
    assert truncate_result("abc", 3) is None
    assert truncate_result("a😀cde", 3) == "a😀c\n[Truncated: 2 of 5 characters omitted.]"
