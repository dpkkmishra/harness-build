"""Conversation boundaries, retained questions and unchanged inputs."""

import pytest

from harness_builder import (
    Message,
    ProviderBlock,
    TextBlock,
    ToolResultBlock,
    ToolUseBlock,
    compact,
)

from .conftest import use


@pytest.mark.parametrize("keep", [True, False])
def test_latest_question_and_complete_tail(keep: bool) -> None:
    """Retain visible blocks of the latest plain user message and its following turn."""
    opaque = ProviderBlock(provider="test", data={"value": 1})
    question = Message(role="user", content=[TextBlock(text="latest"), opaque])
    messages = [
        Message.user_text("old"),
        Message(role="assistant", content=[]),
        question,
        Message(role="assistant", content=[use()]),
        Message(role="user", content=[ToolResultBlock(tool_use_id="a", content="5")]),
        Message(role="assistant", content=[use("b")]),
        Message(role="user", content=[ToolResultBlock(tool_use_id="b", content="more")]),
    ]
    snapshot = [message.model_copy(deep=True) for message in messages]
    result = compact(messages, keep_last_messages=1, keep_question=keep)
    assert result is not None and result.removed_messages == 5 and result.kept_question is keep
    marker = TextBlock(
        text="[Earlier conversation compacted: 5 messages removed.]\n"
        "Tool calls already made, oldest first:\n"
        '- add {"b":3,"a":2} -> 5'
    )
    assert result.messages == [
        Message(role="user", content=[TextBlock(text="latest"), marker] if keep else [marker]),
        *messages[5:],
    ]
    assert messages == snapshot


def test_no_cut_or_question() -> None:
    """A cut needs an assistant inside the allowed prefix and can lack a question."""
    assistant = Message(role="assistant", content=[use()])
    result = Message(role="user", content=[ToolResultBlock(tool_use_id="a", content="5")])
    for history in ([], [assistant], [assistant, result], [Message.user_text("only")]):
        assert compact(history, keep_last_messages=1, keep_question=True) is None
    compacted = compact([assistant, result, assistant], keep_last_messages=1, keep_question=True)
    assert compacted is not None and not compacted.kept_question
    assert compacted.messages[0] == Message.user_text(
        "[Earlier conversation compacted: 2 messages removed.]\n"
        "Tool calls already made, oldest first:\n"
        '- add {"b":3,"a":2} -> 5'
    )


def test_compaction_preserves_tool_pairs() -> None:
    """Check every eligible cut across one to twelve turns with batched tool calls."""
    messages = [Message.user_text("question")]
    for turn in range(1, 13):
        calls = [use(f"{turn}-{i}") for i in (1, 2)]
        messages.extend(
            [
                Message(role="assistant", content=[*calls]),
                Message(
                    role="user",
                    content=[ToolResultBlock(tool_use_id=c.id, content="5") for c in calls],
                ),
            ]
        )
        for keep in range(1, 11):
            result = compact(messages, keep_last_messages=keep, keep_question=True)
            cuts = [
                i for i in range(1, len(messages) - keep + 1) if messages[i].role == "assistant"
            ]
            if not cuts:
                assert result is None
                continue
            assert result is not None and result.removed_messages == cuts[-1]
            assert result.messages[1:] == messages[cuts[-1] :]
            for i, message in enumerate(result.messages):
                assert message.role == ("assistant" if i % 2 else "user")
                for block in message.content:
                    if isinstance(block, ToolResultBlock):
                        assert i > 0
                        assert block.tool_use_id in [
                            b.id
                            for b in result.messages[i - 1].content
                            if isinstance(b, ToolUseBlock)
                        ]


def test_repeated_compaction_keeps_one_note() -> None:
    """There is still one note, and it carries the earlier note's record of tool calls."""
    question = Message.user_text("What changed?")
    turn = [
        Message(role="assistant", content=[ToolUseBlock(id="a", name="add", input={})]),
        Message(role="user", content=[ToolResultBlock(tool_use_id="a", content="5")]),
    ]
    first = compact([question, *turn, *turn], keep_last_messages=2, keep_question=True)
    assert first is not None
    second = compact([*first.messages, *turn], keep_last_messages=2, keep_question=True)
    assert second is not None
    head = second.messages[0]
    assert [block.text for block in head.content if isinstance(block, TextBlock)] == [
        "What changed?",
        f"[Earlier conversation compacted: {second.removed_messages} messages removed.]\n"
        "Tool calls already made, oldest first:\n"
        "- add {} -> 5\n"
        "- add {} -> 5",
    ]
    assert second.kept_question


def test_a_note_alone_is_not_a_question() -> None:
    """A message holding only an earlier note is replaced, not carried."""
    turn = [
        Message(role="assistant", content=[ToolUseBlock(id="a", name="add", input={})]),
        Message(role="user", content=[ToolResultBlock(tool_use_id="a", content="5")]),
    ]
    first = compact(
        [Message.user_text("Question"), *turn, *turn], keep_last_messages=2, keep_question=False
    )
    assert first is not None
    assert not first.kept_question
    second = compact([*first.messages, *turn], keep_last_messages=2, keep_question=True)
    assert second is not None
    assert not second.kept_question
    assert len(second.messages[0].content) == 1


def test_provider_only_and_mixed_tail() -> None:
    """Strip all providers from the kept tail, preserving the role of an empty reply."""
    opaque = ProviderBlock(provider="other", data={})
    messages = [
        Message(role="user", content=[opaque]),
        Message(role="assistant", content=[opaque]),
        Message(role="user", content=[opaque, TextBlock(text="Follow-up")]),
    ]
    result = compact(messages, keep_last_messages=2, keep_question=True)
    assert result is not None and not result.kept_question
    assert result.messages[1:] == [
        Message(role="assistant", content=[TextBlock(text="(no visible reply)")]),
        Message.user_text("Follow-up"),
    ]


def _call(identifier: str, name: str, result: str, *, failed: bool = False, **arguments: str):
    return [
        Message(
            role="assistant",
            content=[ToolUseBlock(id=identifier, name=name, input=dict(arguments))],
        ),
        Message(
            role="user",
            content=[ToolResultBlock(tool_use_id=identifier, content=result, is_error=failed)],
        ),
    ]


def _note(messages: list[Message], keep: int = 1) -> list[str]:
    result = compact(messages, keep_last_messages=keep, keep_question=True)
    assert result is not None
    note = result.messages[0].content[-1]
    assert isinstance(note, TextBlock)
    return note.text.splitlines()


def test_the_note_records_each_removed_tool_call_on_one_line() -> None:
    """A model that cannot see what it already did would do it again."""
    messages = [
        Message.user_text("Find the contact"),
        *_call("a", "list_files", "notes/meeting.md\nsrc/app.py"),
        *_call(
            "b",
            "read_file",
            "# Meeting\n\nSend questions   to priya@example.com.",
            path="notes/meeting.md",
        ),
        *_call("c", "delete_file", "Permission denied", failed=True, path="x"),
        *_call("d", "read_file", "kept", path="y"),
    ]
    assert _note(messages, keep=2) == [
        "[Earlier conversation compacted: 7 messages removed.]",
        "Tool calls already made, oldest first:",
        "- list_files {} -> notes/meeting.md src/app.py",
        '- read_file {"path":"notes/meeting.md"} -> # Meeting Send questions to priya@example.com.',
        '- delete_file {"path":"x"} -> failed: Permission denied',
    ]


def test_long_arguments_and_results_are_cut() -> None:
    """One call can never take more than one bounded line."""
    messages = [
        Message.user_text("q"),
        *_call("a", "write_file", "ok " * 500, path="p" * 300, text="t"),
        *_call("b", "read_file", "kept", path="y"),
    ]
    line = _note(messages, keep=2)[2]
    name, _, rest = line.removeprefix("- ").partition(" ")
    arguments, _, outcome = rest.partition(" -> ")
    assert name == "write_file"
    assert len(arguments) == 80 and arguments.endswith("…")
    assert len(outcome) == 200 and outcome.endswith("…")
    assert "\n" not in line


def test_the_record_is_bounded_and_keeps_the_newest_calls() -> None:
    """Many calls, and many compactions, leave at most twelve lines and 2,000 characters."""
    messages = [Message.user_text("q")]
    for number in range(30):
        messages += _call(f"t{number}", "read_file", f"result {number}", path=f"file-{number}")
    lines = _note(messages, keep=2)[2:]
    assert len(lines) == 12
    assert lines[0].endswith("result 17") and lines[-1].endswith("result 28")

    wide = [Message.user_text("q")]
    for number in range(14):
        wide += _call(f"w{number}", "read_file", "x" * 400, path="a" * 200)
    lines = _note(wide, keep=2)[2:]
    assert sum(len(line) + 1 for line in lines) <= 2000
    assert 1 <= len(lines) < 12

    conversation = [Message.user_text("q")]
    for number in range(40):
        conversation += _call(f"c{number}", "read_file", f"result {number}", path="f")
        compacted = compact(conversation, keep_last_messages=2, keep_question=True)
        if compacted is not None:
            conversation = compacted.messages
    notes = [
        block.text
        for message in conversation
        for block in message.content
        if isinstance(block, TextBlock) and block.text.startswith("[Earlier conversation")
    ]
    assert len(notes) == 1
    lines = notes[0].splitlines()[2:]
    assert len(lines) == 12
    assert [line.rsplit(" ", 1)[-1] for line in lines] == [str(n) for n in range(27, 39)]


def test_a_conversation_without_tool_calls_gets_the_short_note() -> None:
    """With nothing to record, the note is one line as before."""
    messages = [
        Message.user_text("hello"),
        Message(role="assistant", content=[TextBlock(text="hi")]),
        Message.user_text("and again"),
        Message(role="assistant", content=[TextBlock(text="yes")]),
    ]
    assert _note(messages) == ["[Earlier conversation compacted: 3 messages removed.]"]
