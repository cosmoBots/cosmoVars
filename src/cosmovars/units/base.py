"""Port between the core and the unit engine (ADR-0004).

Nothing outside :mod:`cosmovars.units` depends on the engine behind it: the native,
stdlib-only engine chosen in ADR-0004.
"""

from __future__ import annotations

import math
from typing import Protocol, runtime_checkable

#: Relative tolerance of every comparison of values: ``==``, ``<``, ``<=``... in
#: expressions, with quantities and without them, and the notices of bounds.
REL_TOLERANCE = 1e-12


def close(a: float, b: float) -> bool:
    """True if ``a`` and ``b`` are the same value under the comparison rule.

    Two integers compare exactly (``10**13`` and ``10**13 + 1`` differ); otherwise the
    difference may be up to :data:`REL_TOLERANCE` of the larger one, so that
    ``0.1 + 0.2 == 0.3``. There is no absolute tolerance: a residue is not zero.
    """
    if isinstance(a, int) and isinstance(b, int):
        return a == b
    return math.isclose(a, b, rel_tol=REL_TOLERANCE, abs_tol=0.0)


@runtime_checkable
class Unit(Protocol):
    """An opaque unit (``mm``, ``m/s**2``) owned by a :class:`UnitSystem`."""


@runtime_checkable
class Quantity(Protocol):
    """A magnitude with a unit, supporting arithmetic and comparison."""

    @property
    def magnitude(self) -> float:
        """Numeric value in the quantity's own unit."""
        ...

    @property
    def unit(self) -> Unit:
        """Unit of the quantity."""
        ...

    # Arithmetic and comparison used by the evaluator (ADR-0004); plain numbers are
    # dimensionless. Incompatible units raise :class:`cosmovars.errors.UnitError`.
    def __add__(self, other: Quantity | float, /) -> Quantity: ...
    def __sub__(self, other: Quantity | float, /) -> Quantity: ...
    def __mul__(self, other: Quantity | float, /) -> Quantity: ...
    def __truediv__(self, other: Quantity | float, /) -> Quantity: ...
    def __pow__(self, exponent: float, /) -> Quantity: ...
    def __neg__(self) -> Quantity: ...
    def __lt__(self, other: Quantity | float, /) -> bool: ...
    def __le__(self, other: Quantity | float, /) -> bool: ...
    def __gt__(self, other: Quantity | float, /) -> bool: ...
    def __ge__(self, other: Quantity | float, /) -> bool: ...


class UnitSystem(Protocol):
    """Operations the core needs from a unit engine."""

    name: str

    def parse_unit(self, text: str) -> Unit:
        """Parse a unit expression such as ``"m/s**2"`` (REQ-UNI-004)."""
        ...

    def format_unit(self, unit: Unit) -> str:
        """Stable textual form of a unit; ``parse_unit(format_unit(u)) == u``."""
        ...

    def quantity(self, magnitude: float, unit: Unit | str) -> Quantity:
        """Build a quantity."""
        ...

    def to(self, quantity: Quantity, unit: Unit | str) -> Quantity:
        """Convert, raising :class:`cosmovars.errors.UnitError` if incompatible."""
        ...

    def is_compatible(self, a: Unit | str, b: Unit | str) -> bool:
        """True if one converts to the other (same dimension; angles as in ADR-0004)."""
        ...

    def is_dimensionless(self, unit: Unit | str) -> bool:
        """True for dimensionless units, including pure angles (``rad``, ``deg``)."""
        ...

    def is_angle(self, unit: Unit | str) -> bool:
        """True for units that carry an angle (``rad``, ``deg``, ``rpm``, ``rad/s``…)."""
        ...

    def constant(self, name: str) -> Quantity:
        """Physical constant exposed as ``const.<name>`` (REQ-EXP-013)."""
        ...

    def fingerprint(self) -> str:
        """Stable hash of the registry, recorded as semantics (ADR-0016)."""
        ...


def difference_unit(units: UnitSystem, unit: str) -> str:
    """The unit of a difference of two values in ``unit``: ``delta_degC`` for ``degC``,
    and ``unit`` itself for a unit that is not a point of a scale.

    A deviation (tolerance, uncertainty) is a difference, never a point.
    """
    zero = units.quantity(0.0, unit)
    return units.format_unit((zero - zero).unit)
