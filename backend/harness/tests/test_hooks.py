"""Hook selection, fixed detectors and literal replacements."""

from time import perf_counter

import pytest

from harness_builder import (
    MAX_REDACTED_CHARS,
    BlockHook,
    RedactHook,
    RedactionTooLargeError,
    ToolCall,
    block_matches,
    hook_applies,
    redact,
)


def test_block_hook_selection() -> None:
    """The tool selector is exact and only a present input field can match."""
    call = ToolCall(id="a", name="add", input={"b": 2}, turn=1)
    assert hook_applies(BlockHook(pattern="x"), call)
    assert block_matches(BlockHook(tool="add", pattern='{"b":?}'), call)
    assert block_matches(BlockHook(field="b", pattern="2"), call)
    assert not block_matches(BlockHook(field="a", pattern="*"), call)
    assert not hook_applies(BlockHook(tool="a*", pattern="*"), call)


@pytest.mark.parametrize(
    "key",
    [
        *(prefix + "a_0-" * 4 for prefix in ("sk-", "sk_", "pk_", "rk_")),
        *(prefix + "Z_00" * 5 for prefix in ("ghp_", "gho_", "ghs_", "github_pat_")),
        "AKIA" + "1ABC" * 4,
        *(prefix + "0-Aaa" * 2 for prefix in ("xoxb-", "xoxp-", "xoxa-")),
    ],
)
def test_secret_formats(key: str) -> None:
    """Every supported prefix matches its minimum payload length."""
    hook = RedactHook(detect=["secret_key"])
    assert redact(hook, f"{key} {key}") == ("[redacted] [redacted]", 2)
    assert redact(hook, key[:-1]) == (key[:-1], 0)


def test_redact_order_counts_and_literal_replacement() -> None:
    """Terms can match prior replacements and detector replacements are literal."""
    hook = RedactHook(terms=["x.y", "MASK"], detect=["email", "secret_key"], replacement="MASK")
    assert redact(hook, "x.y x.y a+b@sub.domain.org sk_" + "0" * 16) == ("MASK MASK MASK MASK", 6)
    assert redact(hook, "absent") == ("absent", 0)
    assert redact(RedactHook(detect=["email"], replacement=r"\1"), "a@b.co") == (r"\1", 1)


def test_detectors_finish_quickly() -> None:
    """Long text without a match stays within the detector time budget."""
    hook = RedactHook(detect=["email", "secret_key"])
    text = "a" * 200_000
    start = perf_counter()
    assert redact(hook, text) == (text, 0)
    assert perf_counter() - start < 1


def test_detector_order() -> None:
    """An overlapping email and key are consumed in the declared order."""
    text = "sk-" + "A" * 16 + "@example.org"
    assert redact(RedactHook(detect=["email", "secret_key"]), text) == ("[redacted]", 1)
    assert redact(RedactHook(detect=["secret_key", "email"]), text) == ("[redacted]@example.org", 1)


def test_redaction_refuses_to_grow_past_the_limit() -> None:
    """Each term works on the last one's output, so growth is checked at every step."""
    hook = RedactHook(terms=["a", "b"], replacement="bb")
    assert redact(hook, "cc", max_chars=4) == ("cc", 0)
    assert redact(hook, "aa", max_chars=8) == ("bbbbbbbb", 6)
    with pytest.raises(RedactionTooLargeError):
        redact(hook, "aa", max_chars=7)
    with pytest.raises(RedactionTooLargeError):
        redact(RedactHook(detect=["email"], replacement="x" * 50), "a@b.cd " * 3, max_chars=40)


def test_redaction_that_does_not_grow_is_never_refused() -> None:
    """A long result may still be redacted when the replacement is no longer than the term."""
    hook = RedactHook(terms=["secret"], detect=["email"], replacement="-")
    text = "secret a@b.cd " * 100
    assert redact(hook, text, max_chars=10) == ("- - " * 100, 200)


def test_default_limit_stops_a_replacement_bomb_quickly() -> None:
    """Fifty one-character terms with a fifty-character replacement cannot multiply a result."""
    hook = RedactHook(terms=[chr(97 + index % 26) for index in range(50)], replacement="z" * 50)
    started = perf_counter()
    with pytest.raises(RedactionTooLargeError):
        redact(hook, "abcdefghij" * 2000)
    assert perf_counter() - started < 1
    assert MAX_REDACTED_CHARS == 1_000_000
