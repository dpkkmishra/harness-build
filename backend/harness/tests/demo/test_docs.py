"""Whole-word search, scoring and stable ties in the reference documents."""

from harness_builder.demo import DOCUMENTS, search_documents


def test_rank_by_distinct_words() -> None:
    """Duplicate query words carry no extra weight and both title and text count."""
    assert len(DOCUMENTS) == 8
    query = "BUDGET, budget_budget / window counts"
    assert search_documents(query) == [DOCUMENTS[1], DOCUMENTS[7]]


def test_ties_and_limits() -> None:
    """Equally ranked documents keep their bundled order."""
    assert search_documents("the") == list(DOCUMENTS[:3])
    assert search_documents("the", 2) == list(DOCUMENTS[:2])
    assert search_documents("the", 10) == list(DOCUMENTS)
    assert search_documents("the", 0) == search_documents("the", -1) == []


def test_empty_and_unmatched_queries() -> None:
    """Punctuation and partial words cannot produce a match."""
    for query in ("", "... / _", "zzz 42", "trunca"):
        assert search_documents(query) == []
