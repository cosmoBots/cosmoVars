"""Units port and the native engine behind it (ADR-0004)."""

from __future__ import annotations

from cosmovars.units.astropy_edge import to_astropy
from cosmovars.units.base import Quantity, Unit, UnitSystem

#: Default-unit presets for ``Store(default_units=...)`` (ADR-0018): plain unit lists.
#: SI coherent units. Torque shares the dimension of ``J``, so its literals take ``J``.
SI_DEFAULTS: tuple[str, ...] = (
    "m", "kg", "s", "A", "mol", "cd", "rad", "rad/s", "Hz",
    "m/s", "m/s**2", "N", "Pa", "J", "W", "V",
)  # fmt: skip
#: Mechanical engineering / CAD conventions.
ENGINEERING_DEFAULTS: tuple[str, ...] = (
    "mm", "kg", "s", "deg", "rpm", "Hz", "N", "MPa", "N*m", "W", "A", "V",
)  # fmt: skip


def get_unit_system() -> UnitSystem:
    """Return the unit system (the native engine, ADR-0004).

    Imported on first use so that ``import cosmovars`` stays light.
    """
    from cosmovars.units import native

    return native.create()


__all__ = [
    "ENGINEERING_DEFAULTS",
    "SI_DEFAULTS",
    "Quantity",
    "Unit",
    "UnitSystem",
    "get_unit_system",
    "to_astropy",
]
