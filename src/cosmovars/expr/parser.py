"""Parsing and validation of expressions (ADR-0003).

Expressions are a subset of Python parsed with :func:`ast.parse` (``mode="eval"``) and
checked against a node whitelist. They are never passed to ``eval``/``compile``.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache

from cosmovars._names import (
    ALLOWED_FUNCTIONS,
    CONSTANTS_TABLE,
    MATH_CONSTANTS,
    MAX_NAMESPACE_DEPTH,
    RESERVED_NAMES,
    RETIRED_FUNCTIONS,
    ROOT,
)
from cosmovars.errors import (
    ExpressionNotAllowedError,
    ExpressionSyntaxError,
    ExpressionTooComplexError,
)

#: AST node types accepted by the validator. ``IfExp`` is excluded in v1.
ALLOWED_NODES: tuple[type[ast.AST], ...] = (
    ast.Expression,
    ast.BinOp,
    ast.UnaryOp,
    ast.BoolOp,
    ast.Compare,
    ast.Call,
    ast.Name,
    ast.Attribute,
    ast.Constant,
    ast.Subscript,  # only as a unit literal: 5[mm]
    ast.Load,
    ast.operator,
    ast.unaryop,
    ast.boolop,
    ast.cmpop,
)

#: Limits against abusive expressions (REQ-EXP-007).
MAX_LENGTH = 2_000
MAX_DEPTH = 50
MAX_NODES = 500
#: Checked while evaluating (ADR-0003): largest absolute exponent of ``**`` and longest
#: string a concatenation may produce.
MAX_EXPONENT = 64
MAX_STRING_LENGTH = 256
#: Largest integer an operation may produce, in bits (about the range of a float). Without
#: it, powers and products chained through references grow without bound.
MAX_INT_BITS = 1024


@dataclass(frozen=True, slots=True)
class ReferenceSpan:
    """A reference found in an expression, with its exact position (used by rename)."""

    text: str  # as written: "largo", "materiales.densidad", "ns.tabla.param"
    lineno: int
    col: int
    end_col: int


@dataclass(frozen=True, slots=True)
class Expression:
    """A validated expression, ready to evaluate."""

    text: str
    tree: ast.Expression
    references: tuple[ReferenceSpan, ...]
    #: Unit texts of the ``5[mm]`` literals, in canonical form for the unit parser.
    units: tuple[str, ...] = ()

    @property
    def is_literal(self) -> bool:
        """True if the expression has no references (ADR-0003)."""
        return not self.references


_BINARY_OPS = (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow)
_UNARY_OPS = (ast.UAdd, ast.USub, ast.Not)
_COMPARE_OPS = (ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE)
_UNIT_OPS = (ast.Mult, ast.Div, ast.Pow)
_CONSTANT_TYPES = (bool, int, float, str)
_MAX_REFERENCE_SEGMENTS = MAX_NAMESPACE_DEPTH + 3  # root.<path>.table.param
_LINE_BREAK = re.compile(r"\r\n|\r|\n")


def _not_allowed(what: str) -> ExpressionNotAllowedError:
    return ExpressionNotAllowedError(f"{what} is not allowed in expressions")


def _too_complex(what: str) -> ExpressionTooComplexError:
    return ExpressionTooComplexError(f"expression is too complex: {what}")


def _bracket_depth(text: str) -> int:
    """Deepest nesting of brackets in ``text``; parentheses leave no node in the AST."""
    depth = deepest = 0
    quote = ""
    escaped = False
    for char in text:
        if quote:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = ""
        elif char in "\"'":
            quote = char
        elif char in "([":
            depth += 1
            deepest = max(deepest, depth)
        elif char in ")]":
            depth -= 1
    return deepest


def _dotted(node: ast.expr) -> str | None:
    """``a.b.c`` as text, or ``None`` if ``node`` is not a plain chain of names."""
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return None
    parts.append(node.id)
    return ".".join(reversed(parts))


def _check_unit(node: ast.expr) -> None:
    """Validate the unit expression inside ``5[...]``: names, ``*``, ``/`` and ``**``."""
    if isinstance(node, ast.Name):
        return
    if isinstance(node, ast.Constant) and type(node.value) is int:
        return  # ``1/s``, exponents
    if isinstance(node, ast.BinOp) and isinstance(node.op, _UNIT_OPS):
        _check_unit(node.left)
        _check_unit(node.right)
        return
    raise _not_allowed(f"{type(node).__name__} in a unit")


def _unit_text(node: ast.expr) -> str:
    """Render a validated unit expression for the unit parser (parentheses where needed)."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Constant):
        return str(node.value)
    if isinstance(node, ast.UnaryOp):  # only a negative exponent
        return "-" + _unit_text(node.operand)
    assert isinstance(node, ast.BinOp)
    left, right = _unit_text(node.left), _unit_text(node.right)
    if isinstance(node.left, ast.BinOp):
        left = f"({left})"
    if isinstance(node.op, ast.Pow):
        return f"{left}**{right}"
    if isinstance(node.right, ast.BinOp):
        right = f"({right})"
    return f"{left}{'*' if isinstance(node.op, ast.Mult) else '/'}{right}"


def _check_reference(text: str) -> None:
    """``name``, ``table.name``, ``const.name`` or ``root.[path.]table.name`` (ADR-0020)."""
    segments = text.split(".")
    if len(segments) > _MAX_REFERENCE_SEGMENTS:
        raise _not_allowed(f"reference '{text}' (at most {MAX_NAMESPACE_DEPTH} namespaces)")
    absolute = len(segments) > 2 or segments[0] == ROOT
    if absolute and (segments[0] != ROOT or len(segments) < 3):
        raise _not_allowed(
            f"reference '{text}' (another namespace is written root.namespace.table.name, "
            "a root table root.table.name)"
        )
    for index, segment in enumerate(segments):
        if segment.startswith("__"):
            raise _not_allowed(f"name '{segment}'")
        allowed_head = index == 0 and len(segments) > 1 and segment in (CONSTANTS_TABLE, ROOT)
        if segment in RESERVED_NAMES and not allowed_head:
            raise _not_allowed(f"reserved name '{segment}' as a reference")


def _char_column(lines: list[str], lineno: int, byte_offset: int) -> int:
    """Convert the byte offset reported by ``ast`` into a character column."""
    line = lines[lineno - 1]
    return len(line.encode()[:byte_offset].decode(errors="ignore"))


def _validate(tree: ast.Expression, text: str) -> tuple[tuple[ReferenceSpan, ...], tuple[str, ...]]:
    """Check ``tree`` against the whitelist and collect its references in source order."""
    lines = _LINE_BREAK.split(text)
    references: list[ReferenceSpan] = []
    unit_texts: list[str] = []
    nodes = 0
    stack: list[tuple[ast.AST, int]] = [(tree.body, 1)]
    while stack:
        node, depth = stack.pop()
        nodes += 1
        if depth > MAX_DEPTH:
            raise _too_complex(f"deeper than {MAX_DEPTH} levels")
        if nodes > MAX_NODES:
            raise _too_complex(f"more than {MAX_NODES} elements")
        children: list[ast.AST]

        if isinstance(node, ast.Constant):
            if type(node.value) not in _CONSTANT_TYPES:
                raise _not_allowed(f"the literal {node.value!r}")
            children = []
        elif isinstance(node, ast.Name):
            if node.id not in MATH_CONSTANTS:
                _check_reference(node.id)
                references.append(_span(node, node.id, lines))
            children = []
        elif isinstance(node, ast.Attribute):
            dotted = _dotted(node)
            if dotted is None:
                raise _not_allowed("attribute access")
            _check_reference(dotted)
            references.append(_span(node, dotted, lines))
            children = []
        elif isinstance(node, ast.BinOp):
            if isinstance(node.op, ast.BitXor):
                raise _not_allowed("'^' (a power is written **, as in 2**3)")
            if not isinstance(node.op, _BINARY_OPS):
                raise _not_allowed(f"operator {type(node.op).__name__}")
            children = [node.left, node.right]
        elif isinstance(node, ast.UnaryOp):
            if not isinstance(node.op, _UNARY_OPS):
                raise _not_allowed(f"operator {type(node.op).__name__}")
            children = [node.operand]
        elif isinstance(node, ast.BoolOp):
            children = list(node.values)
        elif isinstance(node, ast.Compare):
            if not all(isinstance(op, _COMPARE_OPS) for op in node.ops):
                raise _not_allowed("this comparison operator")
            children = [node.left, *node.comparators]
        elif isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name) and func.id in RETIRED_FUNCTIONS:
                hint = RETIRED_FUNCTIONS[func.id]
                raise ExpressionNotAllowedError(f"function '{func.id}' was removed: {hint}")
            if not isinstance(func, ast.Name) or func.id not in ALLOWED_FUNCTIONS:
                name = func.id if isinstance(func, ast.Name) else "this call"
                raise _not_allowed(f"function '{name}'")
            if node.keywords or any(isinstance(arg, ast.Starred) for arg in node.args):
                raise _not_allowed("keyword or starred arguments")
            children = list(node.args)
        elif isinstance(node, ast.Subscript):
            value = node.value
            if not (isinstance(value, ast.Constant) and type(value.value) in (int, float)):
                raise _not_allowed("subscripts (only 5[mm] unit literals)")
            _check_unit(node.slice)
            node.unit_text = _unit_text(node.slice)  # type: ignore[attr-defined]
            unit_texts.append(node.unit_text)  # type: ignore[attr-defined]
            children = []
        else:
            raise _not_allowed(type(node).__name__)

        stack.extend((child, depth + 1) for child in children)

    references.sort(key=lambda r: (r.lineno, r.col))
    return tuple(references), tuple(unit_texts)


def _span(node: ast.expr, text: str, lines: list[str]) -> ReferenceSpan:
    assert node.end_lineno is not None
    assert node.end_col_offset is not None
    col = _char_column(lines, node.lineno, node.col_offset)
    end = _char_column(lines, node.end_lineno, node.end_col_offset)
    return ReferenceSpan(text=text, lineno=node.lineno, col=col, end_col=end)


@lru_cache(maxsize=16384)
def parse(text: str) -> Expression:
    """Parse and validate ``text``.

    Raises :class:`~cosmovars.errors.ExpressionSyntaxError`,
    :class:`~cosmovars.errors.ExpressionNotAllowedError` or
    :class:`~cosmovars.errors.ExpressionTooComplexError`.
    """
    if len(text) > MAX_LENGTH:
        raise _too_complex(f"longer than {MAX_LENGTH} characters")
    if _bracket_depth(text) > MAX_DEPTH:
        raise _too_complex(f"deeper than {MAX_DEPTH} levels")
    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError as error:
        raise ExpressionSyntaxError(
            error.msg, text=text, lineno=error.lineno or 1, col=error.offset or 1
        ) from error
    except ValueError as error:  # e.g. null bytes
        raise ExpressionSyntaxError(str(error), text=text, lineno=1, col=1) from error
    except (RecursionError, MemoryError) as error:
        raise _too_complex("it cannot be parsed") from error
    references, units = _validate(tree, text)
    return Expression(text=text, tree=tree, references=references, units=units)


def rewrite_references(
    expression: Expression, rewrite: Callable[[ReferenceSpan], str | None]
) -> str:
    """Return the expression text with some references replaced, keeping its formatting.

    ``rewrite`` gets each reference and returns its new text, or ``None`` to keep it.
    """
    breaks = [0] + [m.end() for m in _LINE_BREAK.finditer(expression.text)]
    text = expression.text
    for span in sorted(expression.references, key=lambda r: (r.lineno, r.col), reverse=True):
        replacement = rewrite(span)
        if replacement is None:
            continue
        start = breaks[span.lineno - 1] + span.col
        end = breaks[span.lineno - 1] + span.end_col
        text = text[:start] + replacement + text[end:]
    return text


def rename_reference(expression: Expression, old: str, new: str) -> str:
    """Return the expression text with references to ``old`` replaced by ``new``,
    preserving the original formatting (ADR-0005)."""
    return rewrite_references(expression, lambda span: new if span.text == old else None)
