"""Arithmetic operations, formatting and limits for untrusted expressions."""

import pytest

from harness_builder.demo import CalculatorError, calculate


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("2 + 3 * 4", "14"),
        ("(2 + 3) * 4", "20"),
        ("5 - 9", "-4"),
        ("2450 * 18 / 100", "441"),
        ("7 // 2", "3"),
        ("11 % 3", "2"),
        ("2 ** 3 ** 2", "512"),
        ("-2 ** 2", "-4"),
        ("+(-3 + 1)", "-2"),
        ("10.0 / 4", "2.5"),
        ("1 / 3", "0.3333333333"),
        ("-0.0", "0"),
        ("0.00000000125", "1.25e-09"),
        ("999999999999999", "999999999999999"),
        ("1000000 ** 2", "1000000000000"),
        ("(-1) ** -100", "1"),
        ("1e15", "1000000000000000"),
        ("1" + " " * 199, "1"),
    ],
)
def test_arithmetic(expression: str, expected: str) -> None:
    """Accepted expressions retain integer precision or round to ten significant digits."""
    assert calculate(expression) == expected


@pytest.mark.parametrize(
    "expression",
    [
        "__import__('os')",
        "open('x')",
        "a + 1",
        "(1).real",
        "[1][0]",
        "1 if 1 else 2",
        '"a" * 3',
        "1 == 1",
        "lambda: 1",
        "",
        "True",
        "False + 1",
        "1j",
        "(-1) ** 0.5",
        "1 << 2",
        "~1",
        "2 +",
        "1\x00",
        "1" + " " * 200,
        "+".join(["1"] * 35),
        "1 ** 101",
        "1 ** -101",
        "1000001 ** 0",
        "(-1000001) ** 1",
        "1 / 0",
        "1 // 0",
        "1 % 0",
        "0 ** -1",
        "1e400",
        "999999.0 ** 100",
        "1000000000000001",
        "-1000000000000001",
        "1000000 ** 100",
        "9 ** 9 ** 9",
    ],
)
def test_invalid_or_excessive_expression(expression: str) -> None:
    """Unsupported syntax and numeric limits surface as calculator errors."""
    with pytest.raises(CalculatorError):
        calculate(expression)
