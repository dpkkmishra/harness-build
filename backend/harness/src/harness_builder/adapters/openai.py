"""Adapt OpenAI embeddings to the retrieval interface."""

import logging
from collections.abc import Sequence
from contextvars import ContextVar

try:
    from openai import AsyncOpenAI
except ImportError as exc:
    raise ImportError("To use the OpenAI adapter, install harness-builder[openai].") from exc

from ..retrieval import EmbeddingError

__all__ = ["OpenAIEmbedder"]

_in_embedding_call = ContextVar("harness_builder_embedding_call", default=False)


def _allow_log(record: logging.LogRecord) -> bool:
    return record.levelno > logging.DEBUG or not _in_embedding_call.get()


# SDK debug records can contain the input text and service response headers.
for _logger in ("openai._base_client", "openai._response"):
    logging.getLogger(_logger).addFilter(_allow_log)


class OpenAIEmbedder:
    """Embed text with OpenAI's embeddings endpoint. Implements `Embedder`."""

    def __init__(
        self,
        *,
        model: str = "text-embedding-3-small",
        client: AsyncOpenAI | None = None,
        relevance_floor: float | None = 0.3,
    ) -> None:
        """Wrap a client.

        `relevance_floor` is the cosine similarity at or above which this
        model's vectors mean two texts are about the same thing. A passage
        that close to the question is kept even when they share no word.
        The default was measured for `text-embedding-3-small`: related
        passages scored 0.34 and up, unrelated ones 0.15 and down. Pass
        `None` to use similarities for ranking only.
        """
        if relevance_floor is not None and not 0 < relevance_floor < 1:
            raise ValueError("relevance_floor must be between 0 and 1.")
        self.name = model
        self.relevance_floor = relevance_floor
        self._client = (
            AsyncOpenAI(base_url="https://api.openai.com/v1") if client is None else client
        )

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Embed one bounded batch and restore its input order."""
        if not texts:
            return []
        if len(texts) > 256 or any(len(text) > 8000 for text in texts):
            raise ValueError("A batch may contain at most 256 texts of up to 8000 characters each.")
        token = _in_embedding_call.set(True)
        try:
            response = await self._client.embeddings.create(model=self.name, input=list(texts))
            return [item.embedding for item in sorted(response.data, key=lambda item: item.index)]
        except Exception as exc:
            raise EmbeddingError("The embedding service could not embed the text.") from exc
        finally:
            _in_embedding_call.reset(token)
