"""Units port and backends (ADR-0004)."""

from __future__ import annotations

import importlib

from cosmovars.units.base import Quantity, Unit, UnitSystem

#: Backends under evaluation in the M1 spike: name -> module with a ``create()`` factory.
BACKENDS = {
    "native": "cosmovars.units.native",
    "pint": "cosmovars.units.pint_backend",
}

#: Backend used when none is requested. Decided when ADR-0004 is closed.
DEFAULT_BACKEND = "native"


def get_unit_system(backend: str = DEFAULT_BACKEND) -> UnitSystem:
    """Return a unit system implementation by backend name."""
    module = importlib.import_module(BACKENDS[backend])
    system: UnitSystem = module.create()
    return system


__all__ = ["BACKENDS", "DEFAULT_BACKEND", "Quantity", "Unit", "UnitSystem", "get_unit_system"]
