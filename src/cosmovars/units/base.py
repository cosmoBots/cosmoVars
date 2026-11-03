"""Port between the core and the unit engine (ADR-0004).

Nothing outside :mod:`cosmovars.units` may depend on a concrete unit library: the
engine is chosen after the M1 spike (pint vs native) and must be swappable.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable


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
        """True if both units have the same dimension."""
        ...

    def is_dimensionless(self, unit: Unit | str) -> bool:
        """True for dimensionless units (including angles treated as such)."""
        ...

    def define(self, definition: str) -> None:
        """Register a custom unit (REQ-UNI-008)."""
        ...

    def constant(self, name: str) -> Quantity:
        """Physical constant exposed as ``const.<name>`` (REQ-EXP-013)."""
        ...

    def fingerprint(self) -> str:
        """Stable hash of the registry, recorded as semantics (ADR-0016)."""
        ...
