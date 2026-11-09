"""Where default units complete bare literals when an expression is saved (ADR-0018).

This module only finds the places; the store decides the unit of each one, because that
needs the current values (the dimension of the other operand).
"""

from __future__ import annotations

import ast
from dataclasses import dataclass

from cosmovars.expr.parser import _LINE_BREAK, Expression, _char_column

#: Functions whose literal argument is an angle in the default angular unit.
TRIG_FUNCTIONS = frozenset({"sin", "cos", "tan"})


@dataclass(frozen=True, slots=True)
class LiteralSlot:
    """A bare number that a default unit may complete.

    ``offset`` is the character offset right after the number, where ``[unit]`` goes.
    ``operand`` is the source text of the operand whose dimension picks the unit, or
    ``None`` for the argument of a trigonometric function (an angle).
    """

    offset: int
    operand: str | None


def _number(node: ast.expr) -> ast.Constant | None:
    """The number of a bare literal (``5``, ``-5``), or ``None``."""
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.UAdd | ast.USub):
        node = node.operand
    if (
        isinstance(node, ast.Constant)
        and isinstance(node.value, int | float)
        and not isinstance(node.value, bool)
    ):
        return node
    return None


def literal_slots(expression: Expression) -> list[LiteralSlot]:
    """Bare literals added to, subtracted from or compared with another operand, and
    literal arguments of ``sin``/``cos``/``tan`` (ADR-0018). Factors, exponents and the
    arguments of other functions are never completed.
    """
    text = expression.text
    lines = _LINE_BREAK.split(text)
    breaks = [0] + [m.end() for m in _LINE_BREAK.finditer(text)]

    def end_of(number: ast.Constant) -> int:
        assert number.end_lineno is not None
        assert number.end_col_offset is not None
        return breaks[number.end_lineno - 1] + _char_column(
            lines, number.end_lineno, number.end_col_offset
        )

    def source(node: ast.expr) -> str:
        segment = ast.get_source_segment(text, node)
        assert segment is not None
        return segment

    slots: list[LiteralSlot] = []
    for node in ast.walk(expression.tree):
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add | ast.Sub):
            pairs = [(node.left, node.right), (node.right, node.left)]
        elif isinstance(node, ast.Compare):
            operands = [node.left, *node.comparators]
            pairs = []
            for i, operand in enumerate(operands):
                neighbours = [operands[j] for j in (i - 1, i + 1) if 0 <= j < len(operands)]
                other = next((n for n in neighbours if _number(n) is None), None)
                if other is not None:
                    pairs.append((operand, other))
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in TRIG_FUNCTIONS
            and len(node.args) == 1
        ):
            number = _number(node.args[0])
            if number is not None:
                slots.append(LiteralSlot(end_of(number), None))
            continue
        else:
            continue
        for literal, other in pairs:
            number = _number(literal)
            if number is not None and _number(other) is None:
                slots.append(LiteralSlot(end_of(number), source(other)))
    slots.sort(key=lambda s: s.offset)
    return slots


def insert_units(text: str, insertions: dict[int, str]) -> str:
    """``text`` with ``[unit]`` inserted at each offset of ``insertions``."""
    for offset in sorted(insertions, reverse=True):
        text = f"{text[:offset]}[{insertions[offset]}]{text[offset:]}"
    return text
