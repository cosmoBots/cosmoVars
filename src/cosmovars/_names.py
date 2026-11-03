"""Names the expression language gives a meaning to (ADR-0003).

Single source for the parser, which resolves them, and the model, which reserves them.
Adding a function is a format change: stores may hold a parameter with that name.
"""

from __future__ import annotations

import keyword

#: Built-in functions. This whitelist is the complete set: no user functions (REQ-EXP-011).
ALLOWED_FUNCTIONS: frozenset[str] = frozenset(
    {
        "sin", "cos", "tan", "asin", "acos", "atan", "atan2",
        "sqrt", "exp", "log", "log10", "hypot",
        "abs", "min", "max", "round", "floor", "ceil",
        "radians", "degrees",
    }
)  # fmt: skip

MATH_CONSTANTS: frozenset[str] = frozenset({"pi", "e", "tau"})

#: Root table with the physical constants provided by the library (ADR-0003, ADR-0010).
CONSTANTS_TABLE = "const"

#: Names no parameter, table or namespace may take (REQ-PAR-001). Python keywords include
#: ``True``/``False``/``None``; soft keywords (``match``, ``type``…) stay valid names.
RESERVED_NAMES: frozenset[str] = (
    frozenset(keyword.kwlist) | ALLOWED_FUNCTIONS | MATH_CONSTANTS | {CONSTANTS_TABLE}
)
