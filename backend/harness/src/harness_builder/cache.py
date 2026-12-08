"""Scoped, expiring answers with an optional cosine-similarity search."""

import hashlib
import json
import re
import time
from collections import OrderedDict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from itertools import groupby
from typing import Literal, Protocol

from pydantic import Field

from ._model import Model
from .definition import AnswerCacheConfig, HarnessDefinition
from .retrieval import Embedder, unit_vector

MAX_QUESTION = 2_000
MAX_ANSWER = 20_000
type MatchKind = Literal["exact", "semantic"]
type DetailMismatch = Literal["different_numbers", "different_negation"]
type Rejection = Literal["below_threshold"] | DetailMismatch

_NEGATION = re.compile(r"\b(?:not|no|never|without|cannot)\b|n['\u2019]t\b", re.IGNORECASE)


def normalise_question(text: str) -> str:
    """Produce the exact-match key while preserving words, numbers and internal punctuation."""
    return " ".join(text.casefold().split()).rstrip(" ?!.")


def detail_guard(a: str, b: str) -> DetailMismatch | None:
    """Reject a rewording that changes a number or reverses the question's polarity."""

    def numbers(text: str) -> list[str]:
        return sorted("".join(chars) for digits, chars in groupby(text, str.isdecimal) if digits)

    if numbers(a) != numbers(b):
        return "different_numbers"
    if bool(_NEGATION.search(a)) != bool(_NEGATION.search(b)):
        return "different_negation"
    return None


def scope_key(
    definition: HarnessDefinition, model_name: str, *, instruction_prompt: str = ""
) -> str:
    """Identify the answering behavior independently of its display name and cache policy."""
    settings = definition.model_dump(mode="json", exclude={"id", "name", "description", "cache"})
    # Keep pre-delegation cache entries usable for definitions with no child tools.
    if not definition.sub_agents.offered:
        del settings["sub_agents"]
    if instruction_prompt:
        settings["instruction_prompt"] = instruction_prompt
    payload = json.dumps([settings, model_name], sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()


class CacheLookup(Model):
    hit: bool = False
    kind: MatchKind | None = None
    answer: str | None = Field(default=None, max_length=MAX_ANSWER)
    matched_question: str | None = Field(default=None, max_length=MAX_QUESTION)
    similarity: float | None = None
    age_seconds: float | None = None
    rejected: Rejection | None = None
    semantic_available: bool = False


class AnswerCache(Protocol):
    async def lookup(
        self, question: str, *, scope: str, config: AnswerCacheConfig, now: float
    ) -> CacheLookup: ...

    async def store(self, question: str, answer: str, *, scope: str, now: float) -> None: ...


@dataclass(frozen=True)
class _Entry:
    question: str
    answer: str
    created: float
    vector: list[float] | None


class MemoryAnswerCache:
    """Bounded, insertion-ordered answers with independent matching inside each scope."""

    def __init__(self, embedder: Embedder | None = None, *, max_entries: int = 200) -> None:
        if max_entries < 1:
            raise ValueError("max_entries must be positive")
        self._max_entries = max_entries
        self._embedder = (
            embedder if getattr(embedder, "relevance_floor", None) is not None else None
        )
        self._entries: OrderedDict[tuple[str, str], _Entry] = OrderedDict()

    async def _vector(self, question: str) -> list[float] | None:
        if self._embedder is None:
            return None
        try:
            (vector,) = await self._embedder.embed([question])
            return unit_vector(vector)
        except Exception:
            return None

    async def seed(
        self,
        pairs: Iterable[tuple[str, str]],
        *,
        scope: str,
        clock: Callable[[], float] | None = None,
    ) -> None:
        """Populate a fresh cache using the same time base as its harness."""
        if clock is None:
            clock = time.monotonic
        for question, answer in pairs:
            await self.store(question, answer, scope=scope, now=clock())

    async def store(self, question: str, answer: str, *, scope: str, now: float) -> None:
        if len(question) > MAX_QUESTION or len(answer) > MAX_ANSWER:
            return
        key = (scope, normalise_question(question))
        entry = _Entry(question, answer, now, await self._vector(question))
        self._entries[key] = entry
        self._entries.move_to_end(key)
        if len(self._entries) > self._max_entries:
            self._entries.popitem(last=False)

    async def lookup(
        self, question: str, *, scope: str, config: AnswerCacheConfig, now: float
    ) -> CacheLookup:
        # A scope's current TTL must never evict entries belonging to another scope.
        for key, entry in list(self._entries.items()):
            if key[0] == scope and now - entry.created >= config.ttl_seconds:
                del self._entries[key]
        available = self._embedder is not None
        exact = self._entries.get((scope, normalise_question(question)))
        if exact is not None:
            return CacheLookup(
                hit=True,
                kind="exact",
                answer=exact.answer,
                matched_question=exact.question,
                age_seconds=now - exact.created,
                semantic_available=available,
            )
        if config.match != "semantic" or not available:
            return CacheLookup(semantic_available=available)
        candidates = [
            (entry, entry.vector)
            for (entry_scope, _), entry in self._entries.items()
            if entry_scope == scope and entry.vector is not None
        ]
        query = await self._vector(question)
        if query is None:
            return CacheLookup()
        best = None
        score = -float("inf")
        for entry, vector in candidates:
            if len(query) != len(vector):
                continue
            similarity = sum(a * b for a, b in zip(query, vector, strict=True))
            if similarity > score:
                best, score = entry, min(1.0, similarity)
        if best is None:
            return CacheLookup(semantic_available=True)
        rejected: Rejection | None = None
        if score < config.min_similarity:
            rejected = "below_threshold"
        elif config.guard_details:
            rejected = detail_guard(question, best.question)
        return CacheLookup(
            hit=rejected is None,
            kind="semantic" if rejected is None else None,
            answer=best.answer if rejected is None else None,
            matched_question=best.question,
            similarity=score,
            age_seconds=now - best.created,
            rejected=rejected,
            semantic_available=True,
        )
