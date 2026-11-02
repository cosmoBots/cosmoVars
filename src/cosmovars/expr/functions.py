"""Built-in functions and constants of the expression language (ADR-0003).

This whitelist is the complete set: there are no user-defined functions (REQ-EXP-011).
"""

from __future__ import annotations

ALLOWED_FUNCTIONS: frozenset[str] = frozenset(
    {
        "sin", "cos", "tan", "asin", "acos", "atan", "atan2",
        "sqrt", "exp", "log", "log10", "hypot",
        "abs", "min", "max", "round", "floor", "ceil",
        "radians", "degrees",
    }
)  # fmt: skip

MATH_CONSTANTS: frozenset[str] = frozenset({"pi", "e", "tau"})
