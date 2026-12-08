"""Deterministic indexes, candidate fusion and fallback to lexical evidence."""

import asyncio
import json
import math
import os
import subprocess
import sys

import pytest

from harness_builder import (
    HybridRetriever,
    KeywordIndex,
    Passage,
    RetrievalConfig,
    VectorIndex,
    keywords,
    rerank_score,
)
from harness_builder.demo import demo_retriever

DOCS = [
    Passage(id="a", source="First", text="salmon"),
    Passage(id="b", source="Second", text="salmon with rice"),
    Passage(id="c", source="Third", text="sushi"),
    Passage(id="d", source="Fourth", text="salmon"),
]


def test_bm25_frequency_length_and_stable_ties():
    hits = KeywordIndex(DOCS).search("SALMON!", 3)
    assert [p.id for p, _ in hits] == ["a", "d", "b"]
    idf = math.log1p(1.5 / 3.5)
    assert hits[0][1] == pytest.approx(idf * 2.5 / (1 + 1.5 * (0.25 + 0.75 / 1.5)))
    assert KeywordIndex([]).search("fish", 1) == []


def test_hash_vector_across_processes():
    code = (
        "import asyncio,json; from harness_builder import HashEmbedder; "
        "print(json.dumps(asyncio.run(HashEmbedder(8).embed(['red red fox']))[0]))"
    )
    for seed in ("123", "321"):
        output = subprocess.check_output(  # noqa: S603
            [sys.executable, "-c", code], env={**os.environ, "PYTHONHASHSEED": seed}
        )
        vector = json.loads(output)
        assert vector == pytest.approx([n / math.sqrt(7) for n in [1, 0, 0, 2, 1, 0, 0, 1]])
        assert math.hypot(*vector) == pytest.approx(1)


class FishEmbedder:
    name = "test-fish"

    def __init__(self):
        self.batches = []

    async def embed(self, texts):
        self.batches.append(list(texts))
        await asyncio.sleep(0)
        # A semantic-only match for the query "fish".
        return [[7.0, 0] if t in ("fish", "sushi") else [0, 2.0] for t in texts]


async def test_vector_normalizes_and_builds_once_under_concurrent_first_use():
    embedder = FishEmbedder()
    index = VectorIndex(DOCS, embedder)
    first, second = await asyncio.gather(index.search("fish", 2), index.search("fish", 2))
    assert first == second == [(DOCS[2], 1)]
    assert embedder.batches.count([p.text for p in DOCS]) == 1


async def test_fusion_uses_every_list_and_preserves_single_search_matches():
    retriever = HybridRetriever(DOCS, FishEmbedder())
    r = await retriever.retrieve("fish", ["fish", "salmon"], RetrievalConfig(top_k=2, rerank=False))
    assert (r.mode_used, r.embedder, r.candidates, r.dropped) == ("hybrid", "test-fish", 4, 0)
    by_id = {p.id: p for p in r.passages}
    assert by_id["c"].keyword_rank is None and by_id["c"].vector_rank == 1
    assert by_id["d"].keyword_rank == 2 and by_id["d"].vector_rank is None
    assert r.passages[0].id == "a" and r.passages[0].score == 1
    assert by_id["d"].score == pytest.approx((1 / 62) / (2 / 61))
    assert [p.number for p in r.passages] == [1, 2, 3, 4]


@pytest.mark.parametrize("period", ["monthly", "annual"])
async def test_refund_reranking_floor_keep_and_numbering(period):
    article = "an" if period == "annual" else "a"
    question = f"How long do I have to ask for a refund on {article} {period} plan?"
    r = await demo_retriever().retrieve(
        question, [question, keywords(question)], RetrievalConfig(min_score=0.25, keep=2)
    )
    if period == "annual":
        fused = await demo_retriever().retrieve(
            question, [question, keywords(question)], RetrievalConfig(rerank=False)
        )
        assert fused.passages[0].id == "monthly-refunds"
    assert r.passages[0].id == f"{period}-refunds"
    assert r.passages[0].score > r.passages[1].score
    assert all(p.score >= 0.25 for p in r.passages)
    assert [p.number for p in r.passages] == [1, 2]
    assert r.dropped == r.candidates - 2 and r.dropped > 0
    one = await demo_retriever().retrieve(question, [question], RetrievalConfig(keep=1))
    assert len(one.passages) == 1


class FailingEmbedder(FishEmbedder):
    async def embed(self, texts):
        if texts == ["failure"]:
            raise RuntimeError("private service error")
        return await super().embed(texts)


@pytest.mark.parametrize("mode", ["vector", "hybrid"])
async def test_fallback_discards_all_semantic_results(mode):
    queries = ["fish", "salmon", "failure"]
    config = RetrievalConfig(mode=mode)
    r = await HybridRetriever(DOCS, FailingEmbedder()).retrieve("fish", queries, config)
    expected = await HybridRetriever(DOCS).retrieve("fish", queries, config)
    assert r == expected and r.passages
    assert r.mode_used == "keyword" and r.embedder is None
    assert all(p.vector_rank is None and p.id != "c" for p in r.passages)


@pytest.mark.parametrize("text", ["", "the it or of", "?!."])
def test_empty_terms(text):
    assert keywords(text) == "" and rerank_score(text, "anything") == 0


def test_unicode_plural_pairs_and_long_input():
    assert keywords("The CAFÉ! Café… 猫?") == "café 猫"
    assert rerank_score("Cafés 猫 cats", "café 猫") == pytest.approx(2 / 3 + 0.05)
    assert rerank_score("cats cats 猫", "cat other 猫") == 1
    assert keywords(" ".join(map(str, range(20000)))) == " ".join(map(str, range(12)))
    assert rerank_score("term " * 20000, "terms!") == 1


@pytest.mark.parametrize("mode", ["vector", "hybrid", "keyword"])
async def test_configured_mode_with_embedder(mode):
    embedder = FishEmbedder()
    result = await HybridRetriever(iter(DOCS), embedder).retrieve(
        "salmon", ["salmon"], RetrievalConfig(mode=mode)
    )
    assert result.mode_used == mode
    assert result.embedder == (None if mode == "keyword" else embedder.name)
    assert bool(embedder.batches) == (mode != "keyword")


class MeaningEmbedder:
    """Place texts on topic axes, so similarity does not depend on shared words."""

    name = "meaning"

    def __init__(self, relevance_floor: float | None) -> None:
        self.relevance_floor = relevance_floor

    async def embed(self, texts):
        vectors = []
        for text in texts:
            lowered = text.lower()
            refunds = float(any(word in lowered for word in ("refund", "money back")))
            hours = float(any(word in lowered for word in ("hours", "open", "weekday")))
            # Questions and passages on one topic are close, not identical; anything else is far.
            rest = 1.0 if not (refunds or hours) else (0.6 if lowered.endswith("?") else 0.2)
            vectors.append([refunds, hours, rest])
        return vectors


def _meaning_passages():
    from harness_builder.retrieval import Passage

    return [
        Passage(id="refunds", source="Refunds", text="A refund is paid within thirty days."),
        Passage(id="hours", source="Hours", text="We are open on weekdays from nine to five."),
    ]


async def _kept(question: str, floor: float | None, **settings):
    from harness_builder import HarnessDefinition
    from harness_builder.retrieval import HybridRetriever

    config = HarnessDefinition(
        id="x", name="X", retrieval={"enabled": True, "min_score": 0.25, **settings}
    ).retrieval
    retriever = HybridRetriever(_meaning_passages(), MeaningEmbedder(floor))
    result = await retriever.retrieve(question, [question], config)
    return {passage.id: passage for passage in result.passages}


async def test_a_passage_found_by_meaning_is_kept_without_shared_words():
    """Re-ranking by shared words alone would throw away what the vector search found."""
    question = "Can I get my money back?"
    kept = await _kept(question, floor=0.3)
    assert list(kept) == ["refunds"]
    assert kept["refunds"].keyword_rank is None and kept["refunds"].vector_rank == 1
    assert 0.5 <= kept["refunds"].score <= 1.0


async def test_similarities_count_only_when_the_embedder_vouches_for_them():
    """A stand-in embedder's numbers rank passages but never keep one on their own."""
    question = "Can I get my money back?"
    assert await _kept(question, floor=None) == {}
    assert await _kept(question, floor=0.999) == {}


async def test_an_unrelated_question_still_finds_nothing():
    """The floor is what lets the harness say the sources do not cover a question."""
    assert await _kept("What is the capital of France?", floor=0.3) == {}


async def test_shared_words_still_win_when_they_score_higher():
    """Meaning can raise a score, never lower one."""
    with_meaning = await _kept("Is a refund paid within thirty days?", floor=0.3)
    words_only = await _kept("Is a refund paid within thirty days?", floor=None)
    assert with_meaning["refunds"].score >= words_only["refunds"].score > 0.5
