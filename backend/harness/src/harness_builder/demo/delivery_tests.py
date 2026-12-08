"""Recognize the empty-order guard in the demo source without running project code."""

import ast

from ..tools import ToolError


def _length(expr: ast.AST, orders: str) -> bool:
    match expr:
        case ast.Call(func=ast.Name(id="len"), args=[ast.Name(id=name)], keywords=[]):
            return name == orders
    return False


def _condition(expr: ast.expr, orders: str, *, empty: bool) -> bool | None:
    """Determine the truth of common list guards for the two test cases."""
    if (isinstance(expr, ast.Name) and expr.id == orders) or _length(expr, orders):
        return not empty
    match expr:
        case ast.UnaryOp(op=ast.Not(), operand=operand):
            test = _condition(operand, orders, empty=empty)
            return None if test is None else not test
        case ast.Compare(left=ast.Name(id=name), ops=[op], comparators=[ast.List(elts=[])]):
            if name == orders and isinstance(op, (ast.Eq, ast.NotEq)):
                return empty if isinstance(op, ast.Eq) else not empty
        case ast.Compare(left=left, ops=[op], comparators=[ast.Constant(value=0)]):
            if _length(left, orders):
                if isinstance(op, (ast.Eq, ast.LtE)):
                    return empty
                if isinstance(op, (ast.NotEq, ast.Gt)):
                    return not empty
    return None


def _divides(body: list[ast.stmt], orders: str, *, empty: bool) -> bool | None:
    """Follow the recognizable branch, stopping at its return or first average division."""
    pending: list[ast.AST] = list(reversed(body))
    while pending:
        node = pending.pop()
        if isinstance(node, (ast.If, ast.IfExp)):
            test = _condition(node.test, orders, empty=empty)
            if test is None:
                return None
            branch = node.body if test else node.orelse
            pending.extend(reversed(branch) if isinstance(branch, list) else [branch])
        elif isinstance(node, ast.Return):
            pending = [node.value] if node.value else []
        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            return True if _length(node.right, orders) else None
        elif isinstance(node, ast.stmt) and not isinstance(
            node, (ast.Assign, ast.AnnAssign, ast.Expr, ast.Pass)
        ):
            # Unsupported control flow cannot establish that the empty case returns safely.
            return None
        elif isinstance(node, ast.Lambda):
            continue
        else:
            pending.extend(reversed(list(ast.iter_child_nodes(node))))
    return False


def delivery_tests(source: str) -> str:
    label = "FAILED test_average_delivery_days_empty"
    try:
        module = ast.parse(source)
        functions = [
            f
            for f in module.body
            if isinstance(f, ast.FunctionDef) and f.name == "average_delivery_days"
        ]
        if not functions:
            raise ToolError(f"{label}: average_delivery_days is missing.")
        function = functions[-1]
        args = [*function.args.posonlyargs, *function.args.args]
        if args:
            orders = args[0].arg
            when_empty = _divides(function.body, orders, empty=True)
            if when_empty is True:
                raise ToolError(
                    f"{label}: average_delivery_days: ZeroDivisionError: division by zero."
                )
            if when_empty is False and _divides(function.body, orders, empty=False) is True:
                return "2 passed"
    except (SyntaxError, ValueError, RecursionError) as exc:
        raise ToolError(f"{label}: cannot parse src/app.py ({type(exc).__name__}).") from exc
    raise ToolError(f"{label}: cannot verify a guarded division in average_delivery_days.")
