"""AST interpreter for validated expressions (ADR-0003)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from cosmovars._planned import planned
from cosmovars.expr.parser import Expression
from cosmovars.units.base import UnitSystem

#: Callback used to read the value of a referenced parameter, as written in the expression.
Resolver = Callable[[str], Any]


def evaluate(expression: Expression, resolve: Resolver, units: UnitSystem) -> Any:
    """Evaluate ``expression``; references are looked up through ``resolve``."""
    planned("M1", "Expression evaluator")
