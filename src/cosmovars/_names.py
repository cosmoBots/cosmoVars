"""Names the expression language gives a meaning to.

Single source for the parser, which resolves them, the evaluator, which implements
them, and the model, which reserves them. It sits at the bottom of the layering so
that the model can read it without importing the expression language.
Adding a function is a format change: stores may hold a parameter with that name.
"""
# Design: ADR-0003.

from __future__ import annotations

import keyword

#: Built-in functions: name -> (fewest, most) arguments, ``None`` for no upper limit.
#: The single list of what exists; the evaluator implements each one as ``f_<name>`` and
#: refuses to load if the two differ. No user functions (REQ-EXP-011).
FUNCTIONS: dict[str, tuple[int, int | None]] = {
    "sin": (1, 1), "cos": (1, 1), "tan": (1, 1),
    "asin": (1, 1), "acos": (1, 1), "atan": (1, 1), "atan2": (2, 2),
    "sqrt": (1, 1), "exp": (1, 1), "log": (1, 1), "log10": (1, 1),
    "hypot": (1, None),
    "abs": (1, 1), "round": (1, 2), "floor": (1, 2), "ceil": (1, 2),
    "min": (1, None), "max": (1, None),
}  # fmt: skip

#: The names alone, for the parser (allowed calls) and the model (reserved names).
ALLOWED_FUNCTIONS: frozenset[str] = frozenset(FUNCTIONS)

MATH_CONSTANTS: frozenset[str] = frozenset({"pi", "e", "tau"})

#: Names kept for functions that may come later, so that adding one never collides with
#: a parameter (ADR-0016: adding a function is then a compatible change). Not callable.
FUTURE_FUNCTIONS: frozenset[str] = frozenset(
    {
        "sign", "trunc", "clamp", "log2",
        "sinh", "cosh", "tanh", "asinh", "acosh", "atanh",
        "interp", "lookup", "db10", "db20",
    }
)  # fmt: skip

#: Names of functions that were removed, kept reserved so that a parameter cannot take
#: one and an old expression gets a hint instead of a reference: the unit says it.
RETIRED_FUNCTIONS: dict[str, str] = {
    "radians": "write the angle with its unit, e.g. 30[deg]",
    "degrees": "write the angle with its unit and declare 'deg' as the unit of the parameter",
}

#: Table with the physical constants provided by the library, visible from every
#: namespace (ADR-0003, ADR-0020).
CONSTANTS_TABLE = "const"

#: Head of an absolute reference in an expression: ``root.aero.alas.masa`` (ADR-0020).
ROOT = "root"

#: Deepest namespace path of a table (ADR-0020): a bound for sanity, not a design limit.
MAX_NAMESPACE_DEPTH = 8

#: Names no parameter, table or namespace may take (REQ-PAR-001). Python keywords include
#: ``True``/``False``/``None``; soft keywords (``match``, ``type``…) stay valid names.
RESERVED_NAMES: frozenset[str] = (
    frozenset(keyword.kwlist)
    | ALLOWED_FUNCTIONS
    | FUTURE_FUNCTIONS
    | frozenset(RETIRED_FUNCTIONS)
    | MATH_CONSTANTS
    | {CONSTANTS_TABLE, ROOT}
)
