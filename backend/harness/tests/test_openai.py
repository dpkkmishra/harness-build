"""The embedding adapter's batch, ordering and error contracts."""

from unittest.mock import AsyncMock, Mock

import httpx2
import openai
import pytest
from openai.types import Embedding

from harness_builder import EmbeddingError
from harness_builder.adapters.openai import OpenAIEmbedder
from harness_builder.demo import demo_retriever, get_preset


def _client(**kwargs):
    return Mock(embeddings=Mock(create=AsyncMock(**kwargs)))


async def test_request_and_order():
    response = Mock(
        data=[
            Embedding(object="embedding", index=1, embedding=[0, 1]),
            Embedding(object="embedding", index=0, embedding=[1, 0]),
        ]
    )
    client = _client(return_value=response)
    embedder = OpenAIEmbedder(model="custom", client=client)
    assert embedder.name == "custom"
    assert await embedder.embed(("first", "second")) == [[1, 0], [0, 1]]
    client.embeddings.create.assert_awaited_once_with(model="custom", input=["first", "second"])


async def test_input_limits_before_any_call():
    client = _client(return_value=Mock(data=[]))
    embedder = OpenAIEmbedder(client=client)
    assert embedder.name == "text-embedding-3-small"
    assert await embedder.embed([]) == []
    for texts in (["a"] * 257, ["ok", "a" * 8001]):
        with pytest.raises(ValueError):
            await embedder.embed(texts)
    client.embeddings.create.assert_not_awaited()
    await embedder.embed(["a" * 8000] + ["x"] * 255)
    client.embeddings.create.assert_awaited_once()


_REQUEST = httpx2.Request("POST", "https://stand-in.invalid")
_RESPONSE = httpx2.Response(400, request=_REQUEST)
_PRIVATE = "private service error"
_ERRORS = [
    cls(_PRIVATE, response=_RESPONSE, body=None)
    for cls in (
        openai.BadRequestError,
        openai.AuthenticationError,
        openai.PermissionDeniedError,
        openai.NotFoundError,
        openai.ConflictError,
        openai.UnprocessableEntityError,
        openai.RateLimitError,
        openai.InternalServerError,
        openai.APIStatusError,
    )
] + [
    openai.APIConnectionError(request=_REQUEST, message=_PRIVATE),
    openai.APITimeoutError(_REQUEST),
    openai.APIResponseValidationError(_RESPONSE, None, message=_PRIVATE),
    openai.OpenAIError(_PRIVATE),
    ValueError(_PRIVATE),
]


@pytest.mark.parametrize("error", _ERRORS, ids=lambda error: type(error).__name__)
async def test_safe_chained_errors(error):
    embedder = OpenAIEmbedder(client=_client(side_effect=error))
    with pytest.raises(EmbeddingError) as caught:
        await embedder.embed(["private question"])
    assert str(caught.value) == "The embedding service could not embed the text."
    assert caught.value.__cause__ is error


async def test_failed_embeddings_fall_back_to_handbook_keywords():
    retriever = demo_retriever(OpenAIEmbedder(client=_client(side_effect=_ERRORS[0])))
    config = get_preset("grounded-researcher").retrieval
    result = await retriever.retrieve("hardware warranty", ["hardware warranty"], config)
    assert (result.mode_used, result.embedder) == ("keyword", None)
    assert result.passages[0].id == "hardware-warranty"
    assert all(p.vector_rank is None for p in result.passages)


def test_relevance_floor_is_checked_and_exposed():
    """The floor is how the retriever knows this model's similarities carry meaning."""
    from typing import cast

    from openai import AsyncOpenAI

    from harness_builder.adapters.openai import OpenAIEmbedder

    client = cast(AsyncOpenAI, object())
    assert OpenAIEmbedder(client=client).relevance_floor == 0.3
    assert OpenAIEmbedder(client=client, relevance_floor=None).relevance_floor is None
    for bad in (0, 1, -0.2, 1.5):
        with pytest.raises(ValueError):
            OpenAIEmbedder(client=client, relevance_floor=bad)
