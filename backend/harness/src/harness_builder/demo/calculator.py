"""Bounded arithmetic for the calculator tool."""

import ast
import math
import operator
from collections.abc import Callable

type _Number = int | float

_OPERATORS: dict[type[ast.operator], Callable[[_Number, _Number], _Number]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
}


class CalculatorError(Exception):
    """The expression is invalid or exceeds a calculator limit."""


def _value(node: ast.expr) -> _Number:
    match node:
        case ast.Constant(value=value):
            if not isinstance(value, int | float) or isinstance(value, bool):
                raise CalculatorError("Only integer and decimal numbers are allowed.")
            result = value
        case ast.UnaryOp(op=ast.UAdd(), operand=operand):
            result = _value(operand)
        case ast.UnaryOp(op=ast.USub(), operand=operand):
            result = -_value(operand)
        case ast.BinOp(left=left, op=op, right=right):
            base, other = _value(left), _value(right)
            if isinstance(op, ast.Pow):
                if abs(base) > 1_000_000 or abs(other) > 100:
                    raise CalculatorError("The power exceeds the base or exponent limit.")
                if base < 0 and int(other) != other:
                    raise CalculatorError("The result must be a real number.")
                result = base**other
            elif operation := _OPERATORS.get(type(op)):
                result = operation(base, other)
            else:
                raise CalculatorError("Unsupported operator.")
        case _:
            raise CalculatorError("Use only numbers and arithmetic operators.")
    if abs(result) > 10**15 or not math.isfinite(result):
        raise CalculatorError("The result exceeds the numeric limit.")
    return result


def calculate(expression: str) -> str:
    """Evaluate bounded arithmetic and format the result for display."""
    if len(expression) > 200:
        raise CalculatorError("The expression exceeds 200 characters.")
    try:
        tree = ast.parse(expression, mode="eval")
    except (SyntaxError, ValueError) as exc:
        raise CalculatorError("Invalid arithmetic expression.") from exc
    if sum(1 for _ in ast.walk(tree)) > 100:
        raise CalculatorError("The expression exceeds 100 nodes.")
    try:
        result = _value(tree.body)
    except ZeroDivisionError as exc:
        raise CalculatorError("Cannot divide by zero.") from exc
    except OverflowError as exc:
        raise CalculatorError("The result exceeds the numeric limit.") from exc
    return str(int(result)) if result == int(result) else format(result, ".10g")
