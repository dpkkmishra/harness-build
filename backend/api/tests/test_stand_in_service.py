"""Live questions, embeddings and recordings through the in-process stand-in services.

Nothing here leaves the process: the SDK's own HTTP client is pointed at the
stand-in application. Unlike the scripted client in `harness/tests`, this
exercises the SDK's real request building and response parsing, and the
stand-in refuses a badly formed conversation the way the real service does.
"""

import json
import logging
from unittest.mock import Mock

import anthropic
import httpx2
import pytest
from openai import AsyncOpenAI
from scripts.fake_model_api import app as model_service
from starlette.testclient import TestClient

from harness_builder import (
    CompactionConfig,
    ContextCompacted,
    Harness,
    Message,
    ModelError,
    ModelRequest,
    ProviderBlock,
    TextBlock,
)
from harness_builder.adapters.anthropic import AnthropicModel
from harness_builder.demo import DemoWorkspace, demo_tools, get_preset
from harness_builder.demo.knowledge import KNOWLEDGE
from src import create_app
from src.settings import Settings

from .test_live import _live
from .test_session import ORIGIN, PATH, _connect, _receive, _run, _until_ended, _until_permission

EVERYDAY = get_preset("everyday-assistant")
MODEL = "claude-haiku-5-5"


def _client() -> anthropic.AsyncAnthropic:
    return anthropic.AsyncAnthropic(
        api_key="stand-in",
        base_url="http://127.0.0.1:8423",
        http_client=anthropic.DefaultAsyncHttpxClient(
            transport=httpx2.ASGITransport(app=model_service)
        ),
        max_retries=0,
    )


def _harness(definition=EVERYDAY) -> Harness:
    return Harness(
        definition,
        model=AnthropicModel(model=MODEL, client=_client(), effort="low"),
        tools=demo_tools(DemoWorkspace()),
    )


async def test_a_tool_call_with_reasoning_round_trips_through_the_sdk():
    """The reasoning the service signed is accepted when the harness sends it back."""
    result = await _harness().run("What is 17 * 23?")
    assert (result.status, result.answer) == ("completed", "The result is 391.")
    assert any(isinstance(block, ProviderBlock) for block in result.messages[1].content)
    assert result.usage.input_tokens > 0


async def test_a_later_question_carries_the_earlier_exchange():
    """History from one run is accepted as the start of the next."""
    harness = _harness()
    first = await harness.run("What is 17 * 23?")
    second = await harness.run("What did I ask earlier?", history=first.messages)
    assert second.answer == "Earlier you asked: What is 17 * 23?"


async def test_the_service_refuses_reasoning_after_history_was_edited():
    """The check this file relies on is real: a changed prefix is refused."""
    first = await _harness().run("What is 17 * 23?")
    edited = [Message.user_text("What is 17 * 24?"), *first.messages[1:]]
    request = ModelRequest(
        system=EVERYDAY.context.system_prompt,
        messages=[*edited, Message.user_text("And again?")],
        tools=[],
        max_output_tokens=100,
    )
    with pytest.raises(ModelError, match="rejected"):
        await AnthropicModel(model=MODEL, client=_client()).complete(request)


async def test_compaction_never_sends_back_reasoning_it_invalidated():
    """A conversation compacted between and during runs stays acceptable to the service."""
    context = EVERYDAY.context.model_copy(
        update={
            "compaction": CompactionConfig(
                enabled=True, trigger_tokens=250, keep_last_messages=2, keep_question=True
            )
        }
    )
    harness = _harness(EVERYDAY.model_copy(update={"context": context}))
    history: list[Message] = []
    compactions = 0
    for number in range(2, 9):
        result = await harness.run(f"What is {number} * 3?", history=history)
        assert (result.status, result.answer) == ("completed", f"The result is {number * 3}.")
        compactions += sum(isinstance(event, ContextCompacted) for event in result.events)
        history = result.messages
    assert compactions >= 2, "the conversation must be compacted for this test to mean anything"
    kept = [block for message in history for block in message.content]
    assert any(isinstance(block, TextBlock) for block in kept)


def test_live_questions_over_the_socket_with_the_real_client():
    """The whole server path: a calculation, memory, a new harness and a permission question."""
    settings = Settings(live_enabled=True, model_api_key="stand-in")
    app = create_app(settings, model_client=_client())

    def live(question, definition=EVERYDAY):
        return {
            "type": "run",
            "mode": "live",
            "definition": definition.model_dump(mode="json"),
            "question": question,
        }

    with TestClient(app) as client, _connect(client) as ws:
        ws.send_json(live("What is 17 * 23?"))
        events, ended = _until_ended(ws)
        assert events[-1]["answer"] == "The result is 391."
        assert ended["history_messages"] == 4

        ws.send_json(live("What did I ask earlier?"))
        events, ended = _until_ended(ws)
        assert events[-1]["answer"] == "Earlier you asked: What is 17 * 23?"
        assert ended["history_messages"] == 6

        ws.send_json(live("Save a note saying ship on Friday"))
        request = _until_permission(ws)
        ws.send_json({"type": "permission", "tool_use_id": request["tool_use_id"], "allow": True})
        events, _ = _until_ended(ws)
        assert events[-1]["answer"] == "Saved."

        ws.send_json(live("What did I ask earlier?", get_preset("long-run-researcher")))
        events, ended = _until_ended(ws)
        assert events[-1]["answer"] == "Nothing yet."
        assert ended["history_messages"] == 2

        ws.send_json({"type": "reset"})
        assert _receive(ws) == {"type": "reset_done"}
        assert PATH == "/ws/session"


def test_grounded_retrieval_and_speech_share_owned_clients(monkeypatch, caplog):
    """Exercise both real adapters, the shared index and the offline script in one process."""
    caplog.set_level(logging.DEBUG)
    monkeypatch.setenv("OPENAI_BASE_URL", "https://wrong.invalid")
    monkeypatch.delenv("HARNESS_BUILDER_EMBEDDINGS_BASE_URL", raising=False)
    embeddings_url = Settings.from_env().embeddings_base_url
    assert embeddings_url == "https://api.openai.com/v1"
    settings = Settings(
        live_enabled=True,
        model_api_key="stand-in",
        embeddings_enabled=True,
        embeddings_api_key="private-embedding-key",
        embedding_model="stand-in-vector",
        embeddings_seconds=2.5,
        trusted_proxy_hops=1,
        speech_enabled=True,
        speech_api_key="private-speech-key",
        speech_base_url="http://localhost:8423",
        speech_seconds=3.5,
    )
    requests = []

    async def record(request):
        requests.append(request)

    embedding_http = httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=model_service), event_hooks={"request": [record]}
    )

    def sdk(**kwargs):
        return AsyncOpenAI(**kwargs, http_client=embedding_http)

    speech_http = httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=model_service), event_hooks={"request": [record]}
    )
    embedding_factory = Mock(side_effect=sdk)
    speech_factory = Mock(return_value=speech_http)
    monkeypatch.setattr("src.app.AsyncOpenAI", embedding_factory)
    model_client = _client()
    monkeypatch.setattr("src.app.AsyncClient", speech_factory)
    definition = get_preset("grounded-researcher").model_dump(mode="json")
    question = "privatewarranty question about a hardware warranty"
    app = create_app(settings, model_client=model_client)
    speech_cases = [(199, "uh the thursday", 0.31), (200, "Can I come in Thursday morning?", 0.93)]
    with TestClient(app) as client:
        for index in range(2):
            with _connect(client, forwarded=str(index)) as ws:
                ws.send_json(_live(question, definition))
                events, _ = _until_ended(ws)
                (search,) = [e for e in events if e["type"] == "context_retrieved"]
                assert (search["mode_used"], search["embedder"]) == ("hybrid", "stand-in-vector")
        count = len(requests)
        with _connect(client) as ws:
            ws.send_json(_run("refund-window", definition))
            events, _ = _until_ended(ws)
            (search,) = [e for e in events if e["type"] == "context_retrieved"]
            assert search["embedder"] == "local-hash"
            assert len(requests) == count
        batches = [json.loads(r.content)["input"] for r in requests]
        assert batches.count([p.text for p in KNOWLEDGE]) == 1
        assert all(str(r.url) == embeddings_url + "/embeddings" for r in requests)
        assert all(r.headers["authorization"] == "Bearer private-embedding-key" for r in requests)
        for size, transcript, confidence in speech_cases:
            response = client.post(
                "/speech/transcribe",
                content=b"z" * size,
                headers={**ORIGIN, "content-type": "audio/wav"},
            )
            assert response.status_code == 200
            assert response.json() == {
                "transcript": transcript,
                "confidence": confidence,
                "duration_ms": 2400,
            }
            assert requests[-1].headers["authorization"] == "Token private-speech-key"
            assert str(requests[-1].url).startswith(settings.speech_base_url + "/v1/listen?")
    assert embedding_http.is_closed and speech_http.is_closed
    assert not model_client.is_closed()
    embedding_factory.assert_called_once_with(
        api_key="private-embedding-key", base_url=embeddings_url, timeout=2.5, max_retries=1
    )
    speech_factory.assert_called_once_with(timeout=3.5, follow_redirects=False)
    for private in (
        "privatewarranty",
        "private-embedding-key",
        "private-speech-key",
        "z" * 199,
        "Can I come in Thursday morning?",
        "uh the thursday",
    ):
        assert private not in caplog.text


async def test_stand_in_embeddings_accept_one_string_or_a_batch():
    async with httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=model_service), base_url="http://stand-in"
    ) as client:

        async def embed(value):
            response = await client.post("/v1/embeddings", json={"input": value, "model": "test"})
            body = response.json()
            assert body["object"] == "list" and body["model"] == "test"
            assert body["usage"]["total_tokens"] == body["usage"]["prompt_tokens"] > 0
            assert [item["index"] for item in body["data"]] == list(range(len(body["data"])))
            return [item["embedding"] for item in body["data"]]

        (first,) = await embed("hardware warranty")
        same, related, unrelated = await embed(
            ["hardware warranty", "hardware warranty policy", "book appointment"]
        )
        assert len(first) == 64 and same == first
        assert sum(a * b for a, b in zip(first, related, strict=True)) > sum(
            a * b for a, b in zip(first, unrelated, strict=True)
        )
