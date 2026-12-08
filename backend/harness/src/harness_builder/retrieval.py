"""Offline passage search, rank fusion and deterministic re-ranking."""

import asyncio
import hashlib
import math
import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator, Sequence
from itertools import groupby, pairwise
from typing import Literal, Protocol

from pydantic import Field

from ._model import Model
from .definition import RetrievalConfig

type SearchMode = Literal["keyword", "vector", "hybrid"]
_STOP_WORDS = (
    "a an and are as at be by can do does for from have how i in is it me my of on or our "
    "s that the their this to under was we what when which who with you your"
)
_STOP = frozenset(_STOP_WORDS.split())
CITATION = re.compile(r"\[([0-9]{1,2})\]")


class Passage(Model):
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,62}$")
    source: str = Field(min_length=1, max_length=120)
    text: str = Field(min_length=1, max_length=4000)


class EmbeddingError(Exception):
    """An embedding service could not return vectors for the requested texts."""


class Embedder(Protocol):
    name: str

    async def embed(self, texts: Sequence[str]) -> list[list[float]]: ...


class RetrievedPassage(Passage):
    number: int = Field(ge=1, le=20)
    score: float = Field(ge=0, le=1)
    keyword_rank: int | None = Field(ge=1, le=50)
    vector_rank: int | None = Field(ge=1, le=50)


class RetrievalResult(Model):
    mode_used: SearchMode
    embedder: str | None = Field(max_length=120)
    candidates: int = Field(ge=0, le=1_000_000)
    passages: list[RetrievedPassage] = Field(max_length=20)
    dropped: int = Field(ge=0, le=1_000_000)


class Retriever(Protocol):
    async def retrieve(
        self, question: str, queries: Sequence[str], config: RetrievalConfig
    ) -> RetrievalResult: ...


def _tokens(text: str) -> Iterator[str]:
    for word, chars in groupby(text.lower(), str.isalnum):
        if word:
            yield "".join(chars)


def keywords(question: str) -> str:
    """Produce a short query, preserving the first occurrence of each term."""
    terms: dict[str, None] = {}
    for token in _tokens(question):
        if token not in _STOP:
            terms[token] = None
            if len(terms) == 12:
                break
    return " ".join(terms)


def _terms(text: str) -> list[str]:
    return [t.removesuffix("s") if len(t) > 1 else t for t in _tokens(text) if t not in _STOP]


def rerank_score(question: str, passage_text: str) -> float:
    ordered = _terms(question)
    distinct = set(ordered)
    if not distinct:
        return 0.0
    terms = _terms(passage_text)
    coverage = len(distinct.intersection(terms)) / len(distinct)
    pairs = set(pairwise(ordered)).intersection(pairwise(terms))
    return min(1.0, coverage + 0.05 * len(pairs))


type Hits = list[tuple[Passage, float]]


# How far above an embedder's relevance floor a similarity must be to score 1.
_SIMILARITY_SPAN = 0.4


class KeywordIndex:
    """BM25 over passage text with corpus order as the tie breaker."""

    def __init__(self, passages: Iterable[Passage]) -> None:
        self.passages = tuple(passages)
        self._counts = [Counter(_tokens(p.text)) for p in self.passages]
        self._lengths = [counts.total() for counts in self._counts]
        self._average = sum(self._lengths) / max(1, len(self.passages))
        frequencies = Counter(term for counts in self._counts for term in counts)
        self._idf = {
            term: math.log1p((len(self.passages) - count + 0.5) / (count + 0.5))
            for term, count in frequencies.items()
        }

    def search(self, query: str, k: int) -> Hits:
        terms = dict.fromkeys(_tokens(query))
        hits: Hits = []
        for passage, counts, length in zip(self.passages, self._counts, self._lengths, strict=True):
            norm = 1.5 * (0.25 + 0.75 * length / (self._average or 1))
            score = sum(
                self._idf[t] * counts[t] * 2.5 / (counts[t] + norm) for t in terms if t in counts
            )
            if score > 0:
                hits.append((passage, score))
        return sorted(hits, key=lambda hit: -hit[1])[:k]


def unit_vector(vector: Sequence[float]) -> list[float]:
    norm = math.hypot(*vector)
    return [x / norm for x in vector] if norm else list(vector)


class HashEmbedder:
    """Hash unigrams and bigrams so the whole pipeline runs locally without a model."""

    name = "local-hash"
    # Its similarities only rank passages. They say nothing about meaning, so
    # they are never enough on their own to keep one.
    relevance_floor: float | None = None

    def __init__(self, dimensions: int = 256) -> None:
        if dimensions < 1:
            raise ValueError("dimensions must be positive")
        self.dimensions = dimensions

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        result = []
        for text in texts:
            vector = [0.0] * self.dimensions
            words = list(_tokens(text))
            for term in [*words, *(" ".join(pair) for pair in pairwise(words))]:
                digest = hashlib.blake2b(term.encode(), digest_size=8).digest()
                vector[int.from_bytes(digest, "big") % self.dimensions] += 1
            result.append(unit_vector(vector))
        return result


class VectorIndex:
    """Cache the normalized corpus vectors and score queries by cosine similarity."""

    def __init__(self, passages: Iterable[Passage], embedder: Embedder) -> None:
        self.passages = tuple(passages)
        self.embedder = embedder
        self._vectors: list[list[float]] | None = None
        self._lock = asyncio.Lock()

    async def search(self, query: str, k: int) -> Hits:
        async with self._lock:
            if self._vectors is None:
                vectors = await self.embedder.embed([p.text for p in self.passages])
                self._vectors = [unit_vector(v) for v in vectors]
        (query_vector,) = await self.embedder.embed([query])
        unit = unit_vector(query_vector)
        hits: Hits = []
        for passage, vector in zip(self.passages, self._vectors, strict=True):
            similarity = sum(a * b for a, b in zip(unit, vector, strict=True))
            if similarity > 0:
                hits.append((passage, similarity))
        return sorted(hits, key=lambda hit: -hit[1])[:k]


class HybridRetriever:
    """Fuse per-query ranks and optionally re-rank the union against the original question."""

    def __init__(self, passages: Iterable[Passage], embedder: Embedder | None = None) -> None:
        self.keyword = KeywordIndex(passages)
        self.vector = VectorIndex(self.keyword.passages, embedder) if embedder is not None else None

    async def retrieve(
        self, question: str, queries: Sequence[str], config: RetrievalConfig
    ) -> RetrievalResult:
        lexical = [self.keyword.search(q, config.top_k) for q in queries]
        semantic: list[Hits] = []
        mode: SearchMode = "keyword"
        name = None
        if config.mode != "keyword" and self.vector is not None:
            try:
                semantic = [await self.vector.search(q, config.top_k) for q in queries]
            except Exception:
                # Discard all vector ranks, including earlier successful queries.
                semantic = []
            else:
                mode, name = config.mode, self.vector.embedder.name

        passages: dict[str, Passage] = {}
        fused: defaultdict[str, float] = defaultdict(float)
        keyword_ranks: dict[str, int] = {}
        vector_ranks: dict[str, int] = {}
        similarities: dict[str, float] = {}
        for lists, ranks in ((lexical, keyword_ranks), (semantic, vector_ranks)):
            for hits in lists:
                for rank, (passage, value) in enumerate(hits, 1):
                    identifier = passage.id
                    passages[identifier] = passage
                    fused[identifier] += 1 / (60 + rank)
                    ranks[identifier] = min(rank, ranks.get(identifier, rank))
                    if lists is semantic:
                        similarities[identifier] = max(value, similarities.get(identifier, value))
        best = max(fused.values(), default=1.0)
        floor = None
        if semantic and self.vector is not None:
            floor = getattr(self.vector.embedder, "relevance_floor", None)

        def reranked(key: str, passage: Passage) -> float:
            shared_words = rerank_score(question, passage.text)
            similarity = similarities.get(key)
            if floor is None or similarity is None or similarity < floor:
                return shared_words
            # Found by meaning: it counts even when it shares no word with the question.
            by_meaning = 0.5 + 0.5 * min(1.0, (similarity - floor) / _SIMILARITY_SPAN)
            return max(shared_words, by_meaning)

        scores = {
            key: reranked(key, p) if config.rerank else fused[key] / best
            for key, p in passages.items()
        }
        ordered = sorted(
            (key for key in passages if scores[key] >= config.min_score),
            key=lambda key: (scores[key], fused[key]),
            reverse=True,
        )
        kept = [
            RetrievedPassage(
                **passages[key].model_dump(),
                number=i,
                score=scores[key],
                keyword_rank=keyword_ranks.get(key),
                vector_rank=vector_ranks.get(key),
            )
            for i, key in enumerate(ordered[: config.keep], 1)
        ]
        return RetrievalResult(
            mode_used=mode,
            embedder=name,
            candidates=len(passages),
            passages=kept,
            dropped=len(passages) - len(kept),
        )
