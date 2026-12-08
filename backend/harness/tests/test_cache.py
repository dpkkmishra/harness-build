"""Answer matching, isolation, admission limits and model failure fallback."""

import math

import pytest
from pydantic import ValidationError

from harness_builder import (
    AnswerCacheConfig,
    ContextConfig,
    HarnessDefinition,
    HashEmbedder,
    MemoryAnswerCache,
    PermissionsConfig,
    ToolsConfig,
    detail_guard,
    normalise_question,
    scope_key,
)
from harness_builder.demo.embedders import RecordedEmbedder
from harness_builder.demo.recorded_vectors import RECORDED_DIMENSIONS, RECORDED_VECTORS

SEMANTIC = AnswerCacheConfig(enabled=True, match="semantic")
ANNUAL, NINE, EXPORT, LOWER, REWORD, MONTHLY, EIGHT, NEGATED = RECORDED_VECTORS


@pytest.mark.parametrize(
    ("text", "normal"),
    [
        ("", ""),
        (" ?! .! ", ""),
        ("  straße\tÉTÉ  \uff14? ! ", "strasse été \uff14"),
        ("  WHY?!\n Now...  ", "why?! now"),
        ("Why: ", "why:"),
    ],
)
def test_normalise(text, normal):
    assert normalise_question(text) == normal


@pytest.mark.parametrize(
    ("a", "b", "result"),
    [
        ("", "?!", None),
        ("1,225.50 then 3", "3 50 225 1", None),
        ("1,225.50", "1,225.05", "different_numbers"),
        ("30", "30 45", "different_numbers"),
        ("30 30", "30", "different_numbers"),
        ("\uff18 times", "\uff19 times", "different_numbers"),
        ("DON'T", "do", "different_negation"),
        ("cannot", "can", "different_negation"),
        ("know nothing", "notary", None),
        ("without", "NEVER", None),
        ("No, gracias", "sí", "different_negation"),
        ("didn\u2019t", "did", "different_negation"),
    ],
)
def test_details(a, b, result):
    assert detail_guard(a, b) == detail_guard(b, a) == result


@pytest.mark.parametrize(
    "settings",
    [
        {"min_similarity": 0.49},
        {"min_similarity": 1.001},
        {"ttl_seconds": 0},
        {"ttl_seconds": 86401},
        {"match": "substring"},
    ],
)
def test_config_bounds(settings):
    with pytest.raises(ValidationError):
        AnswerCacheConfig.model_validate(settings)


def test_scope_fingerprint():
    definition = HarnessDefinition(id="first", name="First")
    key = scope_key(definition, "model")
    assert len(key) == 64 and int(key, 16) > 0
    cosmetic = {"id": "second", "name": "Second", "description": "Changed", "cache": SEMANTIC}
    assert scope_key(definition.model_copy(update=cosmetic), "model") == key
    assert scope_key(definition, "other") != key
    for change in [
        {"context": ContextConfig(system_prompt="changed")},
        {"tools": ToolsConfig(enabled=["new"])},
        {"permissions": PermissionsConfig(default="deny")},
    ]:
        assert scope_key(definition.model_copy(update=change), "model") != key


async def test_exact_expiry_replacement_and_eviction():
    cache = MemoryAnswerCache(max_entries=2)

    async def lookup(q, when=0, scope="a", ttl=10):
        return await cache.lookup(
            q, scope=scope, config=AnswerCacheConfig(ttl_seconds=ttl), now=when
        )

    await cache.store("First", "a", scope="a", now=0)
    await cache.store("Second", "b", scope="a", now=1)
    await cache.store("FIRST!", "updated", scope="a", now=2)
    await cache.store("Third", "c", scope="b", now=3)
    assert not (await lookup("Second")).hit
    hit = await lookup("First", 11.9)
    assert (hit.answer, hit.matched_question, hit.kind) == ("updated", "FIRST!", "exact")
    assert hit.age_seconds == pytest.approx(9.9)
    assert not (await lookup("Third", 3)).hit
    assert not (await lookup("First", 12)).hit
    assert not (await lookup("First", 12, ttl=100)).hit
    assert (await lookup("Third", 12, scope="b", ttl=100)).answer == "c"


async def test_size_limits():
    cache = MemoryAnswerCache()
    for size_q, size_a, stored in [(2000, 20000, True), (2001, 1, False), (1, 20001, False)]:
        question = "q" * size_q
        await cache.store(question, "a" * size_a, scope="a", now=0)
        found = await cache.lookup(question, scope="a", config=SEMANTIC, now=0)
        assert found.hit is stored


@pytest.mark.parametrize(
    ("stored", "q", "score", "reason"),
    [
        (ANNUAL, REWORD, 0.969, None),
        (ANNUAL, MONTHLY, 0.931, "below_threshold"),
        (NINE, EIGHT, 0.966, "different_numbers"),
        (EXPORT, NEGATED, 0.959, "different_negation"),
    ],
)
async def test_semantic_decisions(stored, q, score, reason):
    cache = MemoryAnswerCache(RecordedEmbedder())
    await cache.store(stored, "answer", scope="a", now=2)
    await cache.store(q, "private", scope="b", now=2)
    found = await cache.lookup(q, scope="a", now=4, config=SEMANTIC)
    assert found.similarity == pytest.approx(score, abs=0.005)
    assert found.matched_question == stored and found.rejected == reason and found.age_seconds == 2
    assert found.semantic_available and found.hit is (reason is None)
    assert found.answer == ("answer" if found.hit else None)
    assert found.kind == ("semantic" if found.hit else None)
    permissive = SEMANTIC.model_copy(update={"guard_details": False, "min_similarity": 0.5})
    assert (await cache.lookup(q, scope="a", now=4, config=permissive)).hit
    assert not (await cache.lookup(q, scope="c", now=4, config=permissive)).hit


async def test_recorded_and_fallback_vectors():
    embedder = RecordedEmbedder()
    a, lower, other = await embedder.embed([ANNUAL, LOWER, "unrecorded"])
    assert a == list(RECORDED_VECTORS[ANNUAL])
    assert sum(x * y for x, y in zip(a, lower, strict=True)) / (
        math.hypot(*a) * math.hypot(*lower)
    ) == pytest.approx(0.963, abs=0.005)
    assert [other] == await HashEmbedder(RECORDED_DIMENSIONS).embed(["unrecorded"])


async def test_embedding_failure_and_exact_first():
    class Counting(RecordedEmbedder):
        def __init__(self):
            self.calls = []
            self.fail = False

        async def embed(self, texts):
            self.calls.extend(texts)
            if self.fail:
                raise RuntimeError
            return await super().embed(texts)

    embedder = Counting()
    cache = MemoryAnswerCache(embedder)
    await cache.store(ANNUAL, "answer", scope="a", now=0)
    embedder.fail = True
    found = await cache.lookup(LOWER, scope="a", config=SEMANTIC, now=1)
    assert found.hit and found.kind == "exact" and found.similarity is None
    assert embedder.calls == [ANNUAL]
    found = await cache.lookup(REWORD, scope="a", config=SEMANTIC, now=1)
    assert not found.hit and not found.semantic_available and found.similarity is None
    await cache.store(NINE, "exact only", scope="a", now=1)
    assert (await cache.lookup(NINE, scope="a", config=SEMANTIC, now=2)).answer == "exact only"
    embedder.fail = False
    found = await cache.lookup(EIGHT, scope="a", config=SEMANTIC, now=3)
    assert found.matched_question == ANNUAL
    assert embedder.calls == [ANNUAL, REWORD, NINE, EIGHT]


async def test_unscored_embedder_never_called():
    class Unscored(HashEmbedder):
        async def embed(self, texts):
            pytest.fail("Hash similarities cannot be used to match answers")

    cache = MemoryAnswerCache(Unscored())
    await cache.store("first", "answer", scope="demo", now=0)
    result = await cache.lookup("other", scope="demo", config=SEMANTIC, now=1)
    assert not result.semantic_available and not result.hit
