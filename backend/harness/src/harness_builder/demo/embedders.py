"""Offline embeddings for the answer-cache scenarios."""

from collections.abc import Sequence

from ..retrieval import HashEmbedder
from .recorded_vectors import RECORDED_DIMENSIONS, RECORDED_VECTORS


class RecordedEmbedder:
    """Vectors recorded from the real model let the cache demo show real similarities offline."""

    name = "recorded text-embedding-3-small"
    relevance_floor = 0.3

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        fallback = HashEmbedder(RECORDED_DIMENSIONS)
        vectors = []
        for text in texts:
            if text in RECORDED_VECTORS:
                vectors.append(list(RECORDED_VECTORS[text]))
            else:
                vectors.extend(await fallback.embed([text]))
        return vectors
