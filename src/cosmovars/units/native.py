"""Candidate stdlib-only unit engine (to be built and compared in the M1 spike)."""

from __future__ import annotations

from cosmovars._planned import planned
from cosmovars.units.base import UnitSystem


def create() -> UnitSystem:
    """Create the native unit system."""
    planned("M1", "Native unit system")
