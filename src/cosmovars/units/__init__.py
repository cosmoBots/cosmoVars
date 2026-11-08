"""Units port and the native engine behind it (ADR-0004)."""

from __future__ import annotations

from cosmovars.units.astropy_edge import to_astropy
from cosmovars.units.base import Quantity, Unit, UnitSystem


def get_unit_system() -> UnitSystem:
    """Return the unit system (the native engine, ADR-0004).

    Imported on first use so that ``import cosmovars`` stays light.
    """
    from cosmovars.units import native

    return native.create()


__all__ = ["Quantity", "Unit", "UnitSystem", "get_unit_system", "to_astropy"]
