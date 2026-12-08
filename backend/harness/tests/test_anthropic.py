"""The exact Messages wire format, supported outcomes and safe failures."""

import asyncio
import importlib
import sys

import pytest
from anthropic import types

from harness_builder import (
    CompactionConfig,
    ContextCompacted,
    Message,
    ModelError,
    ProviderBlock,
    Run,
    TextBlock,
    ToolResultBlock,
    ToolUseBlock,
    Usage,
)
from harness_builder.adapters.anthropic import AnthropicModel

from .anthropic_client import ANSWER, MODEL, THINKING, StandIn, errors, message, tool
from .conftest import ADD_SPEC, make_harness, request

ASK = Message.user_text("Question")
ADD = tool("add", a=2, b=3)


async def test_request():
    """Only supported fields and nonempty or provider-owned blocks reach the SDK."""
    fake = StandIn(message(ANSWER))
    model = AnthropicModel(model=MODEL, client=fake.client, effort="high", thinking="disabled")
    call = ToolUseBlock(id="t1", name="add", input={"a": 2, "b": 3})
    req = request(
        ASK,
        Message(
            role="assistant",
            content=[
                ProviderBlock(provider="other", data={"foreign": True}),
                TextBlock(text=""),
                call,
            ],
        ),
        Message(
            role="user", content=[ToolResultBlock(tool_use_id="t1", content="error", is_error=True)]
        ),
    ).model_copy(update={"system": "Be brief.", "tools": [ADD_SPEC]})
    await model.complete(req)
    assert fake.calls == [
        {
            "model": MODEL,
            "max_tokens": 10,
            "system": "Be brief.",
            "tools": [ADD_SPEC.model_dump(include={"name", "description", "input_schema"})],
            "thinking": {"type": "disabled"},
            "output_config": {"effort": "high"},
            "messages": [
                {"role": "user", "content": [{"type": "text", "text": "Question"}]},
                {"role": "assistant", "content": [ADD.to_dict()]},
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": "t1",
                            "content": "error",
                            "is_error": True,
                        }
                    ],
                },
            ],
        }
    ]


@pytest.mark.parametrize(
    ("reason", "expected"),
    [
        ("end_turn", "end_turn"),
        ("stop_sequence", "end_turn"),
        ("tool_use", "tool_use"),
        ("max_tokens", "max_tokens"),
        ("refusal", "refusal"),
    ],
)
async def test_response(reason, expected):
    """Map known stops and discard refused or unfinished tool uses."""
    has_tool = reason in ("tool_use", "max_tokens", "refusal")
    fake = StandIn(message(ANSWER, *([ADD] if has_tool else []), reason=reason))
    response = await AnthropicModel(model=MODEL, client=fake.client).complete(request(ASK))
    assert fake.calls == [
        {
            "model": MODEL,
            "max_tokens": 10,
            "thinking": {"type": "adaptive"},
            "messages": [{"role": "user", "content": [{"type": "text", "text": "Question"}]}],
        }
    ]
    assert response.stop_reason == expected
    assert response.content == [
        TextBlock(text="Five."),
        *(
            [ToolUseBlock(id="t1", name="add", input={"a": 2, "b": 3})]
            if reason == "tool_use"
            else []
        ),
    ]
    assert response.usage == Usage(input_tokens=3, output_tokens=2)


@pytest.mark.parametrize("reason", ["tool_use", "pause_turn"])
async def test_unsupported(reason):
    """Unknown stops and missing tool calls have the same public error."""
    model = AnthropicModel(model=MODEL, client=StandIn(message(ANSWER, reason=reason)).client)
    with pytest.raises(ModelError) as caught:
        await model.complete(request(ASK))
    assert str(caught.value) == "The model stopped in a way this harness does not support."


@pytest.mark.parametrize("error,expected", errors())
async def test_errors(error, expected):
    """Only fixed messages are public and the SDK error remains the cause."""
    with pytest.raises(ModelError) as caught:
        await AnthropicModel(model=MODEL, client=StandIn(error).client).complete(request(ASK))
    assert str(caught.value) == expected
    assert caught.value.__cause__ is error


async def test_cancelled():
    """Cancellation can interrupt the model call without becoming a model failure."""
    interrupted = asyncio.CancelledError()
    with pytest.raises(asyncio.CancelledError) as caught:
        await AnthropicModel(model=MODEL, client=StandIn(interrupted).client).complete(request(ASK))
    assert caught.value is interrupted


@pytest.mark.parametrize(
    "messages",
    [
        [],
        [Message(role="assistant", content=[TextBlock(text="a")])],
        [Message(role="assistant", content=[ProviderBlock(provider="other", data={})]), ASK],
    ],
)
async def test_unsendable(messages):
    """Reject a prefill or missing sendable content before calling the client."""
    fake = StandIn()
    with pytest.raises(ModelError) as caught:
        await AnthropicModel(model=MODEL, client=fake.client).complete(request(*messages))
    assert str(caught.value) == "The conversation cannot be sent to the model."
    assert fake.calls == []


@pytest.mark.parametrize("effort", ["xhigh", "max"])
def test_disabled_thinking(effort):
    """The two highest effort levels require adaptive thinking."""
    with pytest.raises(ValueError):
        AnthropicModel(model=MODEL, thinking="disabled", effort=effort)


def test_optional_sdk(monkeypatch):
    """Import the public package anew with the optional SDK unavailable."""
    with monkeypatch.context() as patch:
        for name in list(sys.modules):
            if name == "harness_builder" or name.startswith("harness_builder."):
                patch.delitem(sys.modules, name)
        patch.setitem(sys.modules, "anthropic", None)
        assert importlib.import_module("harness_builder").Run
        with pytest.raises(
            ImportError,
            match=r"(?i)install harness-builder\[anthropic\]",
        ) as caught:
            importlib.import_module("harness_builder.adapters.anthropic")
        assert caught.value.__cause__ is not None


async def test_signed_tool_exchange():
    """Replay signed and redacted blocks in order alongside a successful tool call."""
    redacted = types.RedactedThinkingBlock(type="redacted_thinking", data="opaque")
    usage = types.Usage(
        input_tokens=9, output_tokens=7, cache_read_input_tokens=3, cache_creation_input_tokens=2
    )
    fake = StandIn(
        message(THINKING, redacted, ADD, reason="tool_use", usage=usage), message(ANSWER)
    )
    result = await make_harness(model=AnthropicModel(model=MODEL, client=fake.client)).run("Add")
    assert result.status == "completed" and result.answer == "Five."
    assert result.usage == Usage(
        input_tokens=12, output_tokens=9, cache_read_input_tokens=3, cache_creation_input_tokens=2
    )
    assert fake.calls[1]["messages"][1:] == [
        {
            "role": "assistant",
            "content": [
                {"type": "thinking", "signature": "signed-thinking", "thinking": ""},
                {"type": "redacted_thinking", "data": "opaque"},
                ADD.to_dict(),
            ],
        },
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "5"}]},
    ]


@pytest.mark.parametrize(
    "reply,status,error",
    [
        (errors()[0][0], "model_error", "The model is busy. Try again in a moment."),
        (message(ADD, reason="refusal"), "refused", None),
    ],
)
async def test_terminal_run(reply, status, error):
    """Errors and refusals become harness outcomes."""
    result = await make_harness(
        model=AnthropicModel(model=MODEL, client=StandIn(reply).client)
    ).run("Add")
    assert (result.status, result.error) == (status, error)
    assert not any(event.type == "tool_finished" for event in result.events)


async def test_compacted_requests():
    """A changed prefix invalidates every earlier signature in the retained tail."""
    turn = message(THINKING, ADD, reason="tool_use")
    fake = StandIn(turn, turn, turn, message(ANSWER))
    harness = make_harness(
        model=AnthropicModel(model=MODEL, client=fake.client),
        compaction=CompactionConfig(enabled=True, trigger_tokens=1, keep_last_messages=2),
    )
    result = await harness.run("Add")
    compacted = [e.turn for e in result.events if isinstance(e, ContextCompacted)]
    assert compacted == [3, 4]
    for call in fake.calls[compacted[0] - 1 :]:
        assert all(b["type"] != "thinking" for m in call["messages"] for b in m["content"])


async def test_begin_stream_snapshot():
    """Expose the current status and independent snapshots without changing either entry point."""

    def harness():
        return make_harness(
            model=AnthropicModel(model=MODEL, client=StandIn(message(ANSWER)).client)
        )

    run = harness().begin("Add", history=[ASK])
    assert isinstance(run, Run) and run.status is None and run.messages == [ASK]
    snapshot = run.messages
    snapshot[0].content.clear()
    snapshot.clear()
    assert run.messages == [ASK]
    events = [event async for event in run.stream()]
    assert run.status == "completed"
    assert run.messages[-1].text() == "Five."
    assert [e async for e in harness().stream("Add", history=[ASK])] == events
    result = await harness().run("Add", history=[ASK])
    assert result.events == events and result.messages == run.messages


async def test_other_provider_content():
    """Preserve a non-thinking SDK block as opaque, JSON-safe provider data."""
    upload = types.ContainerUploadBlock(type="container_upload", file_id="file_1")
    fake = StandIn(message(upload))
    model = AnthropicModel(model=MODEL, client=fake.client)
    result = await model.complete(request(ASK))
    assert result.content == [
        ProviderBlock(provider="anthropic", data={"type": "container_upload", "file_id": "file_1"})
    ]


async def test_run_stream_has_one_consumer():
    """A second iterator cannot restart a partially consumed run."""
    fake = StandIn(message(ANSWER))
    run = make_harness(model=AnthropicModel(model=MODEL, client=fake.client)).begin("Add")
    events = run.stream()
    assert (await anext(events)).type == "run_started"
    with pytest.raises(RuntimeError, match="already started"):
        await anext(run.stream())
    assert [e.type async for e in events][-1] == "run_finished"
    assert len(fake.calls) == 1


async def test_text_that_is_only_white_space_is_never_sent_back():
    """The service refuses such a block, so a reply that began with a blank line stays usable."""
    fake = StandIn(message(ANSWER))
    model = AnthropicModel(model=MODEL, client=fake.client)
    blank_then_call = Message(
        role="assistant",
        content=[TextBlock(text="\n\n"), ToolUseBlock(id="t1", name="add", input={"a": 2, "b": 3})],
    )
    result = Message(role="user", content=[ToolResultBlock(tool_use_id="t1", content="5")])
    await model.complete(request(ASK, blank_then_call, result))
    assert fake.calls[0]["messages"][1]["content"] == [
        {"type": "tool_use", "id": "t1", "name": "add", "input": {"a": 2, "b": 3}}
    ]
    with pytest.raises(ModelError):
        await model.complete(request(Message(role="user", content=[TextBlock(text="  ")])))


async def test_cache_control_is_opt_in():
    fake = StandIn(message(ANSWER), message(ANSWER))
    model = AnthropicModel(model=MODEL, client=fake.client)
    req = request(ASK)
    await model.complete(req)
    await model.complete(req.model_copy(update={"cache_prompt": True}))
    assert "cache_control" not in fake.calls[0]
    assert fake.calls[1] == {**fake.calls[0], "cache_control": {"type": "ephemeral"}}
