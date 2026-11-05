"""Units port and backends (ADR-0004)."""

from __future__ import annotations

import importlib

from cosmovars.units.base import Quantity, Unit, UnitSystem

#: Unit engine implementations: name -> module with a ``create()`` factory. Only the
#: native engine remains (ADR-0004); the registry goes away when M1 implements it.
BACKENDS = {
    "native": "cosmovars.units.native",
}

#: Backend used when none is requested (ADR-0004).
DEFAULT_BACKEND = "native"


def get_unit_system(backend: str = DEFAULT_BACKEND) -> UnitSystem:
    """Return a unit system implementation by backend name."""
    module = importlib.import_module(BACKENDS[backend])
    system: UnitSystem = module.create()
    return system


__all__ = ["BACKENDS", "DEFAULT_BACKEND", "Quantity", "Unit", "UnitSystem", "get_unit_system"]
