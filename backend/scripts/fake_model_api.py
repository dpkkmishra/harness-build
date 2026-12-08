r"""An offline stand-in for Claude, OpenAI embeddings and Deepgram speech-to-text.

It answers messages by simple rules, embeds text with a local hash and returns
a fixed transcript selected by recording length. Use placeholder keys for all three.
Run both from the `backend` folder:

    uv run python scripts/fake_model_api.py --port 8423

    HARNESS_BUILDER_LIVE_ENABLED=true ANTHROPIC_API_KEY=stand-in \
      HARNESS_BUILDER_MODEL=stand-in-model HARNESS_BUILDER_MODEL_BASE_URL=http://127.0.0.1:8423 \
      HARNESS_BUILDER_EMBEDDINGS_ENABLED=true OPENAI_API_KEY=stand-in \
      HARNESS_BUILDER_EMBEDDINGS_BASE_URL=http://127.0.0.1:8423/v1 \
      HARNESS_BUILDER_SPEECH_ENABLED=true DEEPGRAM_API_KEY=stand-in \
      HARNESS_BUILDER_SPEECH_BASE_URL=http://127.0.0.1:8423 \
      uv run uvicorn src.main:app --port 8421

Like the real service, it refuses a conversation that is not well formed:
hidden reasoning sent back after anything before it changed, a tool call
without its result, or an empty message. A harness that edits history
carelessly fails here too.
"""

import argparse
import hashlib
import json
import re

import uvicorn
from pydantic import JsonValue
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from harness_builder.retrieval import HashEmbedder

type Block = dict[str, JsonValue]
type Body = dict[str, JsonValue]

COMPACTION_NOTE = "[Earlier conversation compacted:"
_REASONING = ("thinking", "redacted_thinking")
_CALCULATION = re.compile(r"\d[\d\s.()]*[-+*/%][-+*/%\d\s.()]*\d")


class _Rejected(Exception):
    """The request is not one the real service would accept."""


def _digest(*parts: JsonValue) -> str:
    text = json.dumps(parts, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


def _signature(body: Body, earlier: list[JsonValue]) -> str:
    """Tie reasoning to the system prompt, the tools and every message before it."""
    return "standin-" + _digest(body.get("system"), body.get("tools"), earlier)[:40]


def _blocks(message: JsonValue) -> list[Block]:
    if not isinstance(message, dict) or message.get("role") not in ("user", "assistant"):
        raise _Rejected("Each message needs a role of user or assistant.")
    content = message.get("content")
    if isinstance(content, str):
        text: Block = {"type": "text", "text": content}
        return [text]
    if not isinstance(content, list) or not content:
        raise _Rejected("Each message needs at least one content block.")
    blocks = [block for block in content if isinstance(block, dict)]
    if len(blocks) != len(content):
        raise _Rejected("Each content block must be an object.")
    return blocks


def _text(blocks: list[Block]) -> str:
    return " ".join(str(block.get("text", "")) for block in blocks if block.get("type") == "text")


def _check(body: Body) -> list[JsonValue]:
    """Refuse what the real service refuses, so mistakes show up without a key."""
    messages = body.get("messages")
    if not isinstance(messages, list) or not messages:
        raise _Rejected("The request needs at least one message.")
    owed: set[JsonValue] = set()
    for index, message in enumerate(messages):
        blocks = _blocks(message)
        role = message["role"] if isinstance(message, dict) else None
        results = {
            block.get("tool_use_id") for block in blocks if block.get("type") == "tool_result"
        }
        if owed != results:
            raise _Rejected(f"Message {index} must answer exactly the tool calls before it.")
        owed = set()
        for block in blocks:
            kind = block.get("type")
            if kind == "text" and not str(block.get("text", "")).strip():
                raise _Rejected(f"Message {index} has a text block with nothing in it.")
            if role == "assistant" and kind == "tool_use":
                owed.add(block.get("id"))
            if kind in _REASONING and block.get("signature") != _signature(body, messages[:index]):
                raise _Rejected(
                    f"Message {index} holds reasoning from a different conversation history."
                )
    if owed or not isinstance(messages[-1], dict) or messages[-1].get("role") != "user":
        raise _Rejected("The conversation must end with a user message.")
    return messages


def _earlier_questions(messages: list[JsonValue]) -> list[str]:
    questions = []
    for message in messages:
        if isinstance(message, dict) and message.get("role") == "user":
            blocks = [
                block
                for block in _blocks(message)
                if not str(block.get("text", "")).startswith(COMPACTION_NOTE)
            ]
            if text := _text(blocks):
                questions.append(text)
    return questions


def _after_tool(messages: list[JsonValue], result: Block) -> str:
    names = {
        block.get("id"): block.get("name")
        for block in _blocks(messages[-2])
        if block.get("type") == "tool_use"
    }
    content = result.get("content")
    shown = content if isinstance(content, str) else json.dumps(content)
    if result.get("is_error"):
        return f"I could not do that: {shown[:200]}"
    match names.get(result.get("tool_use_id")):
        case "calculator":
            return f"The result is {shown}."
        case "add_note":
            return "Saved."
        case _:
            return f"Done. {shown[:200]}"


def _reply(body: Body, messages: list[JsonValue]) -> tuple[list[Block], str]:
    """Choose the reply by rule, so the same conversation always gets the same answer."""
    tools = body.get("tools")
    offered = (
        {tool.get("name") for tool in tools if isinstance(tool, dict)}
        if isinstance(tools, list)
        else set()
    )
    last = _blocks(messages[-1])
    for block in last:
        if block.get("type") == "tool_result":
            return [{"type": "text", "text": _after_tool(messages, block)}], "end_turn"
    question = _text(last)
    call: Block = {"type": "tool_use", "id": "toolu_standin_" + _digest(messages)[:16]}
    calculation = _CALCULATION.search(question)
    if calculation and "calculator" in offered:
        reasoning: Block = {
            "type": "thinking",
            "thinking": "",
            "signature": _signature(body, messages),
        }
        call |= {"name": "calculator", "input": {"expression": calculation.group().strip()}}
        return [reasoning, call], "tool_use"
    if "note" in question.lower() and "add_note" in offered:
        call |= {"name": "add_note", "input": {"text": question}}
        return [call], "tool_use"
    if "earlier" in question.lower():
        earlier = _earlier_questions(messages[:-1])
        answer = "Earlier you asked: " + " | ".join(earlier) if earlier else "Nothing yet."
        return [{"type": "text", "text": answer}], "end_turn"
    return [{"type": "text", "text": f"Stand-in model here. You asked: {question}"}], "end_turn"


async def create_message(request: Request) -> JSONResponse:
    """Answer one Messages request, or refuse it the way the real service would."""
    try:
        body = await request.json()
        if not isinstance(body, dict):
            raise _Rejected("The request body must be an object.")
        messages = _check(body)
        content, stop_reason = _reply(body, messages)
    except (_Rejected, ValueError) as exc:
        error = {"type": "invalid_request_error", "message": str(exc)}
        return JSONResponse({"type": "error", "error": error}, status_code=400)
    return JSONResponse(
        {
            "id": "msg_standin_" + _digest(body)[:16],
            "type": "message",
            "role": "assistant",
            "model": body.get("model", "stand-in"),
            "content": content,
            "stop_reason": stop_reason,
            "stop_sequence": None,
            "usage": {
                "input_tokens": max(1, len(json.dumps(body)) // 4),
                "output_tokens": max(1, len(json.dumps(content)) // 4),
            },
        }
    )


async def create_embeddings(request: Request) -> JSONResponse:
    """Return deterministic 64-dimensional vectors in OpenAI's response format."""
    body = await request.json()
    texts = body.get("input")
    if isinstance(texts, str):
        texts = [texts]
    if not isinstance(texts, list) or not all(isinstance(text, str) for text in texts):
        return JSONResponse({"error": {"message": "Expected text input."}}, status_code=400)
    vectors = await HashEmbedder(dimensions=64).embed(texts)
    tokens = sum(max(1, len(text) // 4) for text in texts)
    return JSONResponse(
        {
            "object": "list",
            "model": body.get("model"),
            "data": [
                {"object": "embedding", "index": index, "embedding": vector}
                for index, vector in enumerate(vectors)
            ],
            "usage": {"prompt_tokens": tokens, "total_tokens": tokens},
        }
    )


async def listen(request: Request) -> JSONResponse:
    """Return a short, low-confidence transcript for recordings below 200 bytes."""
    tiny = len(await request.body()) < 200
    alternative = {
        "transcript": "uh the thursday" if tiny else "Can I come in Thursday morning?",
        "confidence": 0.31 if tiny else 0.93,
    }
    return JSONResponse(
        {"results": {"channels": [{"alternatives": [alternative]}]}, "metadata": {"duration": 2.4}}
    )


app = Starlette(
    routes=[
        Route("/v1/messages", create_message, methods=["POST"]),
        Route("/v1/embeddings", create_embeddings, methods=["POST"]),
        Route("/v1/listen", listen, methods=["POST"]),
    ]
)


def main() -> None:
    """Serve the stand-in on this machine only."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=8423)
    arguments = parser.parse_args()
    uvicorn.run(app, host="127.0.0.1", port=arguments.port, log_level="warning")


if __name__ == "__main__":
    main()
