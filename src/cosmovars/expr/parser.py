"""Parsing and validation of expressions (ADR-0003).

Expressions are a subset of Python parsed with :func:`ast.parse` (``mode="eval"``) and
checked against a node whitelist. They are never passed to ``eval``/``compile``.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass

from cosmovars._planned import planned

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

    @property
    def is_literal(self) -> bool:
        """True if the expression has no references (ADR-0003)."""
        return not self.references


def parse(text: str) -> Expression:
    """Parse and validate ``text``.

    Raises :class:`~cosmovars.errors.ExpressionSyntaxError`,
    :class:`~cosmovars.errors.ExpressionNotAllowedError` or
    :class:`~cosmovars.errors.ExpressionTooComplexError`.
    """
    planned("M1", "Expression parser")


def rename_reference(expression: Expression, old: str, new: str) -> str:
    """Return the expression text with references to ``old`` replaced by ``new``,
    preserving the original formatting (ADR-0005)."""
    planned("M1", "Reference rewriting")
